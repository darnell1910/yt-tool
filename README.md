# YT Tool — Descargador de YouTube + Convertidor MP4/MP3

## Requisitos
- Python 3.9+
- FFmpeg en el PATH
  - Windows: `winget install Gyan.FFmpeg`
  - macOS: `brew install ffmpeg`
  - Linux: `sudo apt install ffmpeg`
- Deno (recomendado; yt-dlp lo usa para YouTube): https://deno.com

## Uso
```bash
pip install -r requirements.txt
python app.py
```
Abre http://127.0.0.1:5000

## Funciones
- **YouTube → MP4** (elige resolución) o **YouTube → MP3** (128–320 kbps)
- **MP4 → MP3**: extrae el audio
- **MP3 → MP4**: crea un video con imagen de portada (o fondo negro)

## Si YouTube falla
YouTube cambia seguido. Actualiza yt-dlp:
```bash
pip install -U yt-dlp
```

Úsalo solo con contenido propio, libre o con permiso del autor.
