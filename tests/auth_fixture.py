"""Test-only OAuth fixture, no real GitHub calls or credentials."""
from urllib.parse import parse_qs, urlsplit
from stemlab.auth import OWNER_GITHUB_ID

LOCAL_ORIGIN = "http://127.0.0.1:8765"
MOCK_CLIENT = {"github_client_id": "test-client", "github_client_secret": "test-secret"}
def owner_lookup(code, verifier, config):
    if code != "test-code":
        raise RuntimeError("Unexpected test authorization")
    assert len(verifier) >= 43
    return OWNER_GITHUB_ID

def sign_in(client, headers=None, code="test-code"):
    begin = client.get("/auth/github", headers=headers or {}, follow_redirects=False)
    assert begin.status_code == 303, begin.text
    params = parse_qs(urlsplit(begin.headers["location"]).query)
    callback = client.get("/auth/callback", params={"state":params["state"][0],"code":code},
                          headers=headers or {}, follow_redirects=False)
    return begin, callback, params
