import argparse, sys
from .engine import Converter, Settings

def main():
    p = argparse.ArgumentParser(prog="gridvideo", description="Any video -> dot-matrix grid video")
    sub = p.add_subparsers(dest="cmd")
    w = sub.add_parser("web", help="open the local web page")
    w.add_argument("--port", type=int, default=8600); w.add_argument("--no-browser", action="store_true")
    for name in ("convert", "preview"):
        c = sub.add_parser(name)
        c.add_argument("input"); c.add_argument("-o", "--output-file", default=None)
        c.add_argument("--cols", type=int, default=180)
        c.add_argument("--shape", choices=["square","circle","rounded"], default="square")
        c.add_argument("--dot-size", type=float, default=0.72)
        c.add_argument("--background", default="#050707")
        c.add_argument("--glow", type=float, default=0.14)
        c.add_argument("--palette", choices=["vivid","original","retro","mono","gameboy"], default="vivid")
        c.add_argument("--saturation", type=float, default=1.35)
        c.add_argument("--brightness", type=float, default=1.05)
        c.add_argument("--contrast", type=float, default=1.08)
        c.add_argument("--dithering", action="store_true")
        c.add_argument("--output", choices=["reel","vertical","landscape","square","original"], default="reel")
        c.add_argument("--fps", type=float, default=0)
        c.add_argument("--crf", type=int, default=18)
        c.add_argument("--no-audio", action="store_true"); c.add_argument("--no-hud", action="store_true")
        c.add_argument("--handle", default="@khelendra"); c.add_argument("--filename", default="gridvideo.py")
        c.add_argument("--code-speed", type=float, default=2.2)
    a = p.parse_args()
    if a.cmd in (None, "web"):
        from .web import serve
        serve(getattr(a, "port", 8600), not getattr(a, "no_browser", False)); return
    s = Settings(cols=a.cols, shape=a.shape, dot_size=a.dot_size, background=a.background,
        glow=a.glow, palette=a.palette, saturation=a.saturation, brightness=a.brightness,
        contrast=a.contrast, dithering=a.dithering, output=a.output, fps=a.fps, crf=a.crf,
        audio=not a.no_audio, hud=not a.no_hud, handle=a.handle, filename=a.filename,
        code_speed=a.code_speed)
    conv = Converter(a.input, s)
    if a.cmd == "preview":
        out = a.output_file or "preview.jpg"; conv.preview().save(out, quality=94); print(out); return
    out = a.output_file or "gridvideo.mp4"
    def show(p):
        bar = "#" * int(p["percent"] // 2.5)
        sys.stdout.write(f"\r[{bar:<40}] {p['percent']:5.1f}%  frame {p['frame']}/{p['total']}  {p['elapsed']:.0f}s  ETA {p['eta']:.0f}s ")
        sys.stdout.flush()
    r = conv.convert(out, progress=show)
    print(f"\nDone: {out}  {r['width']}x{r['height']}  {r['cols']}x{r['rows']} dots  {r['size_mb']} MB in {r['seconds']}s")

if __name__ == "__main__":
    main()
