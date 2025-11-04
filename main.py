from flask import Flask, request, send_from_directory, jsonify, redirect, url_for, Response
from werkzeug.utils import secure_filename
from PIL import Image, ImageDraw, ImageFont
import os
import io
import datetime
import statistics
import urllib.parse
import re

try:
    import cairosvg
    HAVE_CAIROSVG = True
except Exception:
    cairosvg = None
    HAVE_CAIROSVG = False

UPLOAD_DIR = "uploads"
ALLOWED_MIMES = {"image/png", "image/jpeg", "image/jpg", "image/svg+xml", "image/gif", "image/webp"}

app = Flask(__name__)
os.makedirs(UPLOAD_DIR, exist_ok=True)


# This route serves the main HTML page of the application, including the file upload form, image previews, and the gallery of uploaded images.
@app.route("/")
def index():
    return """
<!doctype html>
<html>
<head>
  <meta charset="utf-8">
  <title>Image loader (jpg/png/svg/...)</title>
  <style>
    body { font-family: Arial, sans-serif; margin: 20px; }
    img.preview { max-width: 90%; max-height: 400px; border: 1px solid #ccc; margin-top: 10px; display:block; }
    .thumb { max-width: 150px; max-height: 150px; margin: 5px; border:1px solid #ddd; cursor:pointer; }
    #serverContainer { position: relative; display: inline-block; }
    #selCanvas { position: absolute; left: 0; top: 0; cursor: crosshair; }
    #statsBox { margin-top: 10px; padding: 8px; border: 1px solid #ccc; width: 600px; background: #fafafa; }
  </style>
</head>
<body>
  <h2>Image loader (supports jpg, png, svg, gif, webp)</h2>

  <section>
    <h3>Upload an image</h3>
    <form id="uploadForm" enctype="multipart/form-data" method="post" action="/upload">
      <input type="file" id="fileInput" name="file" accept="image/*">
      <button type="submit">Upload</button>
    </form>
    <div>
      <strong>Local preview:</strong><br>
      <img id="localPreview" class="preview" src="" alt="No preview">
    </div>
  </section>

  <section>
    <h3>Server samples / Selected image</h3>
    <div id="serverContainer">
      <img id="serverImg" class="preview" src="" alt="Server sample preview">
      <canvas id="selCanvas"></canvas>
    </div>
    <div id="statsBox">
      <strong>Selection stats (R, G, B):</strong>
      <div id="statsContent">Select a rectangular area on the image to compute mean / median / variance / stddev.</div>
    </div>
  </section>

  <section> 
    <h3>Uploaded images</h3>
    <div id="gallery"></div>
  </section>

<script>
const input = document.getElementById('fileInput');
const localPreview = document.getElementById('localPreview');
const serverImg = document.getElementById('serverImg');
const selCanvas = document.getElementById('selCanvas');
const statsContent = document.getElementById('statsContent');
let currentSource = null; // stores path or filename (e.g. '/uploads/name.png' or '/sample.png')
let isSvg = false; 

input.addEventListener('change', e => {
  const f = e.target.files[0];
  if (!f) { localPreview.src = ''; return; }
  const url = URL.createObjectURL(f);
  localPreview.src = url;
});

document.getElementById('uploadForm').addEventListener('submit', async function(e){
  e.preventDefault();
  const f = input.files[0];
  if (!f) { alert('Choose a file first'); return; }
  const fd = new FormData();
  fd.append('file', f);
  const res = await fetch('/upload', { method:'POST', body: fd });
  const j = await res.json();
  if (j.ok) { alert('Uploaded'); loadGallery(); } else { alert('Upload failed: ' + j.error); }
});

async function loadGallery(){
  const res = await fetch('/list');
  const arr = await res.json();
  const g = document.getElementById('gallery');
  g.innerHTML = '';
  arr.forEach(name => {
    const img = document.createElement('img');
    img.src = '/uploads/' + encodeURIComponent(name);
    img.className = 'thumb';
    img.title = name;
    img.addEventListener('click', () => { showImage('/uploads/' + encodeURIComponent(name)); });
    g.appendChild(img);
  });
}

function showImage(path){
  
  serverImg.src = path;
  currentSource = path.split('?')[0]; 
  statsContent.textContent = 'Select an area to compute stats.';
}

// Canvas selection logic 
let dragging = false; 
let startX = 0, startY = 0, curX = 0, curY = 0;

function resizeCanvas(){
  // match canvas to displayed image size and position
  const rect = serverImg.getBoundingClientRect();
  selCanvas.style.left = serverImg.offsetLeft + 'px';
  selCanvas.style.top = serverImg.offsetTop + 'px';
  selCanvas.width = serverImg.clientWidth;
  selCanvas.height = serverImg.clientHeight;
  selCanvas.style.width = serverImg.clientWidth + 'px';
  selCanvas.style.height = serverImg.clientHeight + 'px';
  draw();
}

function draw(){
  const ctx = selCanvas.getContext('2d'); 
  ctx.clearRect(0,0,selCanvas.width, selCanvas.height);
  if (dragging){
    const x = Math.min(startX, curX);
    const y = Math.min(startY, curY);
    const w = Math.abs(curX - startX);
    const h = Math.abs(curY - startY);
    ctx.fillStyle = 'rgba(0,0,0,0.25)';
    ctx.fillRect(0,0,selCanvas.width, selCanvas.height);
    ctx.clearRect(x, y, w, h);
    ctx.strokeStyle = 'yellow';
    ctx.lineWidth = 2;
    ctx.strokeRect(x + 0.5, y + 0.5, w, h);
  }
}

selCanvas.addEventListener('mousedown', function(e){
  if (!serverImg.src) return;
  dragging = true;
  const r = selCanvas.getBoundingClientRect();
  startX = e.clientX - r.left;
  startY = e.clientY - r.top;
  curX = startX; curY = startY;
  draw();
});
window.addEventListener('mousemove', function(e){
  if (!dragging) return;
  const r = selCanvas.getBoundingClientRect();
  curX = Math.max(0, Math.min(selCanvas.width, e.clientX - r.left));
  curY = Math.max(0, Math.min(selCanvas.height, e.clientY - r.top));
  draw();
});
window.addEventListener('mouseup', async function(e){
  if (!dragging) return;
  dragging = false;
  draw();
  
  const dispW = serverImg.clientWidth;
  const dispH = serverImg.clientHeight;
  const natW = serverImg.naturalWidth || dispW;
  const natH = serverImg.naturalHeight || dispH;
  const scaleX = natW / dispW;
  const scaleY = natH / dispH;
  const x = Math.round(Math.min(startX, curX) * scaleX);
  const y = Math.round(Math.min(startY, curY) * scaleY);
  const w = Math.max(1, Math.round(Math.abs(curX - startX) * scaleX));
  const h = Math.max(1, Math.round(Math.abs(curY - startY) * scaleY));
  if (!currentSource) return;
  
  const filename = currentSource.startsWith('/uploads/') ? decodeURIComponent(currentSource.replace('/uploads/','')) : currentSource.replace('/','');
  statsContent.textContent = 'Computing...';
  try {
    const res = await fetch('/stats', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ filename: filename, x: x, y: y, w: w, h: h })
    });
    const j = await res.json();
    if (!j.ok){ statsContent.textContent = 'Error: ' + j.error; return; } 
    function fmt(v){ return Number(v).toFixed(2); }
    statsContent.innerHTML = [
      `Pixels: ${j.pixels}`,
      `<br>R — mean: ${fmt(j.r.mean)}, median: ${fmt(j.r.median)}, variance: ${fmt(j.r.variance)}, stddev: ${fmt(j.r.stddev)}`,
      `<br>G — mean: ${fmt(j.g.mean)}, median: ${fmt(j.g.median)}, variance: ${fmt(j.g.variance)}, stddev: ${fmt(j.g.stddev)}`,
      `<br>B — mean: ${fmt(j.b.mean)}, median: ${fmt(j.b.median)}, variance: ${fmt(j.b.variance)}, stddev: ${fmt(j.b.stddev)}`
    ].join('');
  } catch (err){
    statsContent.textContent = 'Request failed: ' + err;
  }
});

serverImg.addEventListener('load', () => {
  
  resizeCanvas();
});
window.addEventListener('resize', resizeCanvas);

loadGallery();
</script>
</body>
</html>
"""

# This route handles the POST request for uploading image files. It saves the file to the UPLOAD_DIR with a timestamped filename and performs basic validation.
@app.route("/upload", methods=["POST"])
def upload():
    f = request.files.get("file")
    if not f:
        return jsonify({"ok": False, "error": "no file"})
    filename = secure_filename(f.filename)
    if not filename:
        return jsonify({"ok": False, "error": "invalid filename"})
    mimetype = f.mimetype or ""
    if mimetype not in ALLOWED_MIMES and not mimetype.startswith("image/"):
        return jsonify({"ok": False, "error": f"unsupported mime: {mimetype}"})
    ts = datetime.datetime.utcnow().strftime("%Y%m%d%H%M%S%f")
    name = f"{ts}_{filename}"
    path = os.path.join(UPLOAD_DIR, name)
    f.save(path)
    if mimetype != "image/svg+xml":
        try:
            with Image.open(path) as img:
                img.verify()
        except Exception:
            os.remove(path)
            return jsonify({"ok": False, "error": "invalid image file"})
    return jsonify({"ok": True, "name": name})

# This route returns a JSON array of filenames currently present in the UPLOAD_DIR, sorted by upload time (most recent first).
@app.route("/list")
def list_uploads():
    files = [fn for fn in os.listdir(UPLOAD_DIR) if os.path.isfile(os.path.join(UPLOAD_DIR, fn))]
    files.sort(reverse=True)
    return jsonify(files)

# This route serves static files from the UPLOAD_DIR. For SVG files, it dynamically checks and adds `width="100%"` and `height="100%"` attributes if they are missing, ensuring proper rendering in browsers.
@app.route("/uploads/<path:filename>")
def uploaded_file(filename):
    if filename.lower().endswith(".svg"):
        path = os.path.join(UPLOAD_DIR, filename)
        if not os.path.exists(path):
            return "File not found", 404
        with open(path, "r", encoding="utf-8") as f:
            svg_content = f.read()
        
        svg_tag_match = re.search(r"<svg[^>]*>", svg_content, re.IGNORECASE)
        if svg_tag_match:
            svg_tag = svg_tag_match.group(0)
            if 'width=' not in svg_tag and 'height=' not in svg_tag:
                modified_tag = svg_tag.replace(">", ' width="100%" height="100%">')
                svg_content = svg_content.replace(svg_tag, modified_tag, 1)

        return Response(svg_content, mimetype="image/svg+xml")
    return send_from_directory(UPLOAD_DIR, filename, as_attachment=False)

# This route calculates and returns statistical data (mean, median, variance, standard deviation) for the R, G, and B channels of a selected rectangular area within an image. It supports both raster images and SVG files (which are rasterized server-side).
@app.route("/stats", methods=["POST"])
def stats():
    data = request.get_json(silent=True)
    if not data:
        return jsonify({"ok": False, "error": "invalid JSON"})
    filename_raw = data.get("filename")
    try:
        x = int(data.get("x", 0))
        y = int(data.get("y", 0))
        w = int(data.get("w", 0))
        h = int(data.get("h", 0))
    except Exception:
        return jsonify({"ok": False, "error": "invalid coordinates"})
    if not filename_raw:
        return jsonify({"ok": False, "error": "missing filename"})
    
    safe_basename = secure_filename(filename_raw)
    upload_path = os.path.join(UPLOAD_DIR, safe_basename)
    img = None
    try:
        if not os.path.exists(upload_path) or not os.path.isfile(upload_path):
            return jsonify({"ok": False, "error": "File not found in uploads."})

        if safe_basename.lower().endswith(".svg"):
            if not HAVE_CAIROSVG:
                return jsonify({"ok": False, "error": "server missing cairosvg; pip install cairosvg"})
            else:
                try:
                    png_bytes = cairosvg.svg2png(url="file://" + os.path.abspath(upload_path))
                    img = Image.open(io.BytesIO(png_bytes)).convert("RGB")
                except Exception as e:
                    try:
                        with open(upload_path, "rb") as f:
                            svg_bytes = f.read()
                        png_bytes = cairosvg.svg2png(bytestring=svg_bytes)
                        img = Image.open(io.BytesIO(png_bytes)).convert("RGB")
                    except Exception as inner_e:
                        return jsonify({"ok": False, "error": f"Failed to rasterize SVG: {inner_e}"})
        else:
            img = Image.open(upload_path).convert("RGB")
    except Exception as e:
        return jsonify({"ok": False, "error": "failed to load image: " + str(e)})
    img_w, img_h = img.size
    left = max(0, min(img_w - 1, x))
    top = max(0, min(img_h - 1, y))
    right = max(left + 1, min(img_w, left + max(1, w)))
    bottom = max(top + 1, min(img_h, top + max(1, h)))
    try:
        crop = img.crop((left, top, right, bottom))
        pixels = list(crop.getdata())
        if not pixels:
            return jsonify({"ok": False, "error": "empty selection"})
        r_vals = [p[0] for p in pixels]
        g_vals = [p[1] for p in pixels]
        b_vals = [p[2] for p in pixels]
        def stats_for(arr):
            mean = statistics.mean(arr)
            median = statistics.median(arr)
            variance = statistics.pvariance(arr) if len(arr) > 1 else 0.0
            stddev = statistics.pstdev(arr) if len(arr) > 1 else 0.0
            return {"mean": mean, "median": median, "variance": variance, "stddev": stddev}
        res = {
            "ok": True,
            "pixels": len(pixels),
            "r": stats_for(r_vals),
            "g": stats_for(g_vals),
            "b": stats_for(b_vals),
            "rect": {"left": left, "top": top, "right": right, "bottom": bottom}
        }
        return jsonify(res)
    except Exception as e:
        return jsonify({"ok": False, "error": "failed to compute stats: " + str(e)})


if __name__ == "__main__":
    import os
    debug_mode = os.environ.get("FLASK_DEBUG", "False").lower() == "true"
    app.run(debug=debug_mode)