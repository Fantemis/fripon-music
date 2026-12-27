"""E2E: browser integration, requires tests/e2e_server.py on port 8765 and Playwright installed. Do not run against production.
Use a disposable STEMLAB_DATA directory when running this test.
"""
import io
import os
import math
import struct
import wave
from urllib.parse import parse_qs, urlencode, urlsplit
from playwright.sync_api import sync_playwright, expect

def fixture():
    bio=io.BytesIO()
    with wave.open(bio,"wb") as w:
        w.setparams((1,2,44100,88200,"NONE","not compressed"))
        w.writeframes(b"".join(struct.pack("<h",int(3000*math.sin(2*math.pi*220*i/44100))) for i in range(88200)))
    return bio.getvalue()

def run():
    base=os.environ.get("TEST_URL","http://127.0.0.1:8765")
    with sync_playwright() as pw:
        browser=pw.chromium.launch(headless=True,executable_path=os.environ.get("CHROMIUM_PATH") or None,args=['--no-sandbox'])
        page=browser.new_page(viewport={"width":1280,"height":900},accept_downloads=True)
        errors=[]
        page.on("pageerror",lambda e: errors.append(str(e)))
        # Test fixture serves the exact real middleware with fake GitHub identity.
        page.goto(base+"/")
        expect(page.get_by_role("link",name="Se connecter avec GitHub")).to_be_visible()
        assert page.request.get(base+"/api/projects").status == 401
        auth=page.request.get(base+"/auth/github",max_redirects=0)
        assert auth.status == 303
        params=parse_qs(urlsplit(auth.headers["location"]).query)
        page.goto(base+"/auth/callback?"+urlencode({"state":params["state"][0],"code":"test-code"}))
        expect(page.get_by_role("button",name="Déconnexion",exact=True)).to_be_visible()
        # The test-only server has a synthetic engine; verify same-origin upload
        # and deletion through the authenticated UI without a real model.
        page.locator("#file").set_input_files({"name":"auth-tone.wav","mimeType":"audio/wav","buffer":fixture()})
        page.get_by_label("Je possède le fichier").check()
        page.get_by_role("button",name="Séparer les pistes").click()
        expect(page.locator(".track")).to_have_count(4,timeout=20000)
        page.once("dialog",lambda dialog:dialog.accept())
        page.get_by_role("button",name="Supprimer auth-tone").click()
        expect(page.get_by_text("Aucun projet pour l’instant.")).to_be_visible()
        page.goto(base+"/?demo=1")
        expect(page.get_by_text("Signaux de test · console",exact=True)).to_be_visible()
        expect(page.locator(".track")).to_have_count(4)
        page.get_by_role("button",name="Solo Voix").click()
        expect(page.get_by_role("button",name="Solo Voix")).to_have_attribute("aria-pressed","true")
        expect(page.locator(".track.dim")).to_have_count(3)
        page.get_by_role("button",name="Mute Voix").click()
        expect(page.locator(".track.dim")).to_have_count(4)
        page.get_by_role("button",name="Réinitialiser").click()
        expect(page.locator(".track.dim")).to_have_count(0)
        # Presets keep per-track volume but set explicit mute/solo routing.
        page.get_by_role("button",name="Instrumental",exact=True).click()
        expect(page.get_by_role("button",name="Mute Voix")).to_have_attribute("aria-pressed","true")
        expect(page.locator(".track.dim")).to_have_count(1)
        page.get_by_role("button",name="Voix seule",exact=True).click()
        expect(page.locator(".track.dim")).to_have_count(3)
        expect(page.locator("#audibleCount")).to_have_text("1 / 4 audibles")
        page.get_by_role("button",name="Complet",exact=True).click()
        expect(page.locator(".track.dim")).to_have_count(0)
        # Native A-B loop: set markers at 2s and 4s in the 8s test session.
        def seek_to(value):
            page.locator("#seek").evaluate("(e,v) => {e.value=v;e.dispatchEvent(new Event('input'))}",str(value))
        seek_to(250)
        page.locator("#markA").click()
        expect(page.locator("#timeA")).to_have_text("0:02,0")
        seek_to(500)
        page.locator("#markB").click()
        expect(page.locator("#timeB")).to_have_text("0:04,0")
        page.locator("#loopToggle").click()
        expect(page.locator("#loopToggle")).to_have_attribute("aria-pressed","true")
        page.get_by_label("Vitesse de lecture").select_option("1.25")
        seek_to(875)  # outside the active A-B range
        page.get_by_role("button",name="Lire",exact=True).click()
        expect(page.get_by_role("button",name="Pause",exact=True)).to_be_visible()
        page.wait_for_timeout(2100)
        pos=int(page.locator("#seek").input_value())
        assert 250 <= pos < 500, pos
        page.get_by_role("button",name="Pause",exact=True).click()
        page.locator("#loopToggle").click()
        page.get_by_label("Vitesse de lecture").select_option("1")
        page.get_by_role("button",name="Revenir au début").click()
        page.get_by_role("button",name="Lire",exact=True).click()
        expect(page.get_by_role("button",name="Pause",exact=True)).to_be_visible()
        page.get_by_role("button",name="Pause",exact=True).click()
        with page.expect_download() as downloading:
            page.get_by_role("button",name="Exporter le mix WAV").click()
        assert downloading.value.suggested_filename=="fripon-music-mix.wav"
        with wave.open(str(downloading.value.path()),"rb") as wav:
            assert wav.getnchannels()==2 and abs(wav.getnframes()/wav.getframerate()-8)<0.02
        if os.environ.get("SCREENSHOT"):
            page.screenshot(path=os.environ["SCREENSHOT"],full_page=True)
        page.set_viewport_size({"width":390,"height":844})
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        expect(page.get_by_role("button",name="Lire",exact=True)).to_be_visible()
        assert page.locator(".studio").bounding_box()["y"] < page.locator(".side>.panel").first.bounding_box()["y"]
        assert page.get_by_role("button",name="Solo Voix").bounding_box()["height"] >= 40
        page.get_by_role("button",name="Instrumental",exact=True).click()
        expect(page.locator(".track.dim")).to_have_count(1)
        # Journey: real Web Audio time, not UI toggles, unlocks missions.
        page.get_by_role("button",name="Progression",exact=True).click()
        expect(page.locator("#journeyProfile")).to_have_text("PARCOURS DÉMO")
        expect(page.locator(".quest-row")).to_have_count(6)
        expect(page.locator(".trophy")).to_have_count(9)
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        page.once("dialog",lambda dialog:dialog.accept())
        page.get_by_role("button",name="Réinitialiser le parcours").click()
        expect(page.locator("#journeyXp")).to_have_text("0 XP")
        page.get_by_role("button",name="Console",exact=True).click()
        page.get_by_role("button",name="Voix seule",exact=True).click()
        page.locator("#loopToggle").click()
        page.get_by_label("Vitesse de lecture").select_option(".75")
        page.wait_for_timeout(500)
        expect(page.locator("#navXp")).to_have_text("0 XP")
        page.get_by_role("button",name="Lire",exact=True).click()
        expect(page.get_by_role("button",name="Pause",exact=True)).to_be_visible()
        # The three quests can be achieved together; wait for actual audible playback.
        expect(page.locator("#navXp")).to_have_text("45 XP",timeout=35000)
        page.get_by_role("button",name="Pause",exact=True).click()
        page.get_by_role("button",name="Progression",exact=True).click()
        expect(page.locator(".quest-row.done")).to_have_count(3)
        expect(page.locator(".trophy.unlocked")).to_have_count(3)
        today=page.locator("#todayPractice").inner_text()
        page.wait_for_timeout(1200)
        expect(page.locator("#todayPractice")).to_have_text(today)
        # With all selected audio muted, playback does not increment the ledger.
        page.get_by_role("button",name="Console",exact=True).click()
        page.get_by_role("button",name="Mute Voix").click()
        page.get_by_role("button",name="Lire",exact=True).click()
        page.wait_for_timeout(1500)
        page.get_by_role("button",name="Pause",exact=True).click()
        page.get_by_role("button",name="Progression",exact=True).click()
        expect(page.locator("#todayPractice")).to_have_text(today)
        page.reload()
        page.get_by_role("button",name="Progression",exact=True).click()
        expect(page.locator("#journeyXp")).to_have_text("45 XP")
        if os.environ.get("JOURNEY_SCREENSHOT"):
            page.screenshot(path=os.environ["JOURNEY_SCREENSHOT"],full_page=True)

        # Real profile starts independently, even when the demo has XP.
        # This intercepted ready project is a synthetic audio fixture; the API
        # integration tests separately cover actual uploads and lifecycle.
        if os.environ.get("SKIP_UPLOAD")=="1":
            job={"id":"test-fixture","name":"Fixture autorisée","status":"ready","reference":"","stems":["vocals","drums","bass","other"]}
            page.route("**/api/projects",lambda route:route.fulfill(json=[job]))
            page.route("**/api/projects/test-fixture/stems/*",lambda route:route.fulfill(content_type="audio/wav",body=fixture()))
            page.goto(base+"/")
            page.get_by_role("button",name="Progression",exact=True).click()
            expect(page.locator("#journeyProfile")).to_have_text("PARCOURS LOCAL")
            expect(page.locator("#journeyXp")).to_have_text("0 XP")
            page.get_by_role("button",name="Console",exact=True).click()
            page.get_by_role("button",name="Fixture autorisée Prêt",exact=True).click()
            expect(page.locator(".track")).to_have_count(4)
            page.get_by_role("button",name="Lire",exact=True).click()
            page.wait_for_timeout(1300)
            page.get_by_role("button",name="Pause",exact=True).click()
            page.get_by_role("button",name="Progression",exact=True).click()
            assert page.evaluate("JSON.parse(localStorage.getItem('fripon-music:journey:v1:local')).totalMs > 500")
            page.get_by_role("button",name="Console",exact=True).click()
            page.get_by_role("button",name="Essayer le mixeur").click()
            page.get_by_role("button",name="Progression",exact=True).click()
            expect(page.locator("#journeyProfile")).to_have_text("PARCOURS DÉMO")
            expect(page.locator("#journeyXp")).to_have_text("45 XP")
        if os.environ.get("SKIP_UPLOAD")!="1":
            page.goto(base+"/")
            page.locator("#file").set_input_files({"name":"test-tone.wav","mimeType":"audio/wav","buffer":fixture()})
            page.get_by_label("Je possède le fichier").check()
            page.get_by_role("button",name="Séparer les pistes").click()
            expect(page.locator(".track")).to_have_count(4,timeout=120000)
            page.get_by_role("button",name="Solo Basse").click()
            expect(page.locator(".track.dim")).to_have_count(3)
            with page.expect_download() as dl:
                page.get_by_role("button",name="Télécharger Basse").click()
            assert dl.value.suggested_filename=="bass.wav"
            page.on("dialog",lambda dialog:dialog.accept())
            page.get_by_role("button",name="Supprimer test-tone").click()
            expect(page.get_by_text("Aucun projet pour l’instant.")).to_be_visible()
        # Sign-out is a real POST, and the session is revoked on the server.
        page.goto(base+"/")
        page.get_by_role("button",name="Déconnexion",exact=True).click()
        expect(page.get_by_role("link",name="Se connecter avec GitHub")).to_be_visible()
        assert page.request.get(base+"/api/projects").status==401
        demo_url=os.environ.get("TEST_DEMO_URL")
        if demo_url:
            # The packaged public demo has no Python server, no authorized session,
            # no uploads, no logout form and no request to a real data API.
            calls=[]
            page.on("request",lambda req:calls.append(req.url) if "/api/" in req.url else None)
            page.goto(demo_url+"/?demo=1")
            expect(page.locator(".track")).to_have_count(4)
            expect(page.locator("#uploadForm")).not_to_be_visible()
            expect(page.locator("#logoutForm")).not_to_be_visible()
            page.get_by_role("button",name="Voix seule",exact=True).click()
            expect(page.locator(".track.dim")).to_have_count(3)
            assert not calls,calls
        assert not errors,errors
        browser.close()
        print("E2E PASS: mixer, solo, mute, lecture, export WAV, responsive, import/separation/export/suppression (si actif)")
if __name__=="__main__":run()
