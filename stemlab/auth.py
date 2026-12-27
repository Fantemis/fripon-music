"""Owner-only GitHub OAuth for the loopback/Tailscale server.

Opaque sessions and PKCE transactions live exclusively in memory. No GitHub
access token, OAuth secret, or user profile is retained in project data.
"""
from __future__ import annotations

import base64
from dataclasses import dataclass, field
import hashlib
import hmac
import json
import re
import secrets
import threading
import time
from urllib.parse import urlencode, urlsplit
from urllib.request import HTTPRedirectHandler, Request as URLRequest, build_opener

from fastapi import Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response

OWNER_GITHUB_ID = 26353209  # Fantemis, immutable GitHub numeric account ID
SESSION_SECONDS = 8 * 60 * 60
FLOW_SECONDS = 5 * 60
TOKEN_PATTERN = re.compile(r"[A-Za-z0-9_-]{43,128}")
AUTH_HOST = "https://github.com"
USER_URL = "https://api.github.com/user"
PUBLIC_AUTH = {"/auth/login", "/auth/github", "/auth/callback"}

class OAuthError(Exception):
    """Unusable OAuth response; never include provider secrets in messages."""

class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None

@dataclass(frozen=True)
class OAuthConfig:
    origin: str
    client_id: str
    client_secret: str = field(repr=False)

    @property
    def configured(self) -> bool:
        return bool(self.client_id and self.client_secret)

    @property
    def callback(self) -> str:
        return self.origin + "/auth/callback"

    @property
    def secure(self) -> bool:
        return self.origin.startswith("https://")

    @property
    def host(self) -> str:
        return urlsplit(self.origin).netloc

    @property
    def cookie(self) -> str:
        return "__Host-fripon_session" if self.secure else "fripon_session"

    @property
    def flow_cookie(self) -> str:
        return "__Host-fripon_oauth_state" if self.secure else "fripon_oauth_state"


def digest(value: str) -> str:
    return hashlib.sha256(value.encode("ascii")).hexdigest()


def valid_token(value: str) -> bool:
    return bool(TOKEN_PATTERN.fullmatch(value))


def github_identity(code: str, verifier: str, config: OAuthConfig) -> int:
    """Exchange the one-use code and verify identity at GitHub's fixed API."""
    opener = build_opener(NoRedirect())
    parameters = urlencode({
        "client_id": config.client_id,
        "client_secret": config.client_secret,
        "code": code,
        "redirect_uri": config.callback,
        "code_verifier": verifier,
    }).encode("ascii")
    headers = {"Accept": "application/json", "User-Agent": "Fripon-Music"}
    try:
        req = URLRequest(AUTH_HOST + "/login/oauth/access_token", data=parameters,
                         headers={**headers, "Content-Type": "application/x-www-form-urlencoded"}, method="POST")
        with opener.open(req, timeout=12) as res:
            payload = json.loads(res.read(1024 * 1024))
        token = payload.get("access_token")
        if payload.get("error") or not isinstance(token, str) or not token or len(token) > 1024:
            raise OAuthError("GitHub token unavailable")
        req = URLRequest(USER_URL, headers={**headers, "Authorization": "Bearer " + token,
                                            "X-GitHub-Api-Version": "2022-11-28"}, method="GET")
        with opener.open(req, timeout=12) as res:
            profile = json.loads(res.read(1024 * 1024))
        user_id = profile.get("id")
        if type(user_id) is not int:
            raise OAuthError("Invalid GitHub identity")
        return user_id
    except Exception:
        # Never pass the provider's raw error/HTTP body/token to the browser or logs.
        raise OAuthError("GitHub identity verification failed") from None


def login_page(message: str = "", *, status: int = 200, can_login: bool = True) -> HTMLResponse:
    # Messages are application-owned constants, never interpolated user input.
    action = '<a class="button" href="/auth/github">Se connecter avec GitHub →</a>' if can_login else ""
    return HTMLResponse(f"""<!doctype html><html lang="fr"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>Accès privé · Fripon Music</title>
<style>body{{margin:0;background:#101416;color:#f1f3eb;font:16px/1.6 system-ui,sans-serif;min-height:100vh;display:grid;place-items:center;padding:20px;box-sizing:border-box}}main{{max-width:440px;background:#1a2225;border:1px solid #303d40;border-radius:20px;padding:clamp(20px,5vw,36px)}}p{{color:#a7b5b2}}strong,em{{color:#c0f66c;font-style:normal}}h1{{line-height:1.04;font-size:clamp(32px,8vw,48px);letter-spacing:-.05em}}.button{{display:block;background:#c0f66c;color:#182516;padding:13px;border-radius:10px;font-weight:800;text-decoration:none;text-align:center;margin:20px 0}}a:focus-visible{{outline:3px solid #5cddd0;outline-offset:3px}}a{{color:#5cddd0}}small{{color:#a7b5b2}}.note{{padding:10px 12px;border:1px solid #50715e;border-radius:8px}}</style></head>
<body><main><strong>FRIPON MUSIC · STUDIO PRIVÉ</strong><h1>Ton espace<em> sonore.</em></h1>
<p>La version complète est réservée au propriétaire. Seul le compte GitHub Fantemis (super administrateur) est autorisé.</p>
{f'<p class="note" role="status">{message}</p>' if message else ''}{action}
<p><a href="https://fantemis.github.io/fripon-music/">Explorer la démo publique →</a></p>
<small>La démo contient des signaux synthétiques. Aucun fichier privé n’est partagé.</small></main></body></html>""", status_code=status)


class OwnerAuth:
    def __init__(self, config: OAuthConfig, identity=github_identity, clock=time.monotonic):
        self.config = config
        self.identity = identity
        self.clock = clock
        self.lock = threading.RLock()
        self.pending: dict[str, tuple[str, float]] = {}
        self.sessions: dict[str, float] = {}

    def _prune(self):
        now = self.clock()
        self.pending = {key: value for key, value in self.pending.items() if value[1] > now}
        self.sessions = {key: expiry for key, expiry in self.sessions.items() if expiry > now}

    def signed_in(self, request: Request) -> bool:
        value = request.cookies.get(self.config.cookie, "")
        if not self.config.configured or not valid_token(value):
            return False
        with self.lock:
            self._prune()
            return digest(value) in self.sessions

    def _cookie(self, response: Response, key: str, value: str, max_age: int):
        response.set_cookie(key, value=value, max_age=max_age, path="/", httponly=True,
                            secure=self.config.secure, samesite="lax")

    def _clear(self, response: Response, key: str):
        response.delete_cookie(key, path="/", httponly=True, secure=self.config.secure, samesite="lax")

    def login(self, request: Request) -> Response:
        if not self.config.configured:
            return login_page("Le serveur privé n’est pas encore configuré. L'accès aux fichiers reste verrouillé.",
                              status=503, can_login=False)
        if self.signed_in(request):
            return RedirectResponse("/", status_code=303)
        return login_page()

    def begin(self, request: Request) -> Response:
        if not self.config.configured:
            return self.login(request)
        if self.signed_in(request):
            return RedirectResponse("/", status_code=303)
        state, verifier = secrets.token_urlsafe(32), secrets.token_urlsafe(64)
        challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode("ascii")).digest()).rstrip(b"=").decode("ascii")
        with self.lock:
            self._prune()
            if len(self.pending) >= 32:
                self.pending.pop(next(iter(self.pending)))
            self.pending[digest(state)] = (verifier, self.clock() + FLOW_SECONDS)
        params = urlencode({"client_id": self.config.client_id, "redirect_uri": self.config.callback,
                            "scope": "", "state": state, "code_challenge": challenge,
                            "code_challenge_method": "S256", "login": "Fantemis"})
        response = RedirectResponse(AUTH_HOST + "/login/oauth/authorize?" + params, status_code=303)
        self._cookie(response, self.config.flow_cookie, state, FLOW_SECONDS)
        return response

    def callback(self, request: Request) -> Response:
        if not self.config.configured:
            return self.login(request)
        states = request.query_params.getlist("state")
        codes = request.query_params.getlist("code")
        state = states[0] if len(states) == 1 else ""
        cookie = request.cookies.get(self.config.flow_cookie, "")
        pending = None
        if valid_token(state) and valid_token(cookie) and hmac.compare_digest(state, cookie):
            with self.lock:
                self._prune()
                pending = self.pending.pop(digest(state), None)
        if not pending or len(codes) != 1 or not codes[0] or len(codes[0]) > 2048 or request.query_params.get("error"):
            response = login_page("Connexion expirée ou demande invalide. Relance la connexion.", status=400)
        else:
            try:
                owner_id = self.identity(codes[0], pending[0], self.config)
            except Exception:
                response = login_page("GitHub n’a pas pu vérifier l’identité. Réessaie.", status=502)
            else:
                if type(owner_id) is not int or owner_id != OWNER_GITHUB_ID:
                    response = login_page("Ce compte GitHub n’est pas autorisé.", status=403)
                else:
                    session = secrets.token_urlsafe(48)
                    with self.lock:
                        self._prune()
                        old = request.cookies.get(self.config.cookie, "")
                        if valid_token(old):
                            self.sessions.pop(digest(old), None)
                        if len(self.sessions) >= 8:
                            self.sessions.pop(next(iter(self.sessions)))
                        self.sessions[digest(session)] = self.clock() + SESSION_SECONDS
                    response = RedirectResponse("/", status_code=303)
                    self._cookie(response, self.config.cookie, session, SESSION_SECONDS)
        self._clear(response, self.config.flow_cookie)
        return response

    def logout(self, request: Request) -> Response:
        session = request.cookies.get(self.config.cookie, "")
        with self.lock:
            if valid_token(session):
                self.sessions.pop(digest(session), None)
        response = RedirectResponse("/auth/login", status_code=303)
        self._clear(response, self.config.cookie)
        self._clear(response, self.config.flow_cookie)
        return response

    def unauthorized(self, request: Request) -> Response:
        if request.method == "GET" and request.url.path == "/":
            return RedirectResponse("/auth/login", status_code=303)
        return JSONResponse({"detail": "Connexion GitHub propriétaire requise."}, status_code=401)
