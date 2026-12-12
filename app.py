import os
import shutil
import subprocess
import tempfile
import uuid

import yt_dlp
from flask import Flask, jsonify, render_template, request, send_file
from werkzeug.utils import secure_filename

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 2 * 1024 * 1024 * 1024  # 2 GB por subida

BASE_TMP = os.path.join(tempfile.gettempdir(), "yt_tool")
os.makedirs(BASE_TMP, exist_ok=True)


@app.after_request
def cors(resp):
    # Permite que la versión de GitHub Pages use este servidor local
    resp.headers["Access-Control-Allow-Origin"] = "*"
    resp.headers["Access-Control-Allow-Headers"] = "Content-Type"
    resp.headers["Access-Control-Allow-Private-Network"] = "true"
    resp.headers["Access-Control-Expose-Headers"] = "Content-Disposition"
    return resp


@app.route("/api/<path:_>", methods=["OPTIONS"])
def preflight(_):
    return "", 204


def new_workdir():
    d = os.path.join(BASE_TMP, uuid.uuid4().hex)
    os.makedirs(d)
    return d


def send_and_clean(path, workdir, download_name):
    resp = send_file(path, as_attachment=True, download_name=download_name)
    resp.call_on_close(lambda: shutil.rmtree(workdir, ignore_errors=True))
    return resp


def error(msg, code=400):
    return jsonify({"error": msg}), code


@app.route("/")
def index():
    return render_template("index.html")


# ---------- YouTube: información del video ----------
@app.route("/api/info")
def info():
    url = request.args.get("url", "").strip()
    if not url:
        return error("Falta la URL.")
    try:
        with yt_dlp.YoutubeDL({"quiet": True, "noplaylist": True, "skip_download": True}) as ydl:
            data = ydl.extract_info(url, download=False)
    except Exception as e:
        return error(f"No se pudo leer el video: {e}")
    heights = sorted({f.get("height") for f in data.get("formats", []) if f.get("height") and f.get("vcodec") != "none"}, reverse=True)
    return jsonify({
        "title": data.get("title"),
        "channel": data.get("uploader"),
        "duration": data.get("duration"),
        "thumbnail": data.get("thumbnail"),
        "heights": heights,
    })


# ---------- YouTube: descarga MP4 / MP3 ----------
@app.route("/api/download", methods=["POST"])
def download():
    body = request.get_json(silent=True) or {}
    url = (body.get("url") or "").strip()
    fmt = body.get("format", "mp4")
    quality = str(body.get("quality", "best"))
    if not url:
        return error("Falta la URL.")

    workdir = new_workdir()
    opts = {
        "quiet": True,
        "noplaylist": True,
        "outtmpl": os.path.join(workdir, "%(title)s.%(ext)s"),
        "restrictfilenames": False,
    }
    if fmt == "mp3":
        kbps = quality if quality in {"128", "192", "256", "320"} else "192"
        opts.update({
            "format": "bestaudio/best",
            "postprocessors": [{"key": "FFmpegExtractAudio", "preferredcodec": "mp3", "preferredquality": kbps}],
        })
    else:
        h = f"[height<={quality}]" if quality.isdigit() else ""
        opts.update({
            "format": f"bestvideo{h}[ext=mp4]+bestaudio[ext=m4a]/bestvideo{h}+bestaudio/best{h}",
            "merge_output_format": "mp4",
        })

    try:
        with yt_dlp.YoutubeDL(opts) as ydl:
            ydl.extract_info(url, download=True)
    except Exception as e:
        shutil.rmtree(workdir, ignore_errors=True)
        return error(f"Error al descargar: {e}")

    files = [f for f in os.listdir(workdir) if f.endswith("." + fmt)]
    if not files:
        shutil.rmtree(workdir, ignore_errors=True)
        return error("No se generó el archivo.", 500)
    path = os.path.join(workdir, files[0])
    return send_and_clean(path, workdir, files[0])


# ---------- Convertidor MP4 <-> MP3 ----------
@app.route("/api/convert", methods=["POST"])
def convert():
    mode = request.form.get("mode")
    kbps = request.form.get("bitrate", "192")
    if kbps not in {"128", "192", "256", "320"}:
        kbps = "192"
    up = request.files.get("file")
    if not up or not up.filename:
        return error("Sube un archivo.")
    if mode not in {"mp4-to-mp3", "mp3-to-mp4"}:
        return error("Modo inválido.")

    workdir = new_workdir()
    ext = os.path.splitext(up.filename)[1].lower() or ".bin"
    src = os.path.join(workdir, "input" + ext)
    up.save(src)
    stem = os.path.splitext(secure_filename(up.filename))[0] or "archivo"

    if mode == "mp4-to-mp3":
        out_name = stem + ".mp3"
        out = os.path.join(workdir, "output.mp3")
        cmd = ["ffmpeg", "-y", "-i", src, "-vn", "-c:a", "libmp3lame", "-b:a", f"{kbps}k", out]
    else:
        out_name = stem + ".mp4"
        out = os.path.join(workdir, "output.mp4")
        img = request.files.get("image")
        if img and img.filename:
            img_path = os.path.join(workdir, "cover" + (os.path.splitext(img.filename)[1].lower() or ".jpg"))
            img.save(img_path)
            visual = ["-loop", "1", "-framerate", "2", "-i", img_path]
            vf = "scale=1280:720:force_original_aspect_ratio=decrease,pad=1280:720:(ow-iw)/2:(oh-ih)/2,format=yuv420p"
        else:
            visual = ["-f", "lavfi", "-i", "color=c=black:s=1280x720:r=2"]
            vf = "format=yuv420p"
        cmd = ["ffmpeg", "-y", *visual, "-i", src, "-map", "0:v", "-map", "1:a",
               "-c:v", "libx264", "-tune", "stillimage", "-vf", vf,
               "-c:a", "aac", "-b:a", f"{kbps}k", "-shortest", "-movflags", "+faststart", out]

    proc = subprocess.run(cmd, capture_output=True, text=True)
    if proc.returncode != 0 or not os.path.exists(out):
        shutil.rmtree(workdir, ignore_errors=True)
        return error("FFmpeg no pudo convertir el archivo: " + proc.stderr[-300:], 500)
    return send_and_clean(out, workdir, out_name)


if __name__ == "__main__":
    if not shutil.which("ffmpeg"):
        print("⚠  FFmpeg no está instalado o no está en el PATH.")
    app.run(host="127.0.0.1", port=5000, debug=False, threaded=True)
