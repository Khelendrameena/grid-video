"""GridVideo engine: any video -> dot-matrix / LED grid video.

Pipeline (fast on purpose):
  ffmpeg decodes and scales each frame straight down to grid size
  (e.g. 180x224), numpy colour-grades that tiny frame and stamps the
  dots with one precomputed mask (no per-dot Python loops), ffmpeg
  encodes H.264 and muxes the original audio back in.

"Reel mode" reproduces the look of code-art reels: the dot grid fills
the top 70% of a 9:16 frame, and the bottom 30% is a dark editor
panel showing this very file scrolling past, syntax highlighted,
with line numbers, a running indicator and a timer.
"""
from __future__ import annotations

import json
import math
import os
import re
import shutil
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

RESOLUTIONS = {
    "reel": (1080, 1920),        # 9:16, grid on top + code panel
    "vertical": (1080, 1920),    # 9:16 full-frame grid
    "landscape": (1920, 1080),
    "square": (1080, 1080),
    "original": None,
}
PALETTES = ("vivid", "original", "retro", "mono", "gameboy")
SHAPES = ("square", "circle", "rounded")

GAMEBOY = np.array([[15, 56, 15], [48, 98, 48], [139, 172, 15],
                    [155, 188, 15]], dtype=np.float32)
BAYER4 = (np.array([[0, 8, 2, 10], [12, 4, 14, 6],
                    [3, 11, 1, 9], [15, 7, 13, 5]], dtype=np.float32) / 16.0 - 0.5)


@dataclass
class Settings:
    cols: int = 180                 # dots across (reference look ~180)
    shape: str = "square"           # square | circle | rounded
    dot_size: float = 0.72          # dot width as a fraction of the cell
    background: str = "#050707"
    brightness: float = 1.05
    saturation: float = 1.35
    contrast: float = 1.08
    glow: float = 0.14              # how much dot colour bleeds into gaps
    palette: str = "vivid"
    dithering: bool = False
    output: str = "reel"            # reel|vertical|landscape|square|original
    fps: float = 0.0                # 0 = keep source fps
    audio: bool = True
    hud: bool = True                # timer + stats (reel mode; optional else)
    handle: str = "@khelendra"
    filename: str = "gridvideo.py"
    code_speed: float = 2.2         # code panel scroll, lines per second
    crf: int = 18

    def clean(self) -> "Settings":
        self.cols = int(min(320, max(40, self.cols)))
        self.shape = self.shape if self.shape in SHAPES else "square"
        self.palette = self.palette if self.palette in PALETTES else "vivid"
        self.output = self.output if self.output in RESOLUTIONS else "reel"
        self.dot_size = float(min(1.0, max(0.3, self.dot_size)))
        self.glow = float(min(0.5, max(0.0, self.glow)))
        for k in ("brightness", "saturation", "contrast"):
            setattr(self, k, float(min(2.5, max(0.2, getattr(self, k)))))
        self.fps = float(min(60, max(0, self.fps)))
        self.code_speed = float(min(12, max(0, self.code_speed)))
        self.crf = int(min(32, max(12, self.crf)))
        if not re.fullmatch(r"#[0-9a-fA-F]{6}", str(self.background)):
            self.background = "#050707"
        self.handle = str(self.handle)[:32] or "@khelendra"
        self.filename = (re.sub(r"[^\w.\- ]", "", str(self.filename))[:40]
                         or "gridvideo.py")
        return self


def hex_rgb(s: str) -> np.ndarray:
    return np.array([int(s[i:i + 2], 16) for i in (1, 3, 5)], dtype=np.float32)


# ---------------------------------------------------------------- ffmpeg

def need_ffmpeg() -> None:
    if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
        raise RuntimeError(
            "ffmpeg not found. Install it first:\n"
            "  WSL/Ubuntu : sudo apt install ffmpeg\n"
            "  Windows    : winget install Gyan.FFmpeg   (then reopen terminal)")


def probe(path: str | Path) -> dict:
    need_ffmpeg()
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-print_format", "json",
         "-show_streams", "-show_format", str(path)],
        capture_output=True, text=True)
    if out.returncode != 0:
        raise RuntimeError(f"Could not read that video: {out.stderr.strip()[-300:]}")
    data = json.loads(out.stdout)
    v = next((s for s in data["streams"] if s["codec_type"] == "video"), None)
    if v is None:
        raise RuntimeError("That file has no video stream.")
    num, _, den = (v.get("avg_frame_rate") or "30/1").partition("/")
    fps = float(num) / float(den or 1) if float(den or 1) else 30.0
    # phone videos often carry a rotation flag
    rot = 0
    for sd in v.get("side_data_list", []):
        rot = abs(int(sd.get("rotation", 0))) or rot
    w, h = int(v["width"]), int(v["height"])
    if rot in (90, 270):
        w, h = h, w
    return {"width": w, "height": h, "fps": round(fps, 3) or 30.0,
            "duration": float(data["format"].get("duration") or 0),
            "audio": any(s["codec_type"] == "audio" for s in data["streams"]),
            "codec": v.get("codec_name", "?")}


# ---------------------------------------------------------------- colour

def grade(small: np.ndarray, s: Settings) -> np.ndarray:
    """Colour-grade the tiny grid-sized frame (float32, cheap)."""
    x = small.astype(np.float32)
    sat, con, bri = s.saturation, s.contrast, s.brightness
    if s.palette == "original":
        sat = con = bri = 1.0
    elif s.palette == "vivid":
        pass                                    # use the slider values
    x = (x - 127.5) * con + 127.5
    luma = (x @ np.array([0.299, 0.587, 0.114], dtype=np.float32))[..., None]
    x = (luma + (x - luma) * sat) * bri

    if s.palette == "mono":
        g = np.clip(luma * bri, 0, 255)
        x = g * np.array([0.92, 1.0, 0.95], dtype=np.float32)  # faint green LED
    elif s.palette == "gameboy":
        idx = np.clip((luma[..., 0] / 256.0 * 4).astype(int), 0, 3)
        x = GAMEBOY[idx]
    elif s.palette == "retro" or s.dithering:
        levels = 5 if s.palette == "retro" else 8
        if s.palette == "retro":
            x = x * np.array([1.06, 0.98, 0.88], dtype=np.float32) + 6
        step = 255.0 / (levels - 1)
        if s.dithering:
            h, w = x.shape[:2]
            tile = np.tile(BAYER4, (math.ceil(h / 4), math.ceil(w / 4)))[:h, :w]
            x = x + tile[..., None] * step
        x = np.round(np.clip(x, 0, 255) / step) * step
    return np.clip(x, 0, 255)


# ---------------------------------------------------------------- dots

class DotRenderer:
    """Stamps a grid-sized frame into a full-size dot-matrix image."""

    def __init__(self, width: int, height: int, s: Settings):
        self.w, self.h, self.s = width, height, s
        self.cell = max(3, round(width / s.cols))
        self.cols = width // self.cell
        self.rows = height // self.cell
        c = self.cell
        yy, xx = np.mgrid[0:c, 0:c].astype(np.float32)
        d = (np.stack([xx, yy]) - (c - 1) / 2.0) / (c / 2.0)   # -1..1
        r = s.dot_size
        if s.shape == "circle":
            cell_mask = (d[0] ** 2 + d[1] ** 2) <= r ** 2
        elif s.shape == "rounded":                              # superellipse
            cell_mask = (np.abs(d[0]) ** 4 + np.abs(d[1]) ** 4) <= r ** 4
        else:                                                    # square
            cell_mask = (np.abs(d[0]) <= r) & (np.abs(d[1]) <= r)
        if not cell_mask.any():
            cell_mask[c // 2, c // 2] = True
        self.mask = np.tile(cell_mask, (self.rows, self.cols))[..., None]
        self.bg = hex_rgb(s.background)

    def render(self, small: np.ndarray) -> np.ndarray:
        s = self.s
        colours = grade(small[:self.rows, :self.cols], s)
        big = np.repeat(np.repeat(colours, self.cell, axis=0), self.cell, axis=1)
        gaps = self.bg + big * s.glow if s.glow else np.broadcast_to(self.bg, big.shape)
        art = np.where(self.mask, big, gaps)
        out = np.empty((self.h, self.w, 3), dtype=np.float32)
        out[:] = self.bg
        y = (self.h - art.shape[0]) // 2
        x = (self.w - art.shape[1]) // 2
        out[y:y + art.shape[0], x:x + art.shape[1]] = art
        return np.clip(out, 0, 255).astype(np.uint8)


# ---------------------------------------------------------------- fonts

_FONT_CANDIDATES = [
    "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf",
    "/usr/share/fonts/truetype/noto/NotoSansMono-Regular.ttf",
    "C:/Windows/Fonts/consola.ttf", "C:/Windows/Fonts/cour.ttf",
    "/System/Library/Fonts/Menlo.ttc",
]


def mono_font(size: int) -> ImageFont.FreeTypeFont:
    for p in _FONT_CANDIDATES:
        if os.path.exists(p):
            return ImageFont.truetype(p, size)
    return ImageFont.load_default()


# ---------------------------------------------------------------- code panel

KEYWORDS = set("""def class return if elif else for while import from as with
try except finally raise lambda None True False and or not in is pass break
continue yield global assert del async await""".split())
C = {"bg": (10, 16, 15), "bar": (13, 20, 19), "text": (198, 208, 198),
     "dim": (105, 122, 112), "line": (72, 88, 82), "kw": (224, 122, 95),
     "fn": (140, 210, 140), "str": (222, 196, 120), "num": (240, 170, 100),
     "com": (120, 140, 125), "self": (160, 190, 200), "green": (120, 230, 150)}
TOKEN = re.compile(r"""(?P<com>\#.*$)|(?P<str>[furbFURB]{0,2}'(?:[^'\\]|\\.)*'
    |[furbFURB]{0,2}"(?:[^"\\]|\\.)*")|(?P<num>\b\d[\d_.eExXa-fA-F]*\b)
    |(?P<word>[A-Za-z_]\w*)|(?P<ws>\s+)|(?P<punc>.)""", re.X)


def _tokens(line: str):
    prev = ""
    for m in TOKEN.finditer(line):
        kind, text = m.lastgroup, m.group()
        if kind == "word":
            if text in KEYWORDS:
                kind = "kw"
            elif prev in ("def", "class"):
                kind = "fn"
            elif text in ("self", "np", "cls"):
                kind = "self"
            else:
                kind = "text"
        elif kind in ("ws", "punc"):
            kind = "text"
        if text.strip():
            prev = text
        yield text, C.get(kind, C["text"])


class CodePanel:
    """The editor panel: this program's own source, scrolling."""

    def __init__(self, width: int, height: int, s: Settings, fps: float):
        self.w, self.h, self.s, self.fps = width, height, s, fps
        scale = width / 1080.0
        self.bar = int(58 * scale)
        self.line_h = int(34 * scale)
        self.font = mono_font(int(25 * scale))
        self.small = mono_font(int(24 * scale))
        source = Path(__file__).read_text(encoding="utf-8").splitlines()
        # open on the interesting part, not the imports
        self.start = next((i for i, l in enumerate(source)
                           if l.startswith("class DotRenderer")), 0) - 4
        self.strip = self._render_strip(source, scale)

    def _render_strip(self, lines, scale) -> Image.Image:
        img = Image.new("RGB", (self.w, self.line_h * (len(lines) + 2)), C["bg"])
        d = ImageDraw.Draw(img)
        gutter = int(92 * scale)
        char_w = self.font.getlength("M")
        for i, line in enumerate(lines):
            y = i * self.line_h + int(4 * scale)
            if line.startswith("def ") or line.startswith("class "):
                d.rectangle([0, i * self.line_h, self.w,
                             (i + 1) * self.line_h], fill=(18, 30, 26))
            d.text((gutter - int(18 * scale), y), str(i + 1),
                   font=self.font, fill=C["line"], anchor="ra")
            x = gutter
            for text, colour in _tokens(line.expandtabs(4)):
                if x > self.w:
                    break
                if text.strip():
                    d.text((x, y), text, font=self.font, fill=colour)
                x += char_w * len(text)
        return img

    def frame(self, t: float) -> Image.Image:
        img = Image.new("RGB", (self.w, self.h), C["bg"])
        body = self.h - self.bar
        span = max(1, self.strip.height - body)
        off = int((max(0, self.start) * self.line_h
                    + t * self.s.code_speed * self.line_h) % span)
        img.paste(self.strip.crop((0, off, self.w, off + body)), (0, self.bar))
        d = ImageDraw.Draw(img)
        d.rectangle([0, 0, self.w, self.bar], fill=C["bar"])
        d.line([0, self.bar - 1, self.w, self.bar - 1], fill=(30, 44, 40))
        pad = int(22 * self.w / 1080)
        d.text((pad, self.bar // 2), self.s.filename, font=self.small,
               fill=C["text"], anchor="lm")
        label = f"running  ·  {self.fps:g} fps"
        tw = d.textlength(label, font=self.small)
        cy = self.bar // 2
        d.ellipse([self.w - pad - tw - 30, cy - 7, self.w - pad - tw - 16, cy + 7],
                  fill=C["green"])
        d.text((self.w - pad, cy), label, font=self.small, fill=C["text"], anchor="rm")
        return img


def draw_hud(img: Image.Image, t: float, frame_no: int, dots: DotRenderer,
             s: Settings, fps: float, art_h: int) -> None:
    """Timer top-right, handle + live stats bottom-left, with a soft shadow."""
    d = ImageDraw.Draw(img)
    scale = img.width / 1080.0
    font = mono_font(int(26 * scale))
    pad = int(22 * scale)

    def text(xy, msg, anchor="la", fill=(240, 246, 240)):
        d.text((xy[0] + 2, xy[1] + 2), msg, font=font, fill=(0, 0, 0), anchor=anchor)
        d.text(xy, msg, font=font, fill=fill, anchor=anchor)

    text((img.width - pad, pad), f"● t {t:05.2f}s", anchor="ra")
    line = int(36 * scale)
    text((pad, art_h - line * 2 - pad // 2), s.handle)
    text((pad, art_h - line - pad // 2),
         f"frame {frame_no}    dots {dots.cols * dots.rows:,}    "
         f"{dots.cols}×{dots.rows}    {fps:g} fps", fill=(214, 228, 214))


# ---------------------------------------------------------------- convert

@dataclass
class Layout:
    out_w: int
    out_h: int
    art_h: int
    panel_h: int = 0


def layout_for(s: Settings, info: dict) -> Layout:
    if s.output == "original":
        w, h = info["width"] // 2 * 2, info["height"] // 2 * 2
        return Layout(w, h, h)
    w, h = RESOLUTIONS[s.output]
    if s.output == "reel":
        panel = int(h * 0.30) // 2 * 2
        return Layout(w, h, h - panel, panel)
    return Layout(w, h, h)


def _vf(dots: DotRenderer, lay: Layout, fps: float | None) -> str:
    ar = lay.out_w / lay.art_h
    parts = []
    if fps:
        parts.append(f"fps={fps:g}")
    parts.append(f"crop='min(iw,ih*{ar:.6f})':'min(ih,iw/{ar:.6f})'")
    parts.append(f"scale={dots.cols}:{dots.rows}:flags=area")
    return ",".join(parts)


class Converter:
    def __init__(self, src: str | Path, s: Settings):
        self.src, self.s = str(src), s.clean()
        self.info = probe(src)
        self.fps = s.fps or min(self.info["fps"], 30.0)
        self.lay = layout_for(s, self.info)
        self.dots = DotRenderer(self.lay.out_w, self.lay.art_h, s)
        self.panel = (CodePanel(self.lay.out_w, self.lay.panel_h, s, self.fps)
                      if self.lay.panel_h else None)

    def compose(self, small: np.ndarray, t: float, frame_no: int) -> np.ndarray:
        art = self.dots.render(small)
        if not self.panel and not self.s.hud:
            return art
        img = Image.new("RGB", (self.lay.out_w, self.lay.out_h), (5, 7, 7))
        img.paste(Image.fromarray(art), (0, 0))
        if self.panel:
            img.paste(self.panel.frame(t), (0, self.lay.art_h))
        if self.s.hud:
            draw_hud(img, t, frame_no, self.dots, self.s, self.fps, self.lay.art_h)
        return np.asarray(img)

    def preview(self, at: float | None = None) -> Image.Image:
        """One finished frame, fast - so settings can be judged first."""
        t = self.info["duration"] * 0.25 if at is None else at
        t = max(0.0, min(t, max(0.0, self.info["duration"] - 0.05)))
        cmd = ["ffmpeg", "-v", "error", "-ss", f"{t:.3f}", "-i", self.src,
               "-frames:v", "1", "-vf", _vf(self.dots, self.lay, None),
               "-f", "rawvideo", "-pix_fmt", "rgb24", "-"]
        raw = subprocess.run(cmd, capture_output=True).stdout
        need = self.dots.cols * self.dots.rows * 3
        if len(raw) < need:
            raise RuntimeError("Could not grab a preview frame from that video.")
        small = np.frombuffer(raw[:need], np.uint8).reshape(
            self.dots.rows, self.dots.cols, 3)
        return Image.fromarray(self.compose(small, t, int(t * self.fps)))

    def convert(self, dst: str | Path, progress=None, cancel=None) -> dict:
        s, lay, dots = self.s, self.lay, self.dots
        total = max(1, int(round(self.info["duration"] * self.fps)))
        dec = subprocess.Popen(
            ["ffmpeg", "-v", "error", "-i", self.src, "-an",
             "-vf", _vf(dots, lay, self.fps),
             "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
            stdout=subprocess.PIPE)
        cmd = ["ffmpeg", "-y", "-v", "error",
               "-f", "rawvideo", "-pix_fmt", "rgb24",
               "-s", f"{lay.out_w}x{lay.out_h}", "-r", f"{self.fps:g}", "-i", "-"]
        keep_audio = s.audio and self.info["audio"]
        if keep_audio:
            cmd += ["-i", self.src, "-map", "0:v", "-map", "1:a:0",
                    "-c:a", "aac", "-b:a", "160k", "-shortest"]
        cmd += ["-c:v", "libx264", "-preset", "veryfast", "-crf", str(s.crf),
                "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(dst)]
        enc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=subprocess.PIPE)

        size = dots.cols * dots.rows * 3
        started, n = time.time(), 0
        try:
            while True:
                if cancel is not None and cancel():
                    dec.kill(); enc.kill()
                    raise RuntimeError("Cancelled.")
                raw = dec.stdout.read(size)
                if len(raw) < size:
                    break
                small = np.frombuffer(raw, np.uint8).reshape(dots.rows, dots.cols, 3)
                enc.stdin.write(self.compose(small, n / self.fps, n).tobytes())
                n += 1
                if progress and (n % 5 == 0 or n == total):
                    el = time.time() - started
                    progress({"frame": n, "total": total,
                               "percent": min(99.0, n / total * 100),
                               "elapsed": el,
                               "eta": el / n * max(0, total - n) if n else 0,
                               "speed": n / el if el else 0})
        finally:
            dec.stdout.close(); dec.wait()
            if enc.stdin and not enc.stdin.closed:
                try:
                    enc.stdin.close()
                except BrokenPipeError:
                    pass
        err = enc.stderr.read().decode(errors="ignore")
        if enc.wait() != 0 or n == 0:
            raise RuntimeError(f"Encoding failed: {err.strip()[-400:] or 'no frames'}")
        if progress:
            progress({"frame": n, "total": total, "percent": 100.0,
                       "elapsed": time.time() - started, "eta": 0,
                       "speed": n / max(0.001, time.time() - started)})
        return {"frames": n, "width": lay.out_w, "height": lay.out_h,
                "fps": self.fps, "cols": dots.cols, "rows": dots.rows,
                "seconds": round(time.time() - started, 1),
                "size_mb": round(Path(dst).stat().st_size / 1e6, 2),
                "audio": keep_audio}
