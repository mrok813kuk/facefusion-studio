from flask import Flask, request, render_template_string, redirect, url_for, send_from_directory
from pathlib import Path
from werkzeug.utils import secure_filename

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 500 * 1024 * 1024

BASE = Path.home() / "facefusion-client"
SOURCE = BASE / "uploads/source"
TARGET = BASE / "uploads/target"
OUTPUT = BASE / "outputs"

for folder in [SOURCE, TARGET, OUTPUT]:
    folder.mkdir(parents=True, exist_ok=True)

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
.preview{min-height:260px;background:#141a28;border:1px dashed #46516a;border-radius:10px;display:flex;align-items:center;justify-content:center;text-align:center;color:#aab4ca;padding:15px}
.preview img,.preview video{max-width:100%;max-height:340px}
.status{color:#8bd9a5;font-size:13px}
small{color:#9ca8bf}
@media(max-width:750px){.layout{grid-template-columns:1fr;padding:12px}}
</style>
</head>
<body>
<header>
<h2>FaceFusion Studio</h2>
<small>Phone Client · Railway processing engine</small>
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
<select><option>Reference</option><option>One</option><option>Many</option></select>

<label>Face selector order</label>
<select><option>Large-small</option><option>Left-right</option><option>Right-left</option></select>

<label>Face index</label>
<input type="number" value="0" min="0">
</div>

<div class="panel">
<h3>Face Swapper</h3>
<label>Model</label>
<select>
<option>inswapper_128</option>
<option>uniface_256</option>
</select>

<label>Pixel boost</label>
<select>
<option>128x128</option>
<option>256x256</option>
<option>512x512</option>
</select>
</div>

<div class="panel">
<h3>Processing</h3>
<p class="status">Railway engine: Not connected</p>
<button disabled>Start Face Swap</button>
<p><small>Processing activates after Railway deployment.</small></p>
</div>
</aside>

<main class="main">
<div class="panel">
<h3>Preview Workspace</h3>
<div class="preview">
<div>
<strong>Source Face Preview</strong>
{% if source_name %}
<img src="/media/source/{{source_name}}" style="max-width:100%;max-height:300px;display:block;margin:15px auto">
{% else %}<p>No source uploaded</p>{% endif %}
</div>
</div>
<br>
<div class="preview">
<div>
<strong>Target Media Preview</strong>
{% if target_name %}
{% if target_name.lower().endswith(('.mp4','.mov','.webm','.mkv')) %}
<video src="/media/target/{{target_name}}" controls playsinline style="max-width:100%;max-height:300px"></video>
{% else %}
<img src="/media/target/{{target_name}}" style="max-width:100%;max-height:300px">
{% endif %}
{% else %}<p>No target uploaded</p>{% endif %}
</div>
</div>
</div>

<div class="panel">
<h3>Output</h3>
<div class="preview">
<div>
<strong>Processed result will appear here</strong>
<p>Waiting for processing engine connection</p>
</div>
</div>
</div>

<div class="panel">
<h3>System Status</h3>
<p class="status">Phone interface: Online</p>
<p class="status">File uploads: Available</p>
<p>FaceFusion engine: Not connected</p>
<p>Railway server: Pending deployment</p>
</div>
</main>
</div>
</body>
</html>
"""

def save_upload(folder):
    file = request.files.get("file")
    if not file or not file.filename:
        return redirect(url_for("home"))
    name = secure_filename(file.filename)
    if not name:
        return redirect(url_for("home"))
    file.save(folder / name)
    return redirect(url_for("home"))

@app.route("/")
def home():
    sources = sorted(p.name for p in SOURCE.iterdir() if p.is_file())
    targets = sorted(p.name for p in TARGET.iterdir() if p.is_file())
    return render_template_string(
        HTML,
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
        return {"error": "Not found"}, 404
    return send_from_directory(folders[kind], filename)

@app.route("/health")
def health():
    return {"status":"online","engine":"not_connected"}

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(__import__("os").environ.get("PORT", 5000)))
