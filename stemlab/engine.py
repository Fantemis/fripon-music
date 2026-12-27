"""Separation and audio validation. Never downloads audio from a URL."""
from __future__ import annotations

import json
import logging
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Callable

LOG = logging.getLogger(__name__)
MODELS = {
    "htdemucs": ("vocals", "drums", "bass", "other"),
    "htdemucs_6s": ("vocals", "drums", "bass", "piano", "guitar", "other"),
}
FORMATS = {
    ".wav": "wav", ".mp3": "mp3", ".flac": "flac", ".m4a": "mov",
    ".aac": "aac", ".ogg": "ogg", ".opus": "ogg", ".aiff": "aiff",
    ".aif": "aiff",
}
MAX_SECONDS = 600
MAX_UPLOAD = 100 * 1024 * 1024

class ProcessingError(Exception):
    """An error safe to display in the local UI."""

def audio_environment() -> dict[str, str]:
    """The codec and ML subprocesses never need the OAuth app credentials."""
    env = dict(os.environ)
    env.pop("STEMLAB_GITHUB_CLIENT_ID", None)
    env.pop("STEMLAB_GITHUB_CLIENT_SECRET", None)
    return env

def normalize(source: Path, target: Path) -> float:
    fmt = FORMATS.get(source.suffix.lower())
    if not fmt:
        raise ProcessingError("Format non pris en charge.")
    if not shutil.which("ffmpeg") or not shutil.which("ffprobe"):
        raise ProcessingError("FFmpeg est requis. Consulte le README.")
    # Force the expected file container. Do not follow network/playlist URLs.
    try:
        info = subprocess.run(
            ["ffprobe", "-v", "error", "-protocol_whitelist", "file,pipe",
             "-f", fmt, "-show_entries", "format=duration:stream=codec_type,duration",
             "-of", "json", str(source)], capture_output=True, timeout=30, check=True, env=audio_environment(),
        )
        meta = json.loads(info.stdout)
        if not any(s.get("codec_type") == "audio" for s in meta.get("streams", [])):
            raise ValueError("no audio")
        durations = [meta.get("format", {}).get("duration")] + [
            s.get("duration") for s in meta.get("streams", []) if s.get("codec_type") == "audio"]
        seconds = next(float(d) for d in durations if d not in (None, "N/A"))
        if not 0 < seconds <= MAX_SECONDS:
            raise ProcessingError("Le fichier doit durer entre 0 et 10 minutes.")
        subprocess.run(
            ["ffmpeg", "-nostdin", "-v", "error", "-y", "-protocol_whitelist", "file,pipe",
             "-f", fmt, "-i", str(source), "-map", "0:a:0", "-vn",
             "-t", str(MAX_SECONDS), "-ac", "2", "-ar", "44100", "-c:a", "pcm_s16le", str(target)],
            capture_output=True, timeout=120, check=True, env=audio_environment(),
        )
        return seconds
    except ProcessingError:
        raise
    except (subprocess.SubprocessError, ValueError, StopIteration, KeyError) as exc:
        raise ProcessingError("Fichier audio invalide ou non décodable.") from exc

def separate(source: Path, output: Path, model: str, progress: Callable[[int, str], None]) -> None:
    if model not in MODELS:
        raise ProcessingError("Modèle inconnu.")
    device = os.environ.get("STEMLAB_DEVICE", "cpu")
    if device not in {"cpu", "cuda"}:
        raise ProcessingError("STEMLAB_DEVICE doit être cpu ou cuda.")
    target_dir = output / "inference"
    target_dir.mkdir()
    args = [sys.executable, "-m", "demucs", "-n", model, "-d", device,
            "--segment", "7", "--shifts", "1", "--clip-mode", "clamp",
            "--float32", "-o", str(target_dir), str(source)]
    env = dict(audio_environment(), PYTHONUNBUFFERED="1", OMP_NUM_THREADS="4", MKL_NUM_THREADS="4")
    # Demucs 4.0.1 serializes its official model classes. Only the built-in,
    # pinned model names above are used; files supplied by users are decoded as audio.
    env["TORCH_FORCE_NO_WEIGHTS_ONLY_LOAD"] = "1"
    progress(15, "Chargement du modèle IA (le premier démarrage peut être long)…")
    log_path = output / "engine.log"
    # Poll instead of reading a pipe: a slow model download cannot block timeout.
    with log_path.open("wb") as stream:
        process = subprocess.Popen(args, stdout=stream, stderr=subprocess.STDOUT, env=env)
        started = time.monotonic()
        try:
            while process.poll() is None:
                if time.monotonic() - started > 3600:
                    raise ProcessingError("Le calcul a dépassé la limite d'une heure.")
                with log_path.open("rb") as reader:
                    reader.seek(max(0, log_path.stat().st_size - 32768))
                    tail = reader.read().decode("utf-8", errors="replace")
                matches = re.findall(r"(\d{1,3})%\|", tail.split("Separating track", 1)[1]) if "Separating track" in tail else []
                if matches:
                    progress(20 + min(100, int(matches[-1])) * 75 // 100, "Séparation instrumentale…")
                time.sleep(0.7)
            if process.returncode:
                raise ProcessingError("La séparation a échoué. Vérifie l'installation Demucs, le modèle et la mémoire disponible (engine.log).")
        finally:
            if process.poll() is None:
                process.kill()
                process.wait()
    tracks = target_dir / model / source.stem
    for name in MODELS[model]:
        file = tracks / (name + ".wav")
        if not file.is_file() or file.stat().st_size < 44:
            raise ProcessingError("Le modèle n'a pas retourné toutes les pistes.")
        shutil.move(file, output / (name + ".wav"))
    shutil.rmtree(target_dir)
