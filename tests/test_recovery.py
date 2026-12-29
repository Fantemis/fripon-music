"""Public API regressions around missing or interrupted local outputs."""
import json
from pathlib import Path
import tempfile
import time
import unittest
from uuid import uuid4

from fastapi.testclient import TestClient

from auth_fixture import LOCAL_ORIGIN, MOCK_CLIENT, owner_lookup, sign_in
from stemlab.engine import ProcessingError
from stemlab.server import create_app
from test_api import fixture


class RecoveryTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)

    def client(self, **kwargs):
        app = create_app(self.root, github_lookup=owner_lookup, **MOCK_CLIENT, **kwargs)
        return TestClient(app, base_url=LOCAL_ORIGIN, headers={"Origin": LOCAL_ORIGIN})

    def seed(self, status):
        folder = self.root / uuid4().hex
        folder.mkdir()
        (folder / "job.json").write_text(json.dumps({
            "id": folder.name, "status": status, "created_at": "2025-01-01",
            "model": "htdemucs", "suffix": ".mp3", "stems": ["vocals"] if status == "ready" else [],
        }))
        for name in ("input.mp3", "source.wav", "vocals.wav", "engine.log"):
            (folder / name).write_bytes(b"fixture")
        (folder / "inference").mkdir()
        (folder / "inference" / "partial.wav").touch()
        return folder

    def test_restart_discards_only_unfinished_audio_and_preserves_diagnostics(self):
        pending = [self.seed(status) for status in ("queued", "processing", "error")]
        ready = self.seed("ready")
        for _ in range(2):  # recovery is idempotent
            with self.client():
                for folder in pending:
                    self.assertEqual(json.loads((folder / "job.json").read_text())["status"], "error")
                    self.assertEqual({p.name for p in folder.iterdir()}, {"job.json", "engine.log"})
                self.assertEqual((ready / "vocals.wav").read_bytes(), b"fixture")

    def test_inconsistent_metadata_does_not_clean_another_project(self):
        ready = self.seed("ready")
        failed = self.seed("error")
        metadata = failed / "job.json"
        data = json.loads(metadata.read_text())
        data["id"] = ready.name
        metadata.write_text(json.dumps(data))
        with self.assertLogs("stemlab.server", level="WARNING"), self.client():
            self.assertTrue((ready / "vocals.wav").is_file())
            self.assertTrue((failed / "vocals.wav").is_file())

    def test_missing_finished_stem_is_a_normal_not_found(self):
        ready = self.seed("ready")
        (ready / "vocals.wav").unlink()
        with self.client() as client:
            sign_in(client)
            result = client.get(f"/api/projects/{ready.name}/stems/vocals")
            self.assertEqual(result.status_code, 404)

    def test_failed_worker_removes_partial_output(self):
        def failing_engine(source, output, model, progress):
            (output / "vocals.wav").write_bytes(b"partial")
            raise ProcessingError("Test interrompu.")

        with self.client(separator=failing_engine) as client:
            sign_in(client)
            result = client.post("/api/projects", data={"authorized": "true"},
                                 files={"file": ("file.wav", fixture(), "audio/wav")})
            self.assertEqual(result.status_code, 202)
            jid = result.json()["id"]
            deadline = time.monotonic() + 10
            while time.monotonic() < deadline:
                if client.get(f"/api/projects/{jid}").json()["status"] == "error":
                    break
                time.sleep(0.05)
            else:
                self.fail("worker did not finish")
            self.assertEqual({p.name for p in (self.root / jid).iterdir()}, {"job.json"})
