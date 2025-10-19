from flask import Flask, request, send_from_directory, jsonify, redirect, url_for, Response
from werkzeug.utils import secure_filename
from PIL import Image, ImageDraw, ImageFont
import os
import io
import datetime
import statistics

# add cairosvg support for rasterizing SVG on server
try:
    import cairosvg
    HAVE_CAIROSVG = True
except Exception:
    cairosvg = None
    HAVE_CAIROSVG = False

# app.py
# Run: pip install Flask Pillow
# Start: python app.py
# Then open http://127.0.0.1:5000/

UPLOAD_DIR = "uploads"
ALLOWED_MIMES = {"image/png", "image/jpeg", "image/jpg", "image/svg+xml", "image/gif", "image/webp"}

app = Flask(__name__)
os.makedirs(UPLOAD_DIR, exist_ok=True)


@app.route("/")
def index():
    # Simple frontend: file upload, preview, sample images and list of uploaded images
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
    <button onclick="showSample('/sample.svg')">Show sample SVG</button>
    <button onclick="showSample('/sample.png')">Show sample PNG</button>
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

function showSample(path){
  showImage(path + '?' + Date.now());
}

function showImage(path){
  // path may be '/uploads/...' or '/sample.png' or '/sample.svg'
  serverImg.src = path;
  currentSource = path.split('?')[0]; // remove cache buster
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
  // compute selection in image coordinates (natural)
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
  // Only support raster images (uploads and sample.png)
  const filename = currentSource.startsWith('/uploads/') ? decodeURIComponent(currentSource.replace('/uploads/','')) : currentSource.replace('/','');
  // allow svg as well (will be rasterized server-side)
  if (filename.endsWith('.svg')){
    statsContent.textContent = 'SVG raster selection not supported.';
    return;
  }
  statsContent.textContent = 'Computing...';
  try {
    const res = await fetch('/stats', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ filename: filename, x: x, y: y, w: w, h: h })
    });
    const j = await res.json();
    if (!j.ok){ statsContent.textContent = 'Error: ' + j.error; return; }
    // display stats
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
  // ensure canvas overlays image after it loads/display size known
  resizeCanvas();
});
window.addEventListener('resize', resizeCanvas);

loadGallery();
</script>
</body>
</html>
"""


@app.route("/upload", methods=["POST"])
def upload():
    f = request.files.get("file")
    if not f:
        return jsonify({"ok": False, "error": "no file"})
    filename = secure_filename(f.filename)
    if not filename:
        return jsonify({"ok": False, "error": "invalid filename"})
    mimetype = f.mimetype or ""
    # allow common image mime types, but accept if startswith image/
    if mimetype not in ALLOWED_MIMES and not mimetype.startswith("image/"):
        return jsonify({"ok": False, "error": f"unsupported mime: {mimetype}"})
    # save file with timestamp to avoid collisions
    ts = datetime.datetime.utcnow().strftime("%Y%m%d%H%M%S%f")
    name = f"{ts}_{filename}"
    path = os.path.join(UPLOAD_DIR, name)
    f.save(path)
    # Optional: attempt to open with PIL to validate raster images (skip if svg)
    if mimetype != "image/svg+xml":
        try:
            with Image.open(path) as img:
                img.verify()
        except Exception:
            os.remove(path)
            return jsonify({"ok": False, "error": "invalid image file"})
    return jsonify({"ok": True, "name": name})


@app.route("/list")
def list_uploads():
    files = [fn for fn in os.listdir(UPLOAD_DIR) if os.path.isfile(os.path.join(UPLOAD_DIR, fn))]
    files.sort(reverse=True)
    return jsonify(files)


@app.route("/uploads/<path:filename>")
def uploaded_file(filename):
    # send file with correct mimetype; Flask will attempt to set it
    return send_from_directory(UPLOAD_DIR, filename, as_attachment=False)


@app.route("/sample.svg")
def sample_svg():
    svg = """<?xml version="1.0" encoding="UTF-8"?>
<svg width="600" height="200" xmlns="http://www.w3.org/2000/svg">
  <defs>
    <linearGradient id="g" x1="0" x2="1">
      <stop offset="0" stop-color="#ff8a00"/>
      <stop offset="1" stop-color="#e52e71"/>
    </linearGradient>
  </defs>
  <rect width="100%" height="100%" fill="#1e1e1e"/>
  <g transform="translate(30,30)">
    <rect width="540" height="140" rx="12" fill="url(#g)"/>
    <text x="270" y="80" font-size="36" fill="#fff" font-family="Arial" text-anchor="middle">Sample SVG image</text>
  </g>
</svg>
"""
    return Response(svg, mimetype="image/svg+xml")


@app.route("/sample.png")
def sample_png():
    # Dynamically create a PNG image using Pillow
    W, H = 600, 200
    image = Image.new("RGB", (W, H), (30, 30, 30))
    draw = ImageDraw.Draw(image)
    # Draw gradient-ish rectangle
    for x in range(W):
        r = int(255 * x / W)
        g = int(138 * (1 - x / W))
        b = int(128 * (x / W))
        draw.line([(x, 50), (x, 150)], fill=(r, g, b))
    # Draw text (default font)
    text = "Sample PNG image"
    try:
        font = ImageFont.truetype("arial.ttf", 36)
    except Exception:
        font = ImageFont.load_default()
    # get text bounding box (use textbbox for modern Pillow)
    try:
        bbox = draw.textbbox((0, 0), text, font=font)
        w = bbox[2] - bbox[0]
        h = bbox[3] - bbox[1]
    except Exception:
        # fallback for very old Pillow versions / fonts
        if hasattr(font, "getsize"):
            w, h = font.getsize(text)
        else:
            w, h = (len(text) * 6, 10)
    draw.text(((W - w) / 2, (H - h) / 2), text, fill=(255, 255, 255), font=font)

    buf = io.BytesIO()
    image.save(buf, format="PNG")
    buf.seek(0)
    return Response(buf.getvalue(), mimetype="image/png")

@app.route("/stats", methods=["POST"])
def stats():
    data = request.get_json(silent=True)
    if not data:
        return jsonify({"ok": False, "error": "invalid JSON"})
    filename = data.get("filename")
    try:
        x = int(data.get("x", 0))
        y = int(data.get("y", 0))
        w = int(data.get("w", 0))
        h = int(data.get("h", 0))
    except Exception:
        return jsonify({"ok": False, "error": "invalid coordinates"})
    if not filename:
        return jsonify({"ok": False, "error": "missing filename"})
    safe_name = secure_filename(filename)
    upload_path = os.path.join(UPLOAD_DIR, safe_name)
    img = None
    try:
        # SVG: rasterize to PNG via cairosvg (supports uploaded SVGs and sample.svg)
        if safe_name.lower().endswith(".svg"):
            if not HAVE_CAIROSVG:
                return jsonify({"ok": False, "error": "server missing cairosvg; pip install cairosvg"})
            if os.path.exists(upload_path) and os.path.isfile(upload_path):
                with open(upload_path, "rb") as f:
                    svg_bytes = f.read()
            elif safe_name == "sample.svg":
                resp = sample_svg()
                svg_bytes = resp.get_data()
            else:
                return jsonify({"ok": False, "error": "file not found"})
            try:
                png_bytes = cairosvg.svg2png(bytestring=svg_bytes)
                img = Image.open(io.BytesIO(png_bytes)).convert("RGB")
            except Exception as e:
                return jsonify({"ok": False, "error": "failed to rasterize svg: " + str(e)})
        else:
            if os.path.exists(upload_path) and os.path.isfile(upload_path):
                img = Image.open(upload_path).convert("RGB")
            elif safe_name == "sample.png":
                resp = sample_png()
                img = Image.open(io.BytesIO(resp.get_data())).convert("RGB")
            else:
                return jsonify({"ok": False, "error": "file not found or unsupported (only raster images)"} )
    except Exception as e:
        return jsonify({"ok": False, "error": "failed to load image: " + str(e)})
    # clamp rectangle to image bounds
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
            # population variance / stddev (pvariance/pstdev) to avoid errors for single sample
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
    # Use environment variable FLASK_DEBUG to control debug mode
    import os
    debug_mode = os.environ.get("FLASK_DEBUG", "False").lower() == "true"
    app.run(debug=debug_mode)