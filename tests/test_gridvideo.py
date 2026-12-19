import numpy as np, subprocess, sys
sys.path.insert(0, ".")
from gridvideo.engine import DotRenderer, Settings, Converter, grade, layout_for

def test_dots_have_dark_gaps():
    s = Settings(cols=180).clean(); r = DotRenderer(1080, 1344, s)
    assert (r.cols, r.rows, r.cell) == (180, 224, 6)
    out = r.render(np.full((224,180,3), 255, np.uint8))
    assert out.shape == (1344,1080,3) and out.max() == 255 and out.min() < 80

def test_shapes_and_palettes():
    small = (np.random.default_rng(1).random((50,60,3))*255).astype(np.uint8)
    for shape in ("square","circle","rounded"):
        DotRenderer(600,500,Settings(cols=60,shape=shape).clean()).render(small)
    for pal in ("vivid","original","retro","mono","gameboy"):
        assert grade(small, Settings(palette=pal, dithering=True).clean()).shape == small.shape

def test_reel_layout():
    lay = layout_for(Settings(output="reel").clean(), {"width":810,"height":1008})
    assert (lay.out_w, lay.out_h) == (1080,1920) and lay.art_h + lay.panel_h == 1920

def test_convert_end_to_end(tmp_path):
    src = tmp_path/"in.mp4"
    subprocess.run(["ffmpeg","-y","-v","error","-f","lavfi","-i","testsrc2=size=320x400:rate=10:duration=1",
                    "-f","lavfi","-i","sine=frequency=440:duration=1","-c:a","aac","-shortest",str(src)],check=True)
    seen=[]
    r = Converter(src, Settings(output="reel", cols=120)).convert(tmp_path/"out.mp4", progress=seen.append)
    assert r["frames"] >= 9 and r["audio"] and seen[-1]["percent"] == 100.0
    assert Converter(src, Settings(output="square")).preview().size == (1080,1080)
