# GridVideo ▦

Convert **any video** into a dot-matrix / LED grid video — the code-art reel
look: small square pixels with dark gaps, vivid colours, a live HUD, and a
dark editor panel underneath showing the program's own source scrolling past.

Fully local. No APIs, no upload anywhere, no GPU needed.

## Run it (web page)

Needs Python 3.10+ and **ffmpeg**:

- WSL / Ubuntu: `sudo apt install ffmpeg`
- Windows: `winget install Gyan.FFmpeg` (then reopen the terminal)

```bash
git clone https://github.com/Khelendrameena/grid-video
cd grid-video
python3 -m venv .venv && source .venv/bin/activate     # Windows: .venv\Scripts\activate
pip install -r requirements.txt
python -m gridvideo web
```

Browser opens at **http://localhost:8600**. Drop a video, preview one real
frame, tweak, convert, download. Progress shows percent, frame count,
elapsed and ETA the whole time.

## Styles

- **🎬 Reel mode (default)** — 1080×1920, dot grid on the top 70%, code editor
  panel below (this program's real source, syntax highlighted, line numbers,
  `● running · 30 fps`), timer `t 01.10s` top-right, your handle + live stats.
- **▦ Full grid** — only the dots. Vertical, landscape, square or original size.

Settings: dots across (60–280, default 180 like the reference), square /
circle / rounded dots, dot size, gap glow, background colour, vivid /
original / retro / mono / Game Boy palettes, saturation, brightness,
contrast, dithering, FPS, quality, keep audio, handle, panel file name,
code scroll speed.

## CLI

```bash
python -m gridvideo convert in.mp4 -o out.mp4                    # reel mode
python -m gridvideo convert in.mp4 -o out.mp4 --output vertical --no-hud
python -m gridvideo convert in.mp4 --cols 120 --shape circle --palette retro --dithering
python -m gridvideo preview in.mp4 -o preview.jpg
```

## Demo input

`scripts/make_sample.py` draws an original procedural lakeside scene
(tree, swing, lake, summer → autumn → winter) so you can try the converter
before using your own footage:

```bash
python scripts/make_sample.py
python -m gridvideo convert sample-input.mp4 -o reel.mp4
```

## How it is fast

ffmpeg decodes and scales each frame straight down to grid size (180×224),
numpy grades that tiny frame and stamps all 40,320 dots with one precomputed
mask — no per-dot Python loops — then ffmpeg encodes H.264 and muxes the
original audio back. The code panel is rendered once as a tall strip and
cropped per frame.

Honest notes: the video is centre-cropped to the output shape (a landscape
clip in reel mode loses its sides); conversion is CPU work, roughly a few
seconds of render per second of 1080×1920 video on a laptop; very fine grids
(240+) get softened by H.264 chroma subsampling and by Instagram/WhatsApp
recompression — 150–190 dots survives upload best.
