"""Local web page for GridVideo. Standard library only - no Flask.

Upload a video, tweak the grid, preview one real frame, then convert
with live progress (frames, percent, elapsed, ETA) and download.
"""
from __future__ import annotations

import io
import json
import re
import secrets
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse, parse_qs

from .engine import Converter, Settings, probe

WORK = Path.home() / ".gridvideo"
JOBS: dict[str, dict] = {}
LOCK = threading.Lock()
MAX_UPLOAD = 1024 * 1024 * 1024

PAGE = r"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>GridVideo — dot-matrix video maker</title><style>
*{box-sizing:border-box}body{margin:0;background:#070b0a;color:#dce8dc;
font:15px/1.5 ui-monospace,Consolas,Menlo,monospace}
header{padding:22px 28px 6px}h1{margin:0;font-size:26px;letter-spacing:.5px}
h1 span{color:#7de08f}.sub{color:#7d9184;margin-top:4px}
main{display:grid;grid-template-columns:400px 1fr;gap:22px;padding:20px 28px 40px}
@media(max-width:900px){main{grid-template-columns:1fr}}
.card{background:#0d1513;border:1px solid #1d2c27;border-radius:14px;padding:18px}
#drop{border:2px dashed #2b443a;border-radius:12px;padding:26px;text-align:center;
cursor:pointer;color:#9db4a6}#drop:hover,#drop.over{border-color:#7de08f;color:#dce8dc}
label{display:block;margin:14px 0 4px;color:#9db4a6;font-size:13px}
label b{color:#7de08f;float:right;font-weight:600}
input[type=range]{width:100%;accent-color:#7de08f}
select,input[type=text],input[type=number]{width:100%;background:#08100e;color:#dce8dc;
border:1px solid #24362f;border-radius:8px;padding:9px;font:inherit}
.row{display:grid;grid-template-columns:1fr 1fr;gap:12px}
.check{display:flex;gap:8px;align-items:center;margin:12px 0 0;color:#c4d4c6}
button{background:#7de08f;color:#06120a;border:0;border-radius:10px;padding:13px 18px;
font:700 15px ui-monospace,Consolas,monospace;cursor:pointer;width:100%;margin-top:16px}
button.ghost{background:#16241f;color:#dce8dc;border:1px solid #2b443a}
button:disabled{opacity:.4;cursor:not-allowed}
.preset{display:grid;grid-template-columns:1fr 1fr;gap:10px;margin-top:6px}
.preset button{margin:0;padding:11px 8px;font-size:13px}
#bar{height:14px;background:#12201b;border-radius:99px;overflow:hidden;margin-top:14px;display:none}
#fill{height:100%;width:0;background:linear-gradient(90deg,#3fae62,#7de08f);transition:width .25s}
#status{margin-top:10px;color:#9db4a6;min-height:44px;white-space:pre-line}
#stage{text-align:center}img,video{max-width:100%;max-height:78vh;border-radius:12px;
border:1px solid #1d2c27;background:#000}
.empty{color:#5f7367;padding:90px 20px}
a.dl{display:block;text-align:center;background:#7de08f;color:#06120a;font-weight:700;
padding:13px;border-radius:10px;text-decoration:none;margin-top:14px}
h3{margin:22px 0 0;font-size:13px;color:#7de08f;letter-spacing:1.5px}
</style></head><body>
<header><h1>Grid<span>Video</span></h1>
<div class="sub">any video → dot-matrix / LED grid video · runs fully on your PC</div></header>
<main>
<section class="card">
<div id="drop">📁 Drop a video here<br>or click to choose<br><small id="fname">mp4 · mov · mkv · webm</small></div>
<input type="file" id="file" accept="video/*" hidden>

<h3>STYLE</h3>
<div class="preset">
<button id="pReel">🎬 Reel mode<br><small>grid + code panel</small></button>
<button id="pFull" class="ghost">▦ Full grid<br><small>only the dots</small></button></div>
<label>Output</label><select id="output">
<option value="reel">Reel 9:16 — grid top 70% + code panel</option>
<option value="vertical">Vertical 1080×1920 full grid</option>
<option value="landscape">Landscape 1920×1080</option>
<option value="square">Square 1080×1080</option>
<option value="original">Original size</option></select>

<h3>GRID</h3>
<label>Dots across <b id="v_cols"></b></label><input type="range" id="cols" min="60" max="280" value="180">
<div class="row"><div><label>Dot shape</label><select id="shape">
<option value="square">Square</option><option value="circle">Circle</option>
<option value="rounded">Rounded</option></select></div>
<div><label>Background</label><input type="color" id="background" value="#050707" style="width:100%;height:40px;background:#08100e;border:1px solid #24362f;border-radius:8px"></div></div>
<label>Dot size <b id="v_dot_size"></b></label><input type="range" id="dot_size" min="40" max="100" value="72">
<label>Glow into gaps <b id="v_glow"></b></label><input type="range" id="glow" min="0" max="45" value="14">

<h3>COLOUR</h3>
<label>Palette</label><select id="palette"><option value="vivid">Vivid (reference look)</option>
<option value="original">Original colours</option><option value="retro">Retro</option>
<option value="mono">Mono LED</option><option value="gameboy">Game Boy</option></select>
<label>Saturation <b id="v_saturation"></b></label><input type="range" id="saturation" min="50" max="220" value="135">
<label>Brightness <b id="v_brightness"></b></label><input type="range" id="brightness" min="60" max="160" value="105">
<label>Contrast <b id="v_contrast"></b></label><input type="range" id="contrast" min="60" max="170" value="108">
<label class="check"><input type="checkbox" id="dithering"> Dithering (retro shading)</label>

<h3>REEL PANEL</h3>
<div class="row"><div><label>Your handle</label><input type="text" id="handle" value="@khelendra"></div>
<div><label>File name in panel</label><input type="text" id="filename" value="gridvideo.py"></div></div>
<label>Code scroll speed <b id="v_code_speed"></b></label><input type="range" id="code_speed" min="0" max="80" value="22">
<label class="check"><input type="checkbox" id="hud" checked> HUD — timer, handle, live stats</label>

<h3>EXPORT</h3>
<div class="row"><div><label>FPS (0 = source)</label><input type="number" id="fps" value="0" min="0" max="60"></div>
<div><label>Quality (CRF, lower=better)</label><input type="number" id="crf" value="18" min="12" max="32"></div></div>
<label class="check"><input type="checkbox" id="audio" checked> Keep original audio</label>

<button id="preview" class="ghost" disabled>👁 Preview one frame</button>
<button id="go" disabled>▶ Convert video</button>
<button id="cancel" class="ghost" style="display:none">✕ Cancel</button>
<div id="bar"><div id="fill"></div></div><div id="status"></div><div id="dl"></div>
</section>
<section class="card" id="stage"><div class="empty">Your preview will appear here.<br><br>
Tip: preview first — 180 dots looks like the reference reel,<br>120 is chunkier, 240 is finer.</div></section>
</main><script>
let job=null,timer=null;const $=id=>document.getElementById(id);
const pct={dot_size:100,glow:100,saturation:100,brightness:100,contrast:100,code_speed:10};
function labels(){for(const k of ['cols','dot_size','glow','saturation','brightness','contrast','code_speed']){
 const el=$(k),v=$('v_'+k); if(v)v.textContent=k==='cols'?el.value:(el.value/(pct[k]||1)).toFixed(k==='code_speed'?1:2);}}
document.querySelectorAll('input,select').forEach(e=>e.addEventListener('input',labels));labels();
function settings(){return{cols:+$('cols').value,shape:$('shape').value,dot_size:$('dot_size').value/100,
background:$('background').value,glow:$('glow').value/100,palette:$('palette').value,
saturation:$('saturation').value/100,brightness:$('brightness').value/100,contrast:$('contrast').value/100,
dithering:$('dithering').checked,output:$('output').value,fps:+$('fps').value,crf:+$('crf').value,
audio:$('audio').checked,hud:$('hud').checked,handle:$('handle').value,filename:$('filename').value,
code_speed:$('code_speed').value/10}}
function say(t){$('status').textContent=t}
$('pReel').onclick=()=>{$('output').value='reel';$('hud').checked=true;$('cols').value=180;labels()};
$('pFull').onclick=()=>{$('output').value='vertical';$('hud').checked=false;labels()};
const drop=$('drop');drop.onclick=()=>$('file').click();
['dragover','dragleave','drop'].forEach(e=>drop.addEventListener(e,ev=>{ev.preventDefault();
 drop.classList.toggle('over',e==='dragover');if(e==='drop')upload(ev.dataTransfer.files[0])}));
$('file').onchange=e=>upload(e.target.files[0]);
async function upload(f){if(!f)return;$('fname').textContent=f.name;say('Uploading '+(f.size/1e6).toFixed(1)+' MB …');
 const r=await fetch('/api/upload?name='+encodeURIComponent(f.name),{method:'POST',body:f});
 const j=await r.json();if(!r.ok)return say('❌ '+j.error);job=j.id;
 say(`✅ ${j.info.width}×${j.info.height} · ${j.info.duration.toFixed(1)}s · ${j.info.fps} fps`+(j.info.audio?' · audio':''));
 $('preview').disabled=$('go').disabled=false;preview();}
async function preview(){if(!job)return;say('Rendering preview frame …');
 const r=await fetch('/api/preview',{method:'POST',headers:{'Content-Type':'application/json'},
 body:JSON.stringify({id:job,settings:settings()})});
 if(!r.ok)return say('❌ '+(await r.json()).error);
 $('stage').innerHTML='<img src="'+URL.createObjectURL(await r.blob())+'">';say('Preview ready — tweak anything, preview again, then convert.');}
$('preview').onclick=preview;
$('go').onclick=async()=>{$('dl').innerHTML='';$('bar').style.display='block';$('fill').style.width='0%';
 $('go').disabled=true;$('cancel').style.display='block';
 const r=await fetch('/api/convert',{method:'POST',headers:{'Content-Type':'application/json'},
 body:JSON.stringify({id:job,settings:settings()})});
 if(!r.ok){say('❌ '+(await r.json()).error);$('go').disabled=false;return}
 timer=setInterval(poll,400);poll();};
$('cancel').onclick=()=>fetch('/api/cancel?id='+job,{method:'POST'});
async function poll(){const j=await(await fetch('/api/status?id='+job)).json();
 if(j.progress){const p=j.progress;$('fill').style.width=p.percent+'%';
  say(`Converting… ${p.percent.toFixed(1)}%\nframe ${p.frame}/${p.total} · ${p.elapsed.toFixed(0)}s elapsed · ~${p.eta.toFixed(0)}s left · ${p.speed.toFixed(1)} frames/s`);}
 if(j.state==='done'){clearInterval(timer);$('fill').style.width='100%';$('go').disabled=false;$('cancel').style.display='none';
  say(`✅ Done — ${j.result.width}×${j.result.height}, ${j.result.cols}×${j.result.rows} dots, ${j.result.size_mb} MB in ${j.result.seconds}s`);
  $('stage').innerHTML='<video controls autoplay loop src="/api/download?id='+job+'"></video>';
  $('dl').innerHTML='<a class="dl" href="/api/download?id='+job+'&dl=1">⬇ Download MP4</a>';}
 if(j.state==='error'){clearInterval(timer);$('go').disabled=false;$('cancel').style.display='none';say('❌ '+j.error);}}
</script></body></html>"""


def _settings(data: dict) -> Settings:
    allowed = Settings.__dataclass_fields__.keys()
    return Settings(**{k: v for k, v in (data or {}).items() if k in allowed}).clean()


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _send(self, code, body, ctype="application/json", extra=None):
        if isinstance(body, (dict, list)):
            body = json.dumps(body).encode()
        elif isinstance(body, str):
            body = body.encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def _job(self, jid):
        with LOCK:
            return JOBS.get(jid)

    def do_GET(self):
        u = urlparse(self.path)
        q = {k: v[0] for k, v in parse_qs(u.query).items()}
        if u.path == "/":
            return self._send(200, PAGE, "text/html; charset=utf-8")
        if u.path == "/api/status":
            job = self._job(q.get("id", ""))
            if not job:
                return self._send(404, {"error": "Unknown job"})
            return self._send(200, {k: job.get(k) for k in
                                    ("state", "progress", "result", "error")})
        if u.path == "/api/download":
            job = self._job(q.get("id", ""))
            if not job or not job.get("out") or not Path(job["out"]).exists():
                return self._send(404, {"error": "Nothing to download yet"})
            data = Path(job["out"]).read_bytes()
            extra = ({"Content-Disposition": 'attachment; filename="gridvideo.mp4"'}
                     if q.get("dl") else {})
            return self._send(200, data, "video/mp4", extra)
        self._send(404, {"error": "Not found"})

    def do_POST(self):
        u = urlparse(self.path)
        q = {k: v[0] for k, v in parse_qs(u.query).items()}
        length = int(self.headers.get("Content-Length") or 0)
        try:
            if u.path == "/api/upload":
                if length <= 0 or length > MAX_UPLOAD:
                    return self._send(400, {"error": "File empty or over 1 GB"})
                name = re.sub(r"[^\w.\- ]", "", q.get("name", "video.mp4")) or "video.mp4"
                jid = secrets.token_hex(8)
                folder = WORK / jid
                folder.mkdir(parents=True, exist_ok=True)
                src = folder / ("input" + (Path(name).suffix or ".mp4"))
                with open(src, "wb") as f:
                    left = length
                    while left:
                        chunk = self.rfile.read(min(1 << 20, left))
                        if not chunk:
                            break
                        f.write(chunk); left -= len(chunk)
                info = probe(src)
                with LOCK:
                    JOBS[jid] = {"src": str(src), "state": "ready", "info": info,
                                 "progress": None, "cancel": False}
                return self._send(200, {"id": jid, "info": info})

            body = json.loads(self.rfile.read(length) or b"{}") if length else {}
            if u.path == "/api/cancel":
                job = self._job(q.get("id", ""))
                if job:
                    job["cancel"] = True
                return self._send(200, {"ok": True})
            job = self._job(body.get("id", ""))
            if not job:
                return self._send(404, {"error": "Upload a video first"})
            settings = _settings(body.get("settings"))
            if u.path == "/api/preview":
                img = Converter(job["src"], settings).preview()
                buf = io.BytesIO()
                img.save(buf, "JPEG", quality=92)
                return self._send(200, buf.getvalue(), "image/jpeg")
            if u.path == "/api/convert":
                if job["state"] == "running":
                    return self._send(409, {"error": "Already converting"})
                job.update(state="running", progress=None, error=None,
                           result=None, cancel=False)

                def run():
                    try:
                        out = Path(job["src"]).parent / "gridvideo.mp4"
                        job["result"] = Converter(job["src"], settings).convert(
                            out, progress=lambda p: job.update(progress=p),
                            cancel=lambda: job["cancel"])
                        job["out"] = str(out)
                        job["state"] = "done"
                    except Exception as e:                     # shown in page
                        job["state"], job["error"] = "error", str(e)

                threading.Thread(target=run, daemon=True).start()
                return self._send(200, {"ok": True})
            self._send(404, {"error": "Not found"})
        except Exception as e:
            self._send(400, {"error": str(e)})


def serve(port: int = 8600, open_browser: bool = True) -> None:
    WORK.mkdir(parents=True, exist_ok=True)
    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    url = f"http://localhost:{port}"
    print(f"GridVideo running at {url}   (Ctrl+C to stop)")
    if open_browser:
        threading.Timer(0.6, webbrowser.open, [url]).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nbye")
