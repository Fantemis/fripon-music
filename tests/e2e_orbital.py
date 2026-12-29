"""Orbital activity integration tests. No uploaded songs, model, account or remote request required."""
import contextlib
import io
import json
import os
import threading
import time
import wave
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright, expect

ROOT = Path(os.environ.get("FRIPON_STATIC") or Path(__file__).resolve().parents[1] / "stemlab/static")
JOB = dict(id="fixture", name="Silence test", reference="", stems=["piano","guitar"], status="ready")
catalog = [JOB]
stream_error = False
learning_error = False
separating = False
calls = []
allowlist = {"app.js", "index.html", "style.css", "journey.js"}
buf = io.BytesIO()
with wave.open(buf, "wb") as w:
    w.setparams((1, 2, 8000, 0, "NONE", "not compressed"))
    w.writeframes(bytes(16000))
SILENCE = buf.getvalue()

class Handler(BaseHTTPRequestHandler):
    def send(self, code, typ, data):
        data = data if isinstance(data, bytes) else json.dumps(data).encode()
        self.send_response(code)
        self.send_header("Content-Type", typ)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        with contextlib.suppress(BrokenPipeError, ConnectionResetError): self.wfile.write(data)
    def do_GET(self):
        path = urlsplit(self.path).path
        if path.startswith("/api/"):
            calls.append(("GET",path))
            if path == "/api/projects":
                time.sleep(.45); return self.send(200, "application/json", catalog)
            if path == "/api/projects/fixture":
                return self.send(200,"application/json", dict(JOB,status="processing",progress=19,message="Analyse 19 %") if separating else JOB)
            if "/stems/" in path:
                time.sleep(.55)
                if stream_error:return self.send(404,"application/json",{"detail":"fixture"})
                return self.send(200,"audio/wav",SILENCE)
            if "/learning/" in path:
                return self.send(422,"application/json",{"detail":"Calcul interrompu pour le test."}) if learning_error else self.send(200,"application/json",{"status":"ready","kind":"rhythm","duration":1,"note_count":0,"artifact":"/fixture-tab"})
        if path == "/fixture-tab": return self.send(200,"text/plain",b"fixture")
        f = "index.html" if path == "/" else path.removeprefix("/static/")
        if f not in allowlist: return self.send_error(404)
        return self.send(200, {"html":"text/html","css":"text/css","js":"text/javascript"}[f.split(".")[-1]], (ROOT/f).read_bytes())
    def do_POST(self):
        self.rfile.read(int(self.headers.get("Content-Length","0")))
        path = urlsplit(self.path).path; calls.append(("POST",path)); time.sleep(.5)
        if path == "/api/projects": return self.send(200,"application/json",dict(JOB,status="queued",progress=0,message="En attente de calcul."))
        if "/learning/" in path:return self.send(200,"application/json",{"status":"processing","phase":"Détection des notes","progress":0})
        return self.send_error(404)
    def log_message(self, *_): pass

def check_layout(page):
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth+1")
    for box in page.locator(".fm-orbit:visible").all():
        bounds=box.bounding_box(); assert bounds["x"]>=-1 and bounds["x"]+bounds["width"]<=page.viewport_size["width"]+1,bounds

def check_demo(browser, site, width, reduced):
    ctx=browser.new_context(viewport={"width":width,"height":844}, reduced_motion="reduce" if reduced else "no-preference",has_touch=width<600)
    page=ctx.new_page(); errors=[];external=[];page.on("pageerror",lambda e: errors.append(str(e)))
    page.route("**/*",lambda r:r.continue_() if r.request.url.startswith((site+"/","blob:","data:")) else (external.append(r.request.url),r.abort())[1])
    before=len(calls);page.goto(site+"/?demo=1")
    expect(page.locator(".track")).to_have_count(4)
    page.locator(".fm-orbit-preview summary").click()
    preview=page.locator('[data-orbit="preview"]')
    expect(preview).to_be_visible();expect(preview).to_contain_text("aucun traitement en cours")
    check_layout(page)
    rotor=preview.locator(".fm-orbit-rotor")
    if reduced:
        assert rotor.evaluate("e=>getComputedStyle(e).animationName")=="none"
    else:
        assert rotor.evaluate("e=>getComputedStyle(e).animationName")=="fm-orbit-turn"
        preview.get_by_role("button",name="Mettre en pause l’animation").click()
        assert rotor.evaluate("e=>getComputedStyle(e).animationPlayState")=="paused"
    if os.environ.get("ORBIT_SCREENSHOT"):
        preview.screenshot(path=str(Path(os.environ["ORBIT_SCREENSHOT"])/f"orbit-{width}-{reduced}.png"))
    page.locator(".fm-orbit-preview summary").click()
    expect(preview).to_have_count(0)
    # Force the fixture export to stay pending long enough to inspect its UI, without changing production.
    page.evaluate("""() => {let f=OfflineAudioContext.prototype.startRendering; OfflineAudioContext.prototype.startRendering=async function(){await new Promise(r=>setTimeout(r,600));return f.call(this)}}""")
    page.locator("#export").click();expect(page.locator('[data-orbit="export"]')).to_be_visible();check_layout(page)
    expect(page.locator('[data-orbit="export"]')).to_have_count(0)
    assert len(calls)==before and not errors and not external,(calls[before:],errors,external)
    ctx.close()

def check_owner(browser,site,width):
    global separating,stream_error,learning_error
    ctx=browser.new_context(viewport={"width":width,"height":844},reduced_motion="reduce")
    page=ctx.new_page();errors=[];page.on("pageerror",lambda e:errors.append(str(e)))
    page.goto(site+"/");expect(page.locator('[data-orbit="library"]')).to_be_visible()
    expect(page.locator(".openProject")).to_have_count(1)
    page.locator("#file").set_input_files({"name":"silence.wav","mimeType":"audio/wav","buffer":SILENCE})
    page.locator("#uploadForm input[type=checkbox]").check()
    separating=True;page.locator("#submit").click();expect(page.locator('[data-orbit="upload"]')).to_be_visible()
    phase=page.locator('[data-orbit="session"]');expect(phase).to_contain_text("file d’attente")
    expect(phase).to_contain_text("Analyse 19 %");check_layout(page)
    assert page.locator("#progress").evaluate("e=>e.value")==19
    separating=False;expect(phase).to_contain_text("Décodage");expect(page.locator(".track")).to_have_count(2)
    expect(phase).to_have_count(0)
    if page.locator("#learningGenerate").count():
        learning_error=True;page.locator("#learningGenerate").click()
        expect(page.locator('[data-orbit="learn"]')).to_contain_text("Détection des notes")
        expect(page.locator("#learningStatus")).to_contain_text("0 %")
        expect(page.locator("#learningStatus")).to_contain_text("interrompu", timeout=6000)
        expect(page.locator('[data-orbit="learn"]')).to_have_count(0)
        learning_error=False;page.locator("#learningGenerate").click()
        expect(page.locator("#learningTab")).to_contain_text("fixture",timeout=6000)
        expect(page.locator('[data-orbit="learn"]')).to_have_count(0)
    stream_error=True;page.locator(".openProject").first.click()
    expect(phase).to_be_visible();expect(page.locator("#progressMessage")).to_contain_text("indisponible")
    expect(phase).to_have_count(0);stream_error=False
    assert not errors,errors;ctx.close()

if __name__=="__main__":
    server=ThreadingHTTPServer(("127.0.0.1",0),Handler)
    threading.Thread(target=server.serve_forever,daemon=True).start();site=f"http://127.0.0.1:{server.server_port}"
    try:
        with sync_playwright() as pw:
            browser=pw.chromium.launch(headless=True,executable_path=os.environ.get("CHROMIUM_PATH") or None)
            for w in [320,390,1440]:
                for reduced in [False,True]:check_demo(browser,site,w,reduced);print("PASS demo",w,"reduce" if reduced else "motion",flush=True)
            for w in [390,1440]:check_owner(browser,site,w);print("PASS owner",w,flush=True)
            browser.close()
    finally:server.shutdown();server.server_close()
