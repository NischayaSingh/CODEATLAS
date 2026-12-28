"""Make the GitHub App that people sign in with on the hosted copy.

GitHub can make an app from a description that a page sends it. This opens that page with
everything filled in, and you press Create there. GitHub then hands the app's ID and
secret to this computer. They go into .env.hosting, with a new secret for the sessions,
and are never printed. Vercel can import that file under Settings > Environment Variables.

    python scripts/github_app.py https://your-site.vercel.app
"""

import html
import json
import os
import secrets
import sys
import urllib.request
import webbrowser
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

FILE = Path(__file__).resolve().parents[1] / ".env.hosting"
API = "https://api.github.com"
PAGE = """<!doctype html><meta charset="utf-8"><title>CodeAtlas</title>
<body style="font:16px/1.6 system-ui;max-width:34rem;margin:15vh auto;padding:0 1rem">
"""


def described(site, here):
    """The app as docs/HOSTING.md sets it up: it may do nothing but say who signs in."""
    return {
        "name": (urlsplit(site).hostname or "").split(".")[0][:34],
        "url": site,
        "redirect_url": here + "/made",
        "callback_urls": [site + "/api/auth/callback"],
        "public": True,
        "default_permissions": {},
        "default_events": [],
        "request_oauth_on_install": False,
    }


def store(app):
    lines = {
        "GITHUB_CLIENT_ID": app["client_id"],
        "GITHUB_CLIENT_SECRET": app["client_secret"],
        "CODEATLAS_SESSION_SECRET": secrets.token_hex(32),
    }
    # Only this user may read it, from the first moment on.
    made = os.open(FILE, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(made, "w") as f:
        f.writelines(f"{name}={value}\n" for name, value in lines.items())


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        asked = urlsplit(self.path)
        if asked.path == "/":
            return self.say(self.server.form)
        sent = {k: v[0] for k, v in parse_qs(asked.query).items()}
        if asked.path != "/made" or not secrets.compare_digest(
            sent.get("state", ""), self.server.state
        ):
            return self.say("Nothing to see here.", 404)
        code = urllib.request.quote(sent.get("code", ""), safe="")
        try:
            request = urllib.request.Request(
                f"{API}/app-manifests/{code}/conversions", method="POST"
            )
            with urllib.request.urlopen(request, timeout=30) as reply:
                app = json.load(reply)
            store(app)
        except (OSError, KeyError, ValueError) as exc:
            print("GitHub did not hand over the app:", type(exc).__name__)
            return self.say("<h1>That did not work</h1>Start again.", 502)
        name = html.escape(app.get("name", ""))
        self.say(
            f"<h1>{name} is ready</h1>Its ID and secret are in <code>.env.hosting</code>"
            " in the project folder. Import that file in Vercel, under Settings, "
            "Environment Variables. You can close this page."
        )
        print(f"Made the GitHub App {app.get('name')}. Its secrets are in {FILE.name}.")
        self.server.done = True

    def say(self, text, status=200):
        self.send_response(status)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.end_headers()
        self.wfile.write((PAGE + text).encode())

    def log_message(self, *_):
        """The address holds a code that is worth the app's secret."""


def server(site):
    found = HTTPServer(("127.0.0.1", 0), Handler)
    here = f"http://127.0.0.1:{found.server_port}"
    found.done, found.state, found.here = False, secrets.token_urlsafe(24), here
    manifest = html.escape(json.dumps(described(site, here)))
    found.form = (
        '<form method="post" action="https://github.com/settings/apps/new?state='
        f'{found.state}"><input type="hidden" name="manifest" value="{manifest}">'
        "<h1>Make the GitHub App</h1><p>GitHub shows what is filled in. "
        "Press <b>Create GitHub App</b> there.</p>"
        '<button style="font:inherit;padding:.5rem 1rem">Continue to GitHub</button>'
        "</form>"
    )
    return found


def main():
    site = (sys.argv[1] if len(sys.argv) > 1 else "").rstrip("/")
    if not site.startswith("https://"):
        sys.exit("Give the address of the site, such as https://your-site.vercel.app")
    if FILE.exists():
        sys.exit(f"{FILE.name} is there already. Move it away to make another app.")
    waiting = server(site)
    print("Continue in the browser:", waiting.here, flush=True)
    webbrowser.open(waiting.here)
    while not waiting.done:
        waiting.handle_request()


if __name__ == "__main__":
    main()
