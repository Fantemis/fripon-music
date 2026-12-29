"""Responsive mixer regression. Synthetic fixtures only, no account or external audio."""
import os
import threading
from pathlib import Path
from http.server import ThreadingHTTPServer
from playwright.sync_api import sync_playwright, expect
from e2e_orbital import Handler, calls

def in_view(page, locator):
    assert locator.evaluate("(e)=>{const r=e.getBoundingClientRect();return r.top>=0&&r.bottom<=innerHeight&&r.left>=0&&r.right<=innerWidth}")
def set_range(page, selector, value):
    page.locator(selector).evaluate("(e,v)=>{e.value=v;e.dispatchEvent(new Event('input',{bubbles:true}))}",str(value))

def check_track_controls(page, tracks):
    for track in tracks.all():
        for button in track.locator("button").all():
            b=button.bounding_box()
            assert b["width"]>=44 and b["height"]>=44,b
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth+1")

def check_demo(browser, site, width, reduced=False):
    context=browser.new_context(viewport={"width":width,"height":844},has_touch=width<=760,reduced_motion="reduce" if reduced else "no-preference")
    page=context.new_page();errors=[];external=[];page.on("pageerror",lambda e: errors.append(str(e)))
    page.route("**/*",lambda r:r.continue_() if r.request.url.startswith((site+"/","blob:","data:")) else (external.append(r.request.url),r.abort())[1])
    before=len(calls)
    page.goto(site+"/?demo=1")
    tracks=page.locator(".track")
    expect(tracks).to_have_count(4)
    check_track_controls(page,tracks)
    expect(page.locator(".track-state").first).to_have_text("Audible")
    expect(page.get_by_role("button",name="Solo Voix")).to_have_text("Solo")
    expect(page.get_by_role("button",name="Mute Voix")).to_have_text("Mute")
    expect(page.get_by_role("button",name="Télécharger Voix")).to_have_text("WAV ↓")
    page.get_by_role("button",name="Solo Voix").click()
    expect(tracks.nth(1).locator(".track-state")).to_have_text("Hors solo")
    expect(page.locator("#audibleCount")).to_have_text("1 / 4 audibles")
    page.get_by_role("button",name="Mute Voix").click()
    expect(tracks.first.locator(".track-state")).to_have_text("Coupée")
    expect(page.locator("#audibleCount")).to_have_text("0 / 4 audibles")
    page.locator("#resetMix").click()
    set_range(page,".track:first-child input",0)
    expect(tracks.first.locator(".track-state")).to_have_text("Volume nul")
    expect(page.locator("#audibleCount")).to_have_text("3 / 4 audibles")
    set_range(page,"#masterGain",0)
    expect(tracks.nth(1).locator(".track-state")).to_have_text("Gain principal nul")
    expect(page.locator("#audibleCount")).to_have_text("0 / 4 audibles")
    page.locator("#resetMix").click()
    expect(page.locator("#audibleCount")).to_have_text("4 / 4 audibles")
    expect(page.locator("#masterPct")).to_have_text("80%")
    expect(page.locator("#masterGain")).to_have_attribute("aria-valuetext","80%")
    transport=page.get_by_role("group",name="Transport audio")
    if width<=760:
        page.evaluate("window.scrollTo(0,document.querySelector('.track').getBoundingClientRect().top+scrollY-180)")
        in_view(page,transport)
        expect(transport).to_have_css("position","sticky")
        assert transport.bounding_box()["y"]<=12,transport.bounding_box()
    else:
        expect(transport).not_to_have_css("position","sticky")
    page.get_by_role("button",name="Avancer de 5 secondes").click()
    expect(page.locator("#current")).to_have_text("0:05")
    expect(page.locator("#seek")).to_have_attribute("aria-valuetext","0:05 sur 0:08")
    page.get_by_role("button",name="Avancer de 5 secondes").click()
    expect(page.locator("#current")).to_have_text("0:08")
    page.get_by_role("button",name="Reculer de 5 secondes").click()
    expect(page.locator("#current")).to_have_text("0:03")
    page.get_by_role("button",name="Revenir au début").click()
    expect(page.locator("#current")).to_have_text("0:00")
    if width<=760:
        seek=page.locator("#seek");r=seek.bounding_box()
        page.touchscreen.tap(r["x"]+r["width"]*.5,r["y"]+r["height"]/2)
        assert 350<int(seek.input_value())<650
        page.get_by_role("button",name="Revenir au début").click()
    page.get_by_role("button",name="Lire",exact=True).click()
    expect(page.get_by_role("button",name="Pause",exact=True)).to_be_visible()
    # Actual pointer drag: pause during drag, resume once at the final position.
    seek=page.locator("#seek")
    r=seek.bounding_box();x=r["x"]+r["width"]*.35;y=r["y"]+r["height"]/2
    page.mouse.move(x,y);page.mouse.down()
    expect(page.get_by_role("button",name="Lire",exact=True)).to_be_visible()
    page.mouse.move(r["x"]+r["width"]*.60,y,steps=6)
    page.mouse.up()
    expect(page.get_by_role("button",name="Pause",exact=True)).to_be_visible()
    pos=int(seek.input_value());assert 450<pos<800,pos
    page.get_by_role("button",name="Pause",exact=True).click()
    page.locator("#stop").click()
    # Keyboard accessibility remains native.
    seek.focus();page.keyboard.press("ArrowRight")
    assert int(seek.input_value())>0
    page.get_by_role("button",name="Revenir au début").click()
    # Capture normal and sticky scrolling states for UI review.
    if os.environ.get("MIXER_SCREENSHOT"):
        page.evaluate("window.scrollTo(0,0)")
        page.screenshot(path=str(Path(os.environ["MIXER_SCREENSHOT"])/f"mixer-{width}-{reduced}.png"),full_page=True)
        if width<=760:
            page.evaluate("window.scrollTo(0,document.querySelector('.track').getBoundingClientRect().top+scrollY-180)")
            page.screenshot(path=str(Path(os.environ["MIXER_SCREENSHOT"])/f"sticky-{width}-{reduced}.png"))
    page.get_by_role("button",name="Progression",exact=True).click()
    expect(transport).not_to_be_visible()
    page.get_by_role("button",name="Console",exact=True).click()
    expect(transport).to_be_visible()
    assert len(calls)==before and not errors and not external,(calls[before:],errors,external)
    context.close()

def check_owner(browser,site,width):
    context=browser.new_context(viewport={"width":width,"height":844},reduced_motion="reduce",has_touch=width<=760)
    page=context.new_page();errors=[];page.on("pageerror",lambda e:errors.append(str(e)))
    page.goto(site+"/")
    page.locator(".openProject").first.click()
    tracks=page.locator(".track")
    expect(tracks).to_have_count(2)
    check_track_controls(page,tracks)
    expect(page.get_by_role("button",name="Solo Piano")).to_be_visible()
    page.get_by_role("button",name="Solo Piano").click()
    expect(tracks.nth(1).locator(".track-state")).to_have_text("Hors solo")
    expect(page.locator("#audibleCount")).to_have_text("1 / 2 audibles")
    page.get_by_role("button",name="Avancer de 5 secondes").click()
    expect(page.locator("#current")).to_have_text("0:01")
    page.get_by_role("button",name="Revenir au début").click()
    expect(page.locator("#current")).to_have_text("0:00")
    assert not errors,errors
    context.close()

if __name__=="__main__":
    server=ThreadingHTTPServer(("127.0.0.1",0),Handler)
    threading.Thread(target=server.serve_forever,daemon=True).start()
    site=f"http://127.0.0.1:{server.server_port}"
    try:
        with sync_playwright() as pw:
            browser=pw.chromium.launch(headless=True,executable_path=os.environ.get("CHROMIUM_PATH") or None)
            for w in [320,390,820,1440]:
                check_demo(browser,site,w,reduced=w==320);print("PASS mixer demo",w,flush=True)
            for w in [390,1440]:
                check_owner(browser,site,w);print("PASS mixer owner",w,flush=True)
            browser.close()
    finally:server.shutdown();server.server_close()
