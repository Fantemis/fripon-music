from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from contextlib import asynccontextmanager
import json
import logging
import os
from pathlib import Path
import re
import shutil
import threading
from urllib.parse import urlsplit
from uuid import uuid4

from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.middleware.trustedhost import TrustedHostMiddleware

from .auth import OAuthConfig, OwnerAuth, PUBLIC_AUTH, github_identity
from .engine import FORMATS, MAX_UPLOAD, MODELS, ProcessingError, normalize, separate

LOG = logging.getLogger(__name__)
STATIC = Path(__file__).parent / "static"
ID_PATTERN = re.compile(r"[0-9a-f]{32}")
LINK_HOSTS = {"www.youtube.com", "youtube.com", "youtu.be", "m.youtube.com",
              "music.youtube.com", "open.spotify.com"}

def cleanup_audio(folder: Path, *, discard_stems: bool) -> None:
    """Only remove known working files; keep metadata and the diagnostic log."""
    names = {"source.wav", *("input" + suffix for suffix in FORMATS)}
    if discard_stems:
        names.update(name + ".wav" for stems in MODELS.values() for name in stems)
    for name in sorted(names):
        (folder / name).unlink(missing_ok=True)
    inference = folder / "inference"
    if inference.is_dir():
        shutil.rmtree(inference)


def reference_link(value: str) -> str:
    value = value.strip()
    if not value:
        return ""
    if len(value) > 2048:
        raise ValueError("Lien trop long.")
    url = urlsplit(value)
    if (url.scheme != "https" or url.hostname not in LINK_HOSTS or url.username
            or url.password or url.port not in (None, 443)):
        raise ValueError("Utilise un lien HTTPS YouTube ou Spotify valide.")
    return value

def remote_settings(origin: str, login: str) -> tuple[str, str, str] | None:
    """Enable an explicit, owner-only Tailscale Serve route, or fail closed."""
    origin, login = origin.strip(), login.strip()
    if not origin and not login:
        return None
    if not origin or not login or any(c.isspace() for c in login):
        raise ValueError("STEMLAB_TAILSCALE_ORIGIN et STEMLAB_TAILSCALE_LOGIN sont requis ensemble.")
    u = urlsplit(origin)
    host = u.hostname or ""
    if (u.scheme != "https" or not re.fullmatch(r"[a-z0-9-]+[.][a-z0-9-]+[.]ts[.]net", host)
            or u.port not in (None, 8443, 443) or u.username or u.password
            or u.path or u.query or u.fragment):
        raise ValueError("Utilisez l’URL HTTPS exacte de Tailscale Serve, sans chemin.")
    canonical = f"https://{host}" + (f":{u.port}" if u.port not in (None, 443) else "")
    return canonical, host, login

def create_app(root: Path | None = None, separator=separate, *,
               tailscale_origin: str | None = None, tailscale_login: str | None = None,
               github_client_id: str | None = None, github_client_secret: str | None = None,
               github_lookup=github_identity, auth_clock=None) -> FastAPI:
    remote = remote_settings(
        tailscale_origin if tailscale_origin is not None else os.environ.get("STEMLAB_TAILSCALE_ORIGIN", ""),
        tailscale_login if tailscale_login is not None else os.environ.get("STEMLAB_TAILSCALE_LOGIN", ""),
    )
    port = int(os.environ.get("STEMLAB_PORT", "8765"))
    if not 1024 <= port <= 65535:
        raise ValueError("Port local invalide.")
    origin = remote[0] if remote else f"http://127.0.0.1:{port}"
    auth = OwnerAuth(OAuthConfig(
        origin,
        github_client_id if github_client_id is not None else os.environ.get("STEMLAB_GITHUB_CLIENT_ID", ""),
        github_client_secret if github_client_secret is not None else os.environ.get("STEMLAB_GITHUB_CLIENT_SECRET", ""),
    ), identity=github_lookup, **({"clock": auth_clock} if auth_clock is not None else {}))
    root = Path(root or os.environ.get("STEMLAB_DATA", Path.cwd() / "data")).resolve()
    root.mkdir(parents=True, exist_ok=True)
    guard = threading.RLock()
    pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="demucs")

    def get(job_id: str) -> dict:
        if not ID_PATTERN.fullmatch(job_id):
            raise HTTPException(404, "Projet introuvable.")
        try:
            return json.loads((root / job_id / "job.json").read_text(encoding="utf-8"))
        except FileNotFoundError:
            raise HTTPException(404, "Projet introuvable.") from None

    def save(job: dict):
        folder = root / job["id"]
        temp = folder / "job.tmp"
        temp.write_text(json.dumps(job, ensure_ascii=False), encoding="utf-8")
        temp.replace(folder / "job.json")

    def update(job_id: str, **fields):
        with guard:
            job = get(job_id)
            job.update(fields)
            save(job)

    def project_folders():
        return (p for p in root.iterdir() if ID_PATTERN.fullmatch(p.name)
                and p.is_dir() and not p.is_symlink() and (p / "job.json").is_file())

    def projects() -> list[dict]:
        return sorted((get(p.name) for p in project_folders()),
                      key=lambda x: x["created_at"], reverse=True)

    def worker(job_id: str):
        folder = root / job_id
        try:
            job = get(job_id)
            update(job_id, status="processing", progress=5, message="Vérification du fichier…")
            seconds = normalize(folder / ("input" + job["suffix"]), folder / "source.wav")
            update(job_id, duration=seconds)
            separator(folder / "source.wav", folder, job["model"],
                      lambda percent, msg: update(job_id, progress=percent, message=msg))
            terminal = dict(status="ready", progress=100, message="Pistes prêtes.", stems=list(MODELS[job["model"]]))
        except ProcessingError as exc:
            terminal = dict(status="error", message=str(exc))
        except Exception:
            LOG.exception("Separation failed")
            terminal = dict(status="error", message="Erreur inattendue. Consulte le terminal.")
        finally:
            # Keep only useful output and diagnostics, not duplicate original upload.
            with guard:
                try:
                    cleanup_audio(folder, discard_stems=terminal["status"] != "ready")
                except OSError:
                    LOG.exception("Cannot clean working files for project %s", job_id)
                update(job_id, **terminal)

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        for folder in project_folders():
            job = get(folder.name)
            if job.get("id") != folder.name:
                LOG.warning("Skipping inconsistent project metadata in %s", folder.name)
                continue
            interrupted = job["status"] in {"queued", "processing"}
            if interrupted:
                update(job["id"], status="error", message="Calcul interrompu par le redémarrage. Réimporte le fichier.")
            # A stopped worker may not have reached its finally block. Also
            # recover failed projects from versions that kept partial stems.
            if interrupted or job["status"] == "error":
                try:
                    cleanup_audio(folder, discard_stems=True)
                except OSError:
                    LOG.exception("Cannot clean interrupted project %s", job["id"])
        yield
        pool.shutdown(wait=False, cancel_futures=True)

    app = FastAPI(title="Fripon Music", lifespan=lifespan, docs_url=None,
                  redoc_url=None, openapi_url=None)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=[urlsplit(origin).hostname])

    @app.middleware("http")
    async def owner_only(request: Request, call_next):
        # No client-controlled forwarded host/origin. The remote URL is fixed by
        # Tailscale Serve config; raw local access cannot satisfy remote mode.
        if remote and request.headers.getlist("tailscale-user-login") != [remote[2]]:
            result = JSONResponse({"detail": "Accès réservé au compte Tailscale autorisé."}, status_code=403)
        elif request.headers.getlist("host") != [auth.config.host]:
            result = JSONResponse({"detail": "Hôte non autorisé."}, status_code=400)
        elif request.method not in {"GET", "HEAD", "OPTIONS"} and request.headers.getlist("origin") != [origin]:
            result = JSONResponse({"detail": "Origine non autorisée."}, status_code=403)
        elif request.method == "GET" and request.url.path in PUBLIC_AUTH:
            result = await call_next(request)
        elif not auth.signed_in(request):
            result = auth.unauthorized(request)
        else:
            result = await call_next(request)
        result.headers["X-Content-Type-Options"] = "nosniff"
        result.headers["Referrer-Policy"] = "no-referrer"
        result.headers["Content-Security-Policy"] = ("default-src 'self'; script-src 'self'; "
            "style-src 'self' 'unsafe-inline'; connect-src 'self'; img-src 'self' data:; "
            "media-src 'self' blob:; object-src 'none'; frame-ancestors 'none'; "
            "base-uri 'none'; form-action 'self'")
        result.headers["Cache-Control"] = "no-store"
        if auth.config.secure:
            result.headers["Strict-Transport-Security"] = "max-age=31536000"
        return result

    @app.get("/auth/login", include_in_schema=False)
    def login(request: Request):
        return auth.login(request)

    @app.get("/auth/github", include_in_schema=False)
    def start_oauth(request: Request):
        return auth.begin(request)

    @app.get("/auth/callback", include_in_schema=False)
    def finish_oauth(request: Request):
        return auth.callback(request)

    @app.post("/auth/logout", include_in_schema=False)
    def logout(request: Request):
        return auth.logout(request)

    @app.get("/")
    def index():
        return FileResponse(STATIC / "index.html")

    @app.get("/api/projects")
    def list_projects():
        with guard:
            return projects()

    @app.post("/api/projects", status_code=202)
    def create_project(file: UploadFile = File(...), model: str = Form("htdemucs"),
                       reference: str = Form(""), authorized: bool = Form(False)):
        if not authorized:
            raise HTTPException(400, "Confirme que tu peux traiter ce fichier audio.")
        if model not in MODELS:
            raise HTTPException(400, "Modèle inconnu.")
        filename = Path((file.filename or "audio").replace("\\", "/")).name
        suffix = Path(filename).suffix.lower()
        if suffix not in FORMATS:
            raise HTTPException(415, "Format non pris en charge.")
        try:
            reference = reference_link(reference)
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc
        with guard:
            existing = projects()
            if sum(p["status"] in {"queued", "processing"} for p in existing) >= 2:
                raise HTTPException(429, "Deux projets sont déjà en cours. Attends leur résultat.")
            if len(existing) >= 20:
                raise HTTPException(409, "Supprime un projet avant de dépasser 20 projets locaux.")
            job_id = uuid4().hex
            folder = root / job_id
            folder.mkdir()
            try:
                size = 0
                with (folder / ("input" + suffix)).open("wb") as target:
                    while chunk := file.file.read(1024 * 1024):
                        size += len(chunk)
                        if size > MAX_UPLOAD:
                            raise HTTPException(413, "Fichier limité à 100 Mio.")
                        target.write(chunk)
                if not size:
                    raise HTTPException(400, "Fichier vide.")
                from datetime import datetime, timezone
                job = {"id": job_id, "name": Path(filename).stem[:160], "suffix": suffix,
                       "model": model, "reference": reference, "status": "queued", "progress": 0,
                       "message": "En attente.", "duration": None, "stems": [],
                       "created_at": datetime.now(timezone.utc).isoformat()}
                save(job)
                pool.submit(worker, job_id)
            except Exception:
                shutil.rmtree(folder, ignore_errors=True)
                raise
            finally:
                file.file.close()
        return job

    @app.get("/api/projects/{job_id}")
    def detail(job_id: str):
        return get(job_id)

    @app.get("/api/projects/{job_id}/stems/{name}")
    def stem(job_id: str, name: str, download: bool = False):
        job = get(job_id)
        if job["status"] != "ready" or name not in job["stems"]:
            raise HTTPException(404, "Piste introuvable.")
        path = root / job_id / (name + ".wav")
        if not path.is_file():
            raise HTTPException(404, "Fichier de piste introuvable.")
        return FileResponse(path, media_type="audio/wav",
                            filename=(name + ".wav") if download else None)

    @app.delete("/api/projects/{job_id}", status_code=204)
    def delete_project(job_id: str):
        with guard:
            job = get(job_id)
            if job["status"] in {"queued", "processing"}:
                raise HTTPException(409, "Attends la fin du calcul.")
            shutil.rmtree(root / job_id)
        return None

    app.mount("/static", StaticFiles(directory=STATIC), name="static")
    return app

app = create_app()
