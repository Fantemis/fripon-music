import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient
from stemlab.server import create_app, remote_settings
from auth_fixture import MOCK_CLIENT, owner_lookup, sign_in

ORIGIN = "https://example-pc.example-tailnet.ts.net:8443"
OWNER = "owner@example.test"

class RemoteTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.client = TestClient(create_app(Path(self.temp.name), tailscale_origin=ORIGIN, tailscale_login=OWNER, github_lookup=owner_lookup, **MOCK_CLIENT), base_url=ORIGIN)
        self.client.__enter__()
        self.assertEqual(sign_in(self.client, {"Tailscale-User-Login":OWNER})[1].status_code,303)
    def tearDown(self):
        self.client.__exit__(None, None, None)
        self.temp.cleanup()
    def test_owner_can_open_ui_and_api(self):
        headers = {"Tailscale-User-Login": OWNER}
        self.assertEqual(self.client.get("/", headers=headers).status_code, 200)
        self.assertEqual(self.client.get("/api/projects", headers=headers).json(), [])
    def test_anonymous_and_other_tailnet_user_blocked(self):
        for path in ("/", "/static/app.js", "/api/projects", "/docs"):
            self.assertEqual(self.client.get(path).status_code, 403)
            self.assertEqual(self.client.get(path, headers={"Tailscale-User-Login":"other@example.test"}).status_code, 403)
    def test_blocks_cross_origin_and_missing_origin(self):
        for origin in (None, "https://evil.test"):
            h={"Tailscale-User-Login":OWNER}
            if origin:h["Origin"]=origin
            self.assertEqual(self.client.delete("/api/projects/"+"0"*32, headers=h).status_code,403)
        self.assertEqual(self.client.delete("/api/projects/"+"0"*32,headers={"Tailscale-User-Login":OWNER,"Origin":ORIGIN}).status_code,404)
    def test_wrong_host_blocked(self):
        response=self.client.get("/",headers={"Tailscale-User-Login":OWNER,"Host":"evil.test"})
        self.assertEqual(response.status_code,400)
    def test_invalid_configuration_fails_closed(self):
        for origin,login in [(ORIGIN,""),("",OWNER),("http://example-pc.example-tailnet.ts.net:8443",OWNER),("https://evil.test",OWNER),(ORIGIN+"/path",OWNER)]:
            with self.assertRaises(ValueError):remote_settings(origin,login)
        self.assertIsNone(remote_settings("",""))
        self.assertEqual(remote_settings(ORIGIN,OWNER)[0],ORIGIN)
if __name__=="__main__":unittest.main()
