"""The helper that has GitHub make the app of the hosted copy."""

import html
import importlib.util
import io
import json
import re
import threading
import urllib.error
import urllib.request
from pathlib import Path

import pytest

SCRIPT = Path(__file__).parents[2] / "scripts" / "github_app.py"
SITE = "https://atlas.example"
MADE = {"name": "atlas", "client_id": "an-id", "client_secret": "a-secret"}


def test_the_app_is_described_and_its_secrets_go_to_a_file(
    monkeypatch, tmp_path, capsys
):
    spec = importlib.util.spec_from_file_location("github_app", SCRIPT)
    script = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(script)
    monkeypatch.setattr(script, "FILE", tmp_path / ".env.hosting")
    real, asked = urllib.request.urlopen, []

    def urlopen(request, timeout=None):
        address = getattr(request, "full_url", request)
        if address.startswith("http://127.0.0.1"):
            return real(request, timeout=timeout)
        asked.append((request.get_method(), address))
        return io.BytesIO(json.dumps(MADE).encode())

    monkeypatch.setattr(script.urllib.request, "urlopen", urlopen)
    server = script.server(SITE)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        page = html.unescape(real(server.here).read().decode())
        app = json.loads(re.search(r'value="(\{.*?\})"', page)[1])
        assert app["callback_urls"] == [SITE + "/api/auth/callback"]
        assert app["default_permissions"] == {} and app["public"]
        # Only the answer to our own question counts.
        with pytest.raises(urllib.error.HTTPError):
            real(server.here + "/made?code=abc&state=made-up")
        assert not asked and not script.FILE.exists()
        reply = real(f"{server.here}/made?code=abc&state={server.state}").read()
    finally:
        server.shutdown()
        server.server_close()
    assert asked == [("POST", "https://api.github.com/app-manifests/abc/conversions")]
    lines = dict(x.split("=") for x in script.FILE.read_text().split())
    assert lines["GITHUB_CLIENT_SECRET"] == "a-secret"
    assert len(lines["CODEATLAS_SESSION_SECRET"]) == 64
    assert script.FILE.stat().st_mode & 0o077 == 0
    assert "a-secret" not in reply.decode() + capsys.readouterr().out
