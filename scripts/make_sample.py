"""Make a demo input video: an original procedural lakeside scene.

A tree, a swing, a lake and three seasons - drawn with numpy + PIL,
no external images. It exists so GridVideo can be tried (and tested)
before you feed it your own footage:

    python scripts/make_sample.py            # -> sample-input.mp4
    python -m gridvideo convert sample-input.mp4 -o reel.mp4
"""
import math
import subprocess
import sys

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

W, H, FPS, SECONDS = 810, 1008, 30, 9
rng = np.random.default_rng(7)
HORIZON, LAKE_BOT = int(H * 0.47), int(H * 0.74)

# season palettes: canopy shades, grass, sky top/bottom, lake
SEASONS = [
    dict(leaf=[(28, 74, 30), (46, 112, 38), (84, 152, 46), (150, 196, 74),
               (205, 228, 120), (240, 248, 175)],
         grass=(96, 166, 56), grass_d=(40, 96, 38), sky=(150, 205, 200),
         sky_b=(215, 240, 220), far=(58, 104, 92), lake=(38, 128, 150),
         lake_d=(22, 92, 122), trunk=(72, 48, 34)),
    dict(leaf=[(96, 38, 18), (150, 58, 16), (196, 92, 20), (228, 138, 30),
               (246, 186, 66), (252, 224, 140)],
         grass=(168, 152, 62), grass_d=(96, 96, 42), sky=(240, 196, 150),
         sky_b=(252, 226, 185), far=(120, 92, 80), lake=(46, 118, 138),
         lake_d=(30, 86, 110), trunk=(66, 42, 30)),
    dict(leaf=[(70, 84, 96), (110, 130, 145), (160, 185, 200), (205, 225, 235),
               (235, 245, 250), (250, 252, 255)],
         grass=(228, 238, 245), grass_d=(170, 190, 205), sky=(170, 195, 220),
         sky_b=(225, 238, 248), far=(120, 145, 165), lake=(90, 135, 165),
         lake_d=(62, 105, 140), trunk=(58, 48, 44)),
]


def lerp(a, b, k):
    return tuple(int(x + (y - x) * k) for x, y in zip(a, b))


def palette(t):
    """Summer -> autumn -> winter, holding each, easing between."""
    seg = min(1.999, t / SECONDS * 2) if t else 0
    i, f = int(seg), seg - int(seg)
    k = 0.0 if f < 0.38 else (f - 0.38) / 0.42
    k = min(1.0, k); k = k * k * (3 - 2 * k)
    a, b = SEASONS[i], SEASONS[min(2, i + 1)]
    out = {key: lerp(a[key], b[key], k) for key in a if key != "leaf"}
    out["leaf"] = [lerp(x, y, k) for x, y in zip(a["leaf"], b["leaf"])]
    out["season"], out["k"] = i + k, k
    return out


# --- fixed scenery points (seeded, so nothing flickers) -------------------
def canopy_points(n=1500):
    pts = []
    while len(pts) < n:
        x, y = rng.uniform(-40, W + 40), rng.uniform(-30, H * 0.52)
        # big crown across the top, drooping curtains at the sides
        crown = ((x - W * 0.55) / (W * 0.72)) ** 2 + ((y - H * 0.02) / (H * 0.30)) ** 2
        left = ((x - W * 0.10) / (W * 0.20)) ** 2 + ((y - H * 0.30) / (H * 0.24)) ** 2
        right = ((x - W * 0.92) / (W * 0.24)) ** 2 + ((y - H * 0.22) / (H * 0.22)) ** 2
        gap = ((x - W * 0.52) / (W * 0.26)) ** 2 + ((y - H * 0.34) / (H * 0.17)) ** 2
        if min(crown, left, right) < rng.uniform(0.55, 1.05) and gap > 0.55:
            light = np.clip(1.15 - y / (H * 0.55) - abs(x - W * 0.35) / W
                            + rng.normal(0, 0.28), 0, 1)
            pts.append((x, y, rng.uniform(7, 20), light, rng.uniform(0, 6.28)))
    return pts


CANOPY = canopy_points()
GRASS = [(rng.uniform(0, W), rng.uniform(LAKE_BOT, H), rng.uniform(6, 26),
          rng.uniform(0, 1)) for _ in range(420)]
FAR = [(x, HORIZON - 26 - 46 * abs(math.sin(x * 0.011)) - rng.uniform(0, 18))
       for x in range(-20, W + 40, 18)]
SPARK = [(rng.uniform(0, W), rng.uniform(HORIZON + 8, LAKE_BOT - 6),
          rng.uniform(0, 6.28), rng.uniform(1.5, 5)) for _ in range(260)]
LEAVES = [(rng.uniform(0, W), rng.uniform(0, 1), rng.uniform(0.5, 1.4),
           rng.uniform(0, 6.28)) for _ in range(90)]
SNOW = [(rng.uniform(0, W), rng.uniform(0, 1), rng.uniform(0.4, 1.1),
         rng.uniform(0, 6.28)) for _ in range(240)]


def gradient(top, bottom, h):
    k = np.linspace(0, 1, h)[:, None]
    return (np.array(top) * (1 - k) + np.array(bottom) * k).astype(np.uint8)


def frame(t):
    p = palette(t)
    img = Image.new("RGB", (W, H), p["sky"])
    sky = Image.fromarray(np.repeat(gradient(p["sky"], p["sky_b"], HORIZON)[:, None],
                                    W, axis=1))
    img.paste(sky, (0, 0))
    d = ImageDraw.Draw(img, "RGBA")
    # sun glow, far treeline, lake
    sx, sy = W * 0.34, H * 0.20
    for r, a in ((190, 40), (120, 55), (62, 90)):
        d.ellipse([sx - r, sy - r, sx + r, sy + r], fill=(255, 250, 215, a))
    d.polygon(FAR + [(W + 40, HORIZON + 4), (-20, HORIZON + 4)], fill=p["far"])
    lake = Image.fromarray(np.repeat(
        gradient(p["lake"], p["lake_d"], LAKE_BOT - HORIZON)[:, None], W, axis=1))
    img.paste(lake, (0, HORIZON))
    d = ImageDraw.Draw(img, "RGBA")
    for i in range(46):                                   # ripple lines
        y = HORIZON + 6 + i * (LAKE_BOT - HORIZON) / 46
        off = math.sin(t * 1.4 + i * 1.7) * 14
        for x in range(-40, W, 92):
            xx = x + off + (i * 37) % 60
            d.line([xx, y, xx + 26 + (i % 5) * 8, y],
                   fill=(220, 245, 245, 46 + (i % 4) * 22), width=2)
    for x, y, ph, r in SPARK:                             # sun sparkles
        a = max(0.0, math.sin(t * 3.2 + ph)) ** 6
        if a > 0.08:
            d.ellipse([x - r * 2, y - r / 2, x + r * 2, y + r / 2],
                      fill=(255, 255, 240, int(230 * a)))
    d.rectangle([0, LAKE_BOT, W, H], fill=p["grass"])
    for x, y, r, k in GRASS:
        d.ellipse([x - r * 2, y - r / 2, x + r * 2, y + r / 2],
                  fill=lerp(p["grass_d"], p["grass"], k) + (150,))
    d.polygon([(W * 0.38, H), (W * 0.72, LAKE_BOT + 30), (W, LAKE_BOT + 70),
               (W, H)], fill=p["grass_d"] + (120,))       # tree shadow

    # trunk + branch, right side
    d.polygon([(W * 0.845, H * 0.78), (W * 0.885, H * 0.30), (W * 0.93, H * 0.10),
               (W, 0), (W, H * 0.80), (W * 0.93, H * 0.79)], fill=p["trunk"])
    d.polygon([(W * 0.90, H * 0.20), (W * 0.50, H * 0.115), (W * 0.44, H * 0.13),
               (W * 0.88, H * 0.26)], fill=p["trunk"])
    for i in range(26):
        x = W * 0.87 + i * 4.4
        d.line([x, H * 0.12, x - 12, H * 0.79], fill=(0, 0, 0, 42), width=2)

    # swing: two ropes, gentle pendulum
    ang = math.radians(6.5) * math.sin(t * 2 * math.pi / 3.4)
    top_y, length = H * 0.145, H * 0.40
    seats = []
    for ax in (W * 0.455, W * 0.615):
        bx = ax + math.sin(ang) * length
        by = top_y + math.cos(ang) * length
        seats.append((bx, by))
        d.line([ax, top_y, bx, by], fill=(226, 208, 178), width=3)
    (x1, y1), (x2, y2) = seats
    d.polygon([(x1 - 16, y1), (x2 + 16, y2), (x2 + 12, y2 + 13), (x1 - 12, y1 + 13)],
              fill=(146, 104, 68))
    d.line([x1 - 16, y1, x2 + 16, y2], fill=(196, 152, 102), width=4)

    # canopy last, so leaves overlap ropes and trunk like a real tree
    sway = math.sin(t * 0.9) * 3
    for x, y, r, light, ph in CANOPY:
        shade = p["leaf"][min(5, int(light * 6))]
        xx = x + sway * math.sin(ph + t * 0.7)
        d.ellipse([xx - r, y - r * 0.8, xx + r, y + r * 0.8], fill=shade + (235,))

    s = p["season"]
    if 0.75 < s < 1.75:                                   # falling leaves
        for x, f, sp, ph in LEAVES:
            y = ((f + t * 0.055 * sp) % 1.0) * H
            xx = x + math.sin(t * 1.6 + ph) * 26
            d.ellipse([xx - 5, y - 3, xx + 5, y + 3], fill=p["leaf"][3] + (235,))
    if s > 1.55:                                          # snow
        for x, f, sp, ph in SNOW:
            y = ((f + t * 0.045 * sp) % 1.0) * H
            xx = x + math.sin(t + ph) * 16
            d.ellipse([xx - 3, y - 3, xx + 3, y + 3], fill=(255, 255, 255, 230))
    return img.filter(ImageFilter.GaussianBlur(1.1))


def main():
    out = sys.argv[1] if len(sys.argv) > 1 else "sample-input.mp4"
    enc = subprocess.Popen(
        ["ffmpeg", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24",
         "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-",
         "-f", "lavfi", "-i", "sine=frequency=196:sample_rate=44100",
         "-filter:a", "volume=0.05,afade=t=in:st=0:d=1,afade=t=out:st=8:d=1",
         "-c:v", "libx264", "-preset", "veryfast", "-crf", "17",
         "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", out],
        stdin=subprocess.PIPE)
    for n in range(FPS * SECONDS):
        enc.stdin.write(frame(n / FPS).tobytes())
        if n % 30 == 0:
            print(f"\r{n // FPS}/{SECONDS}s", end="")
    enc.stdin.close(); enc.wait()
    print(f"\n{out}")


if __name__ == "__main__":
    main()
