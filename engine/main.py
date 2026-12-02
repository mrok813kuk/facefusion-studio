import os
import uuid
import shutil
import secrets
import threading
import subprocess
from pathlib import Path
from queue import Queue
from fastapi import FastAPI, UploadFile, File, Header, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse

app = FastAPI(title="FaceFusion CPU Engine", version="1.0.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=["https://facefusion-studio.onrender.com"],
    allow_credentials=False,
    allow_methods=["GET", "POST"],
    allow_headers=["*"],
)

DATA = Path(os.getenv("DATA_DIR", "/var/data"))
UPLOADS = DATA / "uploads"
OUTPUTS = DATA / "outputs"
FF_DIR = Path(os.getenv("FACEFUSION_DIR", "/opt/facefusion"))
FF_SCRIPT = FF_DIR / "facefusion.py"

UPLOADS.mkdir(parents=True, exist_ok=True)
OUTPUTS.mkdir(parents=True, exist_ok=True)

API_KEY = os.getenv("API_KEY", "")
jobs = {}
job_queue = Queue()
lock = threading.Lock()

IMAGE_EXT = {".jpg", ".jpeg", ".png", ".webp"}
VIDEO_EXT = {".mp4", ".mov", ".mkv", ".webm"}
MAX_FILE_SIZE = 200 * 1024 * 1024


def check_key(key):
    if not API_KEY:
        raise HTTPException(503, "Backend API_KEY is not configured")
    if not key or not secrets.compare_digest(key, API_KEY):
        raise HTTPException(401, "Invalid API key")


def worker():
    while True:
        job_id = job_queue.get()
        try:
            with lock:
                job = jobs[job_id]
                job["status"] = "processing"

            source = Path(job["source"])
            target = Path(job["target"])
            output = Path(job["output"])

            command = [
                "python3", str(FF_SCRIPT), "headless-run",
                "--source-paths", str(source),
                "--target-path", str(target),
                "--output-path", str(output),
                "--processors", "face_swapper",
                "--execution-providers", "cpu",
                "--execution-thread-count", "2",
                "--face-selector-mode", "one",
                "--face-swapper-model", "inswapper_128",
                "--face-swapper-pixel-boost", "128x128",
            ]

            result = subprocess.run(
                command,
                cwd=str(FF_DIR),
                capture_output=True,
                text=True,
                timeout=3600,
            )

            if result.returncode != 0 or not output.exists():
                raise RuntimeError((result.stderr or result.stdout)[-3000:])

            with lock:
                jobs[job_id]["status"] = "completed"
                jobs[job_id]["result"] = str(output)

        except Exception as exc:
            with lock:
                jobs[job_id]["status"] = "failed"
                jobs[job_id]["error"] = str(exc)[:3000]
        finally:
            job_queue.task_done()


threading.Thread(target=worker, daemon=True).start()


@app.get("/health")
def health():
    return {
        "status": "online",
        "engine": "ready" if FF_SCRIPT.exists() else "not_installed",
        "provider": "CPU",
        "version": "3.9.2",
    }


@app.post("/process")
async def process(
    source: UploadFile = File(...),
    target: UploadFile = File(...),
    x_api_key: str = Header(default=""),
):
    check_key(x_api_key)

    source_ext = Path(source.filename or "").suffix.lower()
    target_ext = Path(target.filename or "").suffix.lower()

    if source_ext not in IMAGE_EXT:
        raise HTTPException(400, "Source must be a supported image")
    if target_ext not in IMAGE_EXT | VIDEO_EXT:
        raise HTTPException(400, "Target must be an image or video")

    job_id = uuid.uuid4().hex
    source_path = UPLOADS / f"{job_id}_source{source_ext}"
    target_path = UPLOADS / f"{job_id}_target{target_ext}"
    output_path = OUTPUTS / f"{job_id}_result{target_ext}"

    try:
        for upload, path in ((source, source_path), (target, target_path)):
            size = 0
            with path.open("wb") as dest:
                while chunk := await upload.read(1024 * 1024):
                    size += len(chunk)
                    if size > MAX_FILE_SIZE:
                        raise HTTPException(413, "Each file must be under 200 MB")
                    dest.write(chunk)
    except Exception:
        source_path.unlink(missing_ok=True)
        target_path.unlink(missing_ok=True)
        raise

    with lock:
        jobs[job_id] = {
            "status": "queued",
            "source": str(source_path),
            "target": str(target_path),
            "output": str(output_path),
        }

    job_queue.put(job_id)
    return {"job_id": job_id, "status": "queued"}


@app.get("/jobs/{job_id}")
def job_status(job_id: str, x_api_key: str = Header(default="")):
    check_key(x_api_key)
    with lock:
        job = jobs.get(job_id)
        if not job:
            raise HTTPException(404, "Job not found")
        return {
            "job_id": job_id,
            "status": job["status"],
            "error": job.get("error"),
        }


@app.get("/jobs/{job_id}/result")
def result(job_id: str, x_api_key: str = Header(default="")):
    check_key(x_api_key)
    with lock:
        job = jobs.get(job_id)
        if not job:
            raise HTTPException(404, "Job not found")
        if job["status"] != "completed":
            raise HTTPException(409, "Job is not completed")
        output = Path(job["result"])

    return FileResponse(output, filename=output.name)


@app.get("/")
def root():
    return {"service": "FaceFusion CPU Engine", "docs": "/docs"}
