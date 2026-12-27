"""E2E: browser integration, requires server on port 8765 and Playwright installed.
Use a disposable STEMLAB_DATA directory when running this test.
"""
import io
import os
import math
import struct
import wave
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
        page.get_by_role("button",name="Lire",exact=True).click()
        expect(page.get_by_role("button",name="Pause",exact=True)).to_be_visible()
        page.get_by_role("button",name="Pause",exact=True).click()
        with page.expect_download() as downloading:
            page.get_by_role("button",name="Exporter le mix WAV").click()
        assert downloading.value.suggested_filename=="fripon-music-mix.wav"
        with wave.open(str(downloading.value.path()),"rb") as wav:
            assert wav.getnchannels()==2 and wav.getnframes()>0
        if os.environ.get("SCREENSHOT"):
            page.screenshot(path=os.environ["SCREENSHOT"],full_page=True)
        page.set_viewport_size({"width":390,"height":844})
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        expect(page.get_by_role("button",name="Lire",exact=True)).to_be_visible()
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
        assert not errors,errors
        browser.close()
        print("E2E PASS: mixer, solo, mute, lecture, export WAV, responsive, import/separation/export/suppression (si actif)")
if __name__=="__main__":run()
