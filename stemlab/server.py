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

from .engine import FORMATS, MAX_UPLOAD, MODELS, ProcessingError, normalize, separate

LOG = logging.getLogger(__name__)
STATIC = Path(__file__).parent / "static"
ID_PATTERN = re.compile(r"[0-9a-f]{32}")
LINK_HOSTS = {"www.youtube.com", "youtube.com", "youtu.be", "m.youtube.com",
              "music.youtube.com", "open.spotify.com"}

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

def create_app(root: Path | None = None, separator=separate) -> FastAPI:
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

    def projects() -> list[dict]:
        return sorted([get(p.name) for p in root.iterdir()
                       if p.is_dir() and ID_PATTERN.fullmatch(p.name) and (p / "job.json").is_file()],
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
                job = get(job_id)
                for name in ("input" + job["suffix"], "source.wav"):
                    (folder / name).unlink(missing_ok=True)
                shutil.rmtree(folder / "inference", ignore_errors=True)
                update(job_id, **terminal)

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        for job in projects():
            if job["status"] in {"queued", "processing"}:
                update(job["id"], status="error", message="Calcul interrompu par le redémarrage. Réimporte le fichier.")
        yield
        pool.shutdown(wait=False, cancel_futures=True)

    app = FastAPI(title="StemLab", lifespan=lifespan)
    app.add_middleware(TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1", "[::1]", "testserver"])

    @app.middleware("http")
    async def local_only(request: Request, call_next):
        if request.method not in {"GET", "HEAD", "OPTIONS"}:
            origin = request.headers.get("origin")
            if origin and origin != str(request.base_url).rstrip("/"):
                return JSONResponse({"detail": "Origine non autorisée."}, status_code=403)
        result = await call_next(request)
        result.headers["X-Content-Type-Options"] = "nosniff"
        result.headers["Referrer-Policy"] = "no-referrer"
        result.headers["Content-Security-Policy"] = ("default-src 'self'; script-src 'self'; "
            "style-src 'self' 'unsafe-inline'; connect-src 'self'; img-src 'self' data:; "
            "media-src 'self' blob:; object-src 'none'; frame-ancestors 'none'")
        if request.url.path.startswith("/api"):
            result.headers["Cache-Control"] = "no-store"
        return result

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
            if sum(p["status"] in {"queued", "processing"} for p in projects()) >= 2:
                raise HTTPException(429, "Deux projets sont déjà en cours. Attends leur résultat.")
            if len(projects()) >= 20:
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
