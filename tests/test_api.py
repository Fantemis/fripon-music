import io
import math
from pathlib import Path
import shutil
import struct
import tempfile
import time
import unittest
import wave

from fastapi.testclient import TestClient
from stemlab.engine import MODELS
from stemlab.server import create_app
from auth_fixture import LOCAL_ORIGIN, MOCK_CLIENT, owner_lookup, sign_in

def fixture():
    bio=io.BytesIO()
    with wave.open(bio,"wb") as w:
        w.setparams((1,2,8000,8000,"NONE","not compressed"))
        w.writeframes(b"".join(struct.pack("<h",int(3000*math.sin(2*math.pi*220*i/8000))) for i in range(8000)))
    return bio.getvalue()

def fake_engine(source, output, model, progress):
    progress(80,"Test")
    for name in MODELS[model]:
        shutil.copyfile(source,output/(name+".wav"))

class ApiTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.client=TestClient(create_app(Path(self.temp.name),fake_engine, github_lookup=owner_lookup, **MOCK_CLIENT), base_url=LOCAL_ORIGIN, headers={"Origin":LOCAL_ORIGIN})
        self.client.__enter__()
        self.assertEqual(sign_in(self.client)[1].status_code,303)
    def tearDown(self):
        self.client.__exit__(None,None,None)
        self.temp.cleanup()
    def upload(self, **kw):
        data={"authorized":"true","model":"htdemucs"}
        data.update(kw)
        return self.client.post("/api/projects",data=data,files={"file":("test.wav",fixture(),"audio/wav")})
    def wait(self, job):
        for _ in range(100):
            res=self.client.get("/api/projects/"+job).json()
            if res["status"] in {"ready","error"}:return res
            time.sleep(.05)
        self.fail("job timeout")
    def test_four_stem_lifecycle(self):
        resp=self.upload(reference="https://youtu.be/example")
        self.assertEqual(resp.status_code,202)
        jid=resp.json()["id"]
        result=self.wait(jid)
        self.assertEqual(result["status"],"ready",result)
        self.assertEqual(result["stems"],list(MODELS["htdemucs"]))
        track=self.client.get(f"/api/projects/{jid}/stems/drums?download=true")
        self.assertEqual(track.status_code,200)
        self.assertEqual(track.content[:4],b"RIFF")
        self.assertEqual(self.client.get(f"/api/projects/{jid}/stems/piano").status_code,404)
        self.assertEqual(len(self.client.get("/api/projects").json()),1)
        self.assertEqual(self.client.post("/auth/logout", follow_redirects=False).status_code,303)
        self.assertEqual(self.client.get(f"/api/projects/{jid}/stems/drums?download=true").status_code,401)
        self.assertEqual(self.client.get(f"/api/projects/{jid}").status_code,401)
        self.assertEqual(sign_in(self.client)[1].status_code,303)
        self.assertEqual(self.client.delete(f"/api/projects/{jid}").status_code,204)
        self.assertEqual(self.client.get(f"/api/projects/{jid}").status_code,404)
    def test_six_stem(self):
        res=self.wait(self.upload(model="htdemucs_6s").json()["id"])
        self.assertEqual(res["status"],"ready",res)
        self.assertEqual(len(res["stems"]),6)
        self.assertIn("piano",res["stems"])
    def test_confirmation_required(self):
        self.assertEqual(self.upload(authorized="false").status_code,400)
    def test_source_reference_not_fetched(self):
        for url in ["https://example.com/song","https://youtube.com.evil.test/x","file:///etc/passwd","https://open.spotify.com@evil.test/x"]:
            self.assertEqual(self.upload(reference=url).status_code,400)
    def test_invalid_audio(self):
        res=self.client.post("/api/projects",data={"authorized":"true"},files={"file":("bad.wav",b"not audio","audio/wav")})
        self.assertEqual(self.wait(res.json()["id"])["status"],"error")
    def test_unrecognized_container_and_model(self):
        self.assertEqual(self.upload(model="anything").status_code,400)
        r=self.client.post("/api/projects",data={"authorized":"true"},files={"file":("x.m3u",b"x","text/plain")})
        self.assertEqual(r.status_code,415)
    def test_cross_origin_denied(self):
        response=self.client.post("/api/projects",headers={"Origin":"https://evil.test"})
        self.assertEqual(response.status_code,403)
    def test_page(self):
        self.assertIn("Fripon Music",self.client.get("/").text)
        self.assertEqual(self.client.get("/static/app.js").status_code,200)

if __name__=="__main__":unittest.main()
