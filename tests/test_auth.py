import base64
import hashlib
import io
import os
from unittest.mock import patch, MagicMock
from pathlib import Path
import tempfile
import unittest
from urllib.parse import parse_qs, urlsplit

from fastapi.testclient import TestClient
from stemlab.auth import OWNER_GITHUB_ID, SESSION_SECONDS, FLOW_SECONDS, github_identity, OAuthConfig
from stemlab.server import create_app
from stemlab.engine import audio_environment
from auth_fixture import LOCAL_ORIGIN, MOCK_CLIENT, owner_lookup, sign_in

REMOTE = "https://example-pc.example-tailnet.ts.net:8443"
TAIL_OWNER = "owner@example.test"

class AuthTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.now = 1234.
        self.lookups = []
        self.app = create_app(Path(self.temp.name), github_lookup=self.lookup, auth_clock=lambda:self.now, **MOCK_CLIENT)
        self.client = TestClient(self.app, base_url=LOCAL_ORIGIN)
        self.client.__enter__()
    def tearDown(self):
        self.client.__exit__(None,None,None)
        self.temp.cleanup()
    def lookup(self, code, verifier, config):
        self.lookups.append((code,verifier,config.callback))
        if code == "provider-error": raise RuntimeError("sensitive provider message")
        if code=="other-account":return 987654321
        if code=="malformed-id":return str(OWNER_GITHUB_ID)
        return OWNER_GITHUB_ID
    def begin(self,client=None,headers=None):
        client=client or self.client
        response=client.get("/auth/github",headers=headers or {},follow_redirects=False)
        self.assertEqual(response.status_code,303)
        return response,parse_qs(urlsplit(response.headers["location"]).query)
    def callback(self,state,code="test-code",client=None):
        return (client or self.client).get("/auth/callback",params={"state":state,"code":code},follow_redirects=False)
    def test_anonymous_direct_paths_and_spoofed_identity_denied(self):
        for path in ("/api/projects","/api/projects/"+"0"*32,"/api/projects/"+"0"*32+"/stems/vocals","/static/app.js","/static/index.html","/docs","/openapi.json"):
            self.assertEqual(self.client.get(path,headers={"X-GitHub-User-ID":str(OWNER_GITHUB_ID),"Tailscale-User-Login":TAIL_OWNER}).status_code,401,path)
        self.assertEqual(self.client.get("/?demo=1",follow_redirects=False).headers["location"],"/auth/login")
        self.assertEqual(self.client.post("/api/projects",headers={"Origin":LOCAL_ORIGIN}).status_code,401)
        self.assertEqual(self.client.delete("/api/projects/"+"0"*32,headers={"Origin":LOCAL_ORIGIN}).status_code,401)
        self.assertEqual(self.client.get("/",headers={"Host":"localhost:8765"}).status_code,400)
    def test_auth_pkce_cookie_identity_and_logout(self):
        begin,cb,params=sign_in(self.client)
        self.assertEqual(params["redirect_uri"],[LOCAL_ORIGIN+"/auth/callback"])
        self.assertEqual(params["code_challenge_method"],["S256"])
        self.assertNotIn("client_secret",begin.headers["location"])
        code,verifier,callback=self.lookups[0]
        self.assertEqual(code,"test-code")
        self.assertEqual(callback,LOCAL_ORIGIN+"/auth/callback")
        challenge=base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
        self.assertEqual(params["code_challenge"],[challenge])
        self.assertEqual(cb.status_code,303)
        self.assertIn("HttpOnly",cb.headers.get("set-cookie"))
        self.assertIn("SameSite=lax",cb.headers.get("set-cookie"))
        token=self.client.cookies.get("fripon_session")
        self.assertTrue(token)
        self.assertEqual(self.client.get("/api/projects").json(),[])
        self.assertEqual(self.client.get("/static/app.js").status_code,200)
        self.assertEqual(self.client.get("/").headers["cache-control"],"no-store")
        self.assertEqual(self.client.post("/auth/logout").status_code,403)
        self.assertEqual(self.client.post("/auth/logout",headers={"Origin":"https://evil.test"}).status_code,403)
        self.assertEqual(self.client.post("/auth/logout",headers={"Origin":LOCAL_ORIGIN},follow_redirects=False).status_code,303)
        self.assertEqual(self.client.get("/api/projects").status_code,401)
        self.client.cookies.set("fripon_session",token)
        self.assertEqual(self.client.get("/api/projects").status_code,401)
    def test_other_account_denied_even_with_matching_login_state(self):
        for code in ("other-account","malformed-id"):
            _,cb,_=sign_in(self.client, code=code)
            self.assertEqual(cb.status_code,403)
            self.assertEqual(self.client.get("/api/projects").status_code,401)
        _,cb,_=sign_in(self.client,code="provider-error")
        self.assertEqual(cb.status_code,502)
        self.assertNotIn("sensitive provider message",cb.text)
    def test_state_cookie_required_wrong_and_replayed_state_denied(self):
        _,p=self.begin()
        state=p["state"][0]
        second=TestClient(self.app,base_url=LOCAL_ORIGIN)
        self.assertEqual(self.callback(state,client=second).status_code,400)
        self.assertFalse(self.lookups)
        # Attacker can't forge a matching state and cookie.
        fake="a"*43
        second.cookies.set("fripon_oauth_state",fake)
        self.assertEqual(self.callback(fake,client=second).status_code,400)
        self.assertFalse(self.lookups)
        self.assertEqual(self.callback(state).status_code,303)
        self.client.cookies.set("fripon_oauth_state",state)
        self.assertEqual(self.callback(state).status_code,400)
        self.assertEqual(len(self.lookups),1)
    def test_expired_state_and_session_denied(self):
        _,p=self.begin()
        self.now+=FLOW_SECONDS+1
        self.assertEqual(self.callback(p["state"][0]).status_code,400)
        self.assertEqual(self.lookups,[])
        self.assertEqual(sign_in(self.client)[1].status_code,303)
        self.now+=SESSION_SECONDS+1
        self.assertEqual(self.client.get("/api/projects").status_code,401)
    def test_real_provider_exchange_uses_fixed_endpoints_and_pkce(self):
        token_reply=MagicMock()
        token_reply.__enter__.return_value=io.BytesIO(b'{"access_token":"synthetic-token","token_type":"bearer"}')
        profile_reply=MagicMock()
        profile_reply.__enter__.return_value=io.BytesIO(b'{"id":26353209,"login":"Fantemis"}')
        config=OAuthConfig(LOCAL_ORIGIN,"test-client","test-secret")
        with patch("stemlab.auth.build_opener") as factory:
            opener=factory.return_value
            opener.open.side_effect=[token_reply,profile_reply]
            self.assertEqual(github_identity("synthetic-code","synthetic-verifier",config),OWNER_GITHUB_ID)
            exchange,user=[call.args[0] for call in opener.open.call_args_list]
            self.assertEqual(exchange.full_url,"https://github.com/login/oauth/access_token")
            self.assertEqual(parse_qs(exchange.data.decode())["code_verifier"],["synthetic-verifier"])
            self.assertEqual(parse_qs(exchange.data.decode())["redirect_uri"],[config.callback])
            self.assertEqual(user.full_url,"https://api.github.com/user")
            self.assertEqual(user.get_header("Authorization"),"Bearer synthetic-token")

    def test_oauth_credentials_not_passed_to_audio_subprocesses(self):
        with patch.dict(os.environ, {"STEMLAB_GITHUB_CLIENT_ID":"test-client",
                                     "STEMLAB_GITHUB_CLIENT_SECRET":"test-secret",
                                     "STEMLAB_DEVICE":"cuda"}):
            env=audio_environment()
            self.assertNotIn("STEMLAB_GITHUB_CLIENT_ID",env)
            self.assertNotIn("STEMLAB_GITHUB_CLIENT_SECRET",env)
            self.assertEqual(env["STEMLAB_DEVICE"],"cuda")
        self.assertNotIn("test-secret",repr(OAuthConfig(LOCAL_ORIGIN,"test-client","test-secret")))

    def test_unconfigured_fails_closed(self):
        app=create_app(Path(self.temp.name),github_client_id="",github_client_secret="",github_lookup=self.lookup)
        c=TestClient(app,base_url=LOCAL_ORIGIN)
        self.assertEqual(c.get("/auth/login").status_code,503)
        self.assertEqual(c.get("/auth/github").status_code,503)
        self.assertEqual(c.get("/auth/callback?state=x&code=x").status_code,503)
        self.assertEqual(c.get("/api/projects").status_code,401)
        self.assertEqual(c.get("/static/index.html").status_code,401)
    def test_remote_requires_both_tailscale_identity_and_oauth_secure_cookies(self):
        app=create_app(Path(self.temp.name),tailscale_origin=REMOTE,tailscale_login=TAIL_OWNER,github_lookup=owner_lookup,**MOCK_CLIENT)
        c=TestClient(app,base_url=REMOTE)
        h={"Tailscale-User-Login":TAIL_OWNER}
        self.assertEqual(c.get("/api/projects",headers=h).status_code,401)
        self.assertEqual(c.get("/auth/github").status_code,403)
        begin,callback,params=sign_in(c,h)
        self.assertEqual(params["redirect_uri"],[REMOTE+"/auth/callback"])
        self.assertIn("__Host-fripon_oauth_state=",begin.headers["set-cookie"])
        self.assertIn("Secure",begin.headers["set-cookie"])
        self.assertIn("__Host-fripon_session=",callback.headers["set-cookie"])
        self.assertIn("Secure",callback.headers["set-cookie"])
        self.assertEqual(c.get("/api/projects",headers=h).status_code,200)
        self.assertEqual(c.get("/api/projects").status_code,403)
        self.assertEqual(c.get("/api/projects",headers={**h,"Host":"127.0.0.1:8765"}).status_code,400)
        self.assertEqual(c.post("/auth/logout",headers={**h,"Origin":LOCAL_ORIGIN}).status_code,403)

if __name__=="__main__":unittest.main()
