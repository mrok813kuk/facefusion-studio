import os
import uuid
import secrets
import sqlite3
import threading
import subprocess
from pathlib import Path
from queue import Queue

from fastapi import FastAPI, UploadFile, File, Header, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse

app = FastAPI(title="FaceFusion CPU Engine", version="1.1.0")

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
DB_PATH = DATA / "jobs.sqlite3"

FF_DIR = Path(os.getenv("FACEFUSION_DIR", "/opt/facefusion"))
FF_SCRIPT = FF_DIR / "facefusion.py"

UPLOADS.mkdir(parents=True, exist_ok=True)
OUTPUTS.mkdir(parents=True, exist_ok=True)

API_KEY = os.getenv("API_KEY", "")
job_queue = Queue()
lock = threading.Lock()

IMAGE_EXT = {".jpg", ".jpeg", ".png", ".webp"}
VIDEO_EXT = {".mp4", ".mov", ".mkv", ".webm"}
MAX_FILE_SIZE = 200 * 1024 * 1024


def db():
    conn = sqlite3.connect(DB_PATH, timeout=30)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    with db() as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS jobs (
                job_id TEXT PRIMARY KEY,
                status TEXT NOT NULL,
                source TEXT NOT NULL,
                target TEXT NOT NULL,
                output TEXT NOT NULL,
                result TEXT,
                error TEXT,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                updated_at TEXT DEFAULT CURRENT_TIMESTAMP
            )
        """)

        # A running process cannot survive a Render restart.
        conn.execute("""
            UPDATE jobs
            SET status = 'failed',
                error = 'Backend restarted while this job was processing. Please submit it again.',
                updated_at = CURRENT_TIMESTAMP
            WHERE status = 'processing'
        """)

        queued = conn.execute(
            "SELECT job_id FROM jobs WHERE status = 'queued' ORDER BY created_at"
        ).fetchall()

    for row in queued:
        job_queue.put(row["job_id"])


def get_job(job_id):
    with db() as conn:
        row = conn.execute(
            "SELECT * FROM jobs WHERE job_id = ?", (job_id,)
        ).fetchone()
        return dict(row) if row else None


def update_job(job_id, **fields):
    allowed = {"status", "result", "error"}
    if not fields or not fields.keys() <= allowed:
        raise ValueError("Invalid job update")

    assignments = ", ".join(f"{key} = ?" for key in fields)
    values = list(fields.values())

    with db() as conn:
        conn.execute(
            f"""UPDATE jobs
                SET {assignments}, updated_at = CURRENT_TIMESTAMP
                WHERE job_id = ?""",
            values + [job_id],
        )


def check_key(key):
    if not API_KEY:
        raise HTTPException(503, "Backend API_KEY is not configured")
    if not key or not secrets.compare_digest(key, API_KEY):
        raise HTTPException(401, "Invalid API key")


def worker():
    while True:
        job_id = job_queue.get()

        try:
            job = get_job(job_id)
            if not job or job["status"] != "queued":
                continue

            update_job(job_id, status="processing", error=None)

            source = Path(job["source"])
            target = Path(job["target"])
            output = Path(job["output"])

            if not source.exists() or not target.exists():
                raise RuntimeError("Uploaded source or target file is missing")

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
                details = (result.stderr or result.stdout or "No error details")[-3000:]
                raise RuntimeError(details)

            update_job(
                job_id,
                status="completed",
                result=str(output),
                error=None,
            )

        except Exception as exc:
            update_job(
                job_id,
                status="failed",
                error=str(exc)[:3000],
            )
            print(f"FaceFusion job {job_id} failed: {exc}", flush=True)

        finally:
            job_queue.task_done()


init_db()
threading.Thread(target=worker, daemon=True).start()


@app.get("/health")
def health():
    return {
        "status": "online",
        "engine": "ready" if FF_SCRIPT.exists() else "not_installed",
        "provider": "CPU",
        "version": "3.9.2",
        "job_storage": "sqlite",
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
        for upload, path in (
            (source, source_path),
            (target, target_path),
        ):
            size = 0
            with path.open("wb") as dest:
                while chunk := await upload.read(1024 * 1024):
                    size += len(chunk)
                    if size > MAX_FILE_SIZE:
                        raise HTTPException(
                            413, "Each file must be under 200 MB"
                        )
                    dest.write(chunk)
    except Exception:
        source_path.unlink(missing_ok=True)
        target_path.unlink(missing_ok=True)
        raise

    try:
        with db() as conn:
            conn.execute("""
                INSERT INTO jobs (job_id, status, source, target, output)
                VALUES (?, 'queued', ?, ?, ?)
            """, (
                job_id,
                str(source_path),
                str(target_path),
                str(output_path),
            ))
    except Exception:
        source_path.unlink(missing_ok=True)
        target_path.unlink(missing_ok=True)
        raise HTTPException(500, "Could not save job record")

    job_queue.put(job_id)

    return {"job_id": job_id, "status": "queued"}


@app.get("/jobs/{job_id}")
def job_status(job_id: str, x_api_key: str = Header(default="")):
    check_key(x_api_key)

    job = get_job(job_id)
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

    job = get_job(job_id)
    if not job:
        raise HTTPException(404, "Job not found")

    if job["status"] != "completed":
        raise HTTPException(409, "Job is not completed")

    output = Path(job["result"] or "")
    if not output.is_file():
        raise HTTPException(404, "Output file is missing")

    return FileResponse(output, filename=output.name)


@app.get("/")
def root():
    return {"service": "FaceFusion CPU Engine", "docs": "/docs"}
