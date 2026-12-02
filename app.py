import os
import time
import requests
from pathlib import Path
from flask import Flask, request, render_template_string, redirect, url_for, send_from_directory, jsonify, Response
from werkzeug.utils import secure_filename

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 500 * 1024 * 1024

BASE = Path.home() / "facefusion-client"
SOURCE = BASE / "uploads/source"
TARGET = BASE / "uploads/target"
OUTPUT = BASE / "outputs"

for folder in [SOURCE, TARGET, OUTPUT]:
    folder.mkdir(parents=True, exist_ok=True)

ENGINE_URL = os.getenv("FACEFUSION_API_URL", "").rstrip("/")
API_TOKEN = os.getenv("API_TOKEN", "")

def engine_headers():
    return {"X-API-Key": API_TOKEN}

def engine_health():
    if not ENGINE_URL or not API_TOKEN:
        return False
    try:
        r = requests.get(ENGINE_URL + "/health", timeout=12)
        return r.ok and r.json().get("engine") == "ready"
    except Exception:
        return False

HTML = """
<!DOCTYPE html>
<html>
<head>
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>FaceFusion Studio</title>
<style>
*{box-sizing:border-box}
body{margin:0;background:#11141d;color:#e8eaf2;font-family:Arial}
header{padding:18px 22px;background:#1b2030;border-bottom:1px solid #34394b}
header h2{margin:0;color:white}
.layout{display:grid;grid-template-columns:300px 1fr;gap:20px;padding:20px}
.panel{background:#202638;border:1px solid #30394e;border-radius:12px;padding:18px;margin-bottom:16px}
h3{margin-top:0;color:#fff}
label{display:block;margin:13px 0 7px;color:#b9c2d6;font-size:14px}
input,select{width:100%;padding:11px;background:#141a28;color:white;border:1px solid #424b62;border-radius:7px}
button{padding:12px 17px;background:#7658ff;color:white;border:0;border-radius:7px;font-weight:bold}
button:disabled{opacity:.45}
.main{min-width:0}
.preview{min-height:180px;background:#141a28;border:1px dashed #46516a;border-radius:10px;display:flex;align-items:center;justify-content:center;text-align:center;color:#aab4ca;padding:15px}
.preview img,.preview video{max-width:100%;max-height:340px}
.status{font-size:14px}
.good{color:#8bd9a5}.bad{color:#ff8888}
small{color:#9ca8bf}
@media(max-width:750px){.layout{grid-template-columns:1fr;padding:12px}}
</style>
</head>
<body>
<header>
<h2>FaceFusion Studio</h2>
<small>Render CPU processing engine</small>
</header>
<div class="layout">
<aside>
<div class="panel">
<h3>Source Face</h3>
<form method="POST" action="/upload/source" enctype="multipart/form-data">
<label>Choose source face image</label>
<input type="file" name="file" accept="image/*" required>
<br><br><button>Upload Source</button>
</form>
<p><small>{{source_name}}</small></p>
</div>
<div class="panel">
<h3>Target Media</h3>
<form method="POST" action="/upload/target" enctype="multipart/form-data">
<label>Choose target image or video</label>
<input type="file" name="file" accept="image/*,video/*" required>
<br><br><button>Upload Target</button>
</form>
<p><small>{{target_name}}</small></p>
</div>
<div class="panel">
<h3>Face Selection</h3>
<label>Face selector mode</label>
<select id="face_mode"><option value="reference">Reference</option><option value="one">One</option><option value="many">Many</option></select>
<label>Face selector order</label>
<select id="face_order"><option value="large-small">Large-small</option><option value="left-right">Left-right</option><option value="right-left">Right-left</option></select>
<label>Face index</label>
<input id="face_index" type="number" value="0" min="0">
</div>
<div class="panel">
<h3>Face Swapper</h3>
<label>Model</label>
<select id="model"><option value="inswapper_128">inswapper_128</option></select>
<label>Pixel boost</label>
<select id="pixel_boost"><option>128x128</option><option>256x256</option><option>512x512</option></select>
</div>
<div class="panel">
<h3>Processing</h3>
<p id="engine_status" class="status">Checking backend...</p>
<button id="start_button" disabled onclick="startSwap()">Start Face Swap</button>
<p id="job_status"><small>Waiting for processing</small></p>
</div>
</aside>
<main class="main">
<div class="panel">
<h3>Preview Workspace</h3>
<div class="preview"><div><strong>Source Face Preview</strong>
{% if source_file %}<img src="/media/source/{{source_file}}" style="display:block;margin:15px auto">{% else %}<p>No source uploaded</p>{% endif %}
</div></div><br>
<div class="preview"><div><strong>Target Media Preview</strong>
{% if target_file %}
{% if target_file.lower().endswith(('.mp4','.mov','.webm','.mkv')) %}
<video src="/media/target/{{target_file}}" controls playsinline></video>
{% else %}<img src="/media/target/{{target_file}}">{% endif %}
{% else %}<p>No target uploaded</p>{% endif %}
</div></div>
</div>
<div class="panel">
<h3>Output</h3>
<div class="preview" id="output"><div>Processed result will appear here</div></div>
</div>
<div class="panel">
<h3>System Status</h3>
<p class="good">Dashboard: Online</p>
<p class="good">File uploads: Available</p>
<p id="system_status">FaceFusion engine: Checking</p>
</div>
</main>
</div>
<script>
async function checkEngine(){
 try{
  const r=await fetch('/api/engine-status');
  const d=await r.json();
  const s=document.getElementById('engine_status');
  const sys=document.getElementById('system_status');
  if(d.connected){
   s.textContent='FaceFusion CPU engine: Connected';
   s.className='status good';
   sys.textContent='FaceFusion engine: Online (CPU)';
   document.getElementById('start_button').disabled=false;
  }else{
   s.textContent='FaceFusion engine: Not connected';
   s.className='status bad';
   sys.textContent='FaceFusion engine: Offline or not configured';
   document.getElementById('start_button').disabled=true;
  }
 }catch(e){}
}
async function startSwap(){
 const b=document.getElementById('start_button');
 const status=document.getElementById('job_status');
 b.disabled=true;
 status.textContent='Submitting media to CPU engine...';
 try{
  const r=await fetch('/start-swap',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({
   face_mode:document.getElementById('face_mode').value,
   face_order:document.getElementById('face_order').value,
   face_index:document.getElementById('face_index').value,
   model:document.getElementById('model').value,
   pixel_boost:document.getElementById('pixel_boost').value
  })});
  const d=await r.json();
  if(!r.ok) throw new Error(d.error||'Could not start job');
  status.textContent='Job queued: '+d.job_id;
  pollJob(d.job_id);
 }catch(e){
  status.textContent='Error: '+e.message;
  b.disabled=false;
 }
}
async function pollJob(id){
 const status=document.getElementById('job_status');
 const b=document.getElementById('start_button');
 for(let i=0;i<720;i++){
  await new Promise(resolve=>setTimeout(resolve,5000));
  try{
   const r=await fetch('/job-status/'+id);
   const d=await r.json();
   status.textContent='Backend response: '+JSON.stringify(d);
   if(d.status==='completed'){
    document.getElementById('output').innerHTML='<a href="/job-result/'+id+'" style="color:#a99aff">Download processed result</a>';
    b.disabled=false; return;
   }
   if(d.status==='failed'){
    status.textContent='Processing failed: '+(d.error||'Unknown error');
    b.disabled=false; return;
   }
  }catch(e){status.textContent='Checking job status...';}
 }
 status.textContent='Still processing. Check again later.';
 b.disabled=false;
}
checkEngine();
setInterval(checkEngine,30000);
</script>
</body>
</html>
"""

def save_upload(folder):
    file = request.files.get("file")
    if not file or not file.filename:
        return redirect(url_for("home"))
    name = secure_filename(file.filename)
    if name:
        file.save(folder / name)
    return redirect(url_for("home"))

@app.route("/")
def home():
    sources = sorted(p.name for p in SOURCE.iterdir() if p.is_file())
    targets = sorted(p.name for p in TARGET.iterdir() if p.is_file())
    return render_template_string(
        HTML,
        source_file=sources[-1] if sources else None,
        target_file=targets[-1] if targets else None,
        source_name=sources[-1] if sources else "No source uploaded",
        target_name=targets[-1] if targets else "No target uploaded"
    )

@app.route("/upload/source", methods=["POST"])
def upload_source():
    return save_upload(SOURCE)

@app.route("/upload/target", methods=["POST"])
def upload_target():
    return save_upload(TARGET)

@app.route("/media/<kind>/<path:filename>")
def media(kind, filename):
    folders = {"source": SOURCE, "target": TARGET}
    if kind not in folders:
        return {"error":"Not found"}, 404
    return send_from_directory(folders[kind], filename)

@app.route("/api/engine-status")
def api_engine_status():
    return jsonify({"connected":engine_health(),"engine_url_configured":bool(ENGINE_URL)})

@app.route("/start-swap", methods=["POST"])
def start_swap():
    if not engine_health():
        return jsonify({"error":"FaceFusion backend is offline or not configured"}), 503
    sources = sorted(p for p in SOURCE.iterdir() if p.is_file())
    targets = sorted(p for p in TARGET.iterdir() if p.is_file())
    if not sources or not targets:
        return jsonify({"error":"Upload a source face and target media first"}), 400
    source, target = sources[-1], targets[-1]
    try:
        with source.open("rb") as sf, target.open("rb") as tf:
            r = requests.post(
                ENGINE_URL + "/process",
                headers=engine_headers(),
                files={
                    "source": (source.name, sf),
                    "target": (target.name, tf)
                },
                timeout=180
            )
        if not r.ok:
            return jsonify({"error":r.text[:1000]}), r.status_code
        return jsonify(r.json())
    except requests.RequestException as e:
        return jsonify({"error":str(e)}), 502

@app.route("/job-status/<job_id>")
def job_status(job_id):
    try:
        r = requests.get(ENGINE_URL + "/jobs/" + job_id, headers=engine_headers(), timeout=20)
        return (r.content, r.status_code, {"Content-Type":"application/json"})
    except requests.RequestException as e:
        return jsonify({"error":str(e)}), 502

@app.route("/job-result/<job_id>")
def job_result(job_id):
    try:
        r = requests.get(ENGINE_URL + "/jobs/" + job_id + "/result",
                         headers=engine_headers(), timeout=120)
        return Response(r.content, status=r.status_code,
                        content_type=r.headers.get("Content-Type","application/octet-stream"),
                        headers={"Content-Disposition":r.headers.get("Content-Disposition","attachment")})
    except requests.RequestException as e:
        return jsonify({"error":str(e)}), 502

@app.route("/health")
def health():
    return jsonify({"status":"online","engine_connected":engine_health()})

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT",5000)))
