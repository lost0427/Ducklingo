import tempfile
import unittest
from pathlib import Path

from fastapi.testclient import TestClient

from backend.app import create_app
from backend.auth.api import AuthConfig


class AppSecurityTest(unittest.TestCase):
    def test_static_paths_stay_inside_dist_and_docs_are_disabled(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            dist = root / "frontend" / "dist"
            dist.mkdir(parents=True)
            (dist / "index.html").write_text("homepage", encoding="utf-8")
            (dist / "public.txt").write_text("public", encoding="utf-8")
            (root / "secret.txt").write_text("secret", encoding="utf-8")
            client = TestClient(create_app(root / "app.db", AuthConfig(cookie_secure=False), root))
            for path in ("/%2e%2e/%2e%2e/secret.txt", "/openapi.json", "/docs", "/redoc", "/docs/oauth2-redirect"):
                with self.subTest(path=path):
                    self.assertEqual(client.get(path).status_code, 404)
            self.assertEqual(client.get("/public.txt").text, "public")
            self.assertEqual(client.get("/settings").text, "homepage")

    def test_static_symlink_cannot_escape_dist(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            dist = root / "frontend" / "dist"
            dist.mkdir(parents=True)
            secret = root / "secret.txt"
            secret.write_text("secret", encoding="utf-8")
            try:
                (dist / "link.txt").symlink_to(secret)
            except OSError:
                self.skipTest("Symlinks are unavailable")
            client = TestClient(create_app(root / "app.db", AuthConfig(cookie_secure=False), root))
            self.assertEqual(client.get("/link.txt").status_code, 404)
