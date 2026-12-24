"""Create a fresh, allowlisted Vercel source bundle from a committed revision."""

import argparse
import io
import json
import re
import subprocess
import tarfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PRODUCT = "components/product/"
MODULES = {
    "workspace": ("__init__", "app", "auth", "db", "google", "projects", "report_io"),
    "server": ("__init__", "reports", "schemas"),
}
UI = (
    "index.html",
    "workspace.js",
    "auth.js",
    "workspace.css",
    "auth.css",
    "google.html",
    "google.js",
    "privacy.html",
)
ASSETS = (
    "bird-blueprint.svg",
    "favicon.svg",
    "demo.html",
    "css/demo.css",
    "css/landing.css",
    "css/landing-extras.css",
    "js/demo.js",
    "fonts/SPACE-GROTESK-LICENSE.txt",
    "fonts/JETBRAINS-MONO-LICENSE.txt",
    "fonts/jetbrains-mono-400.woff2",
    "fonts/jetbrains-mono-700.woff2",
    "fonts/space-grotesk-400.woff2",
    "fonts/space-grotesk-700.woff2",
)
CSP = (
    "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self'; "
    "font-src 'self'; connect-src 'self'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'"
)
GOOGLE_CSP = (
    "default-src 'none'; script-src 'self' https://accounts.google.com/gsi/client; "
    "style-src 'self' https://accounts.google.com/gsi/style; img-src 'self'; font-src 'self'; "
    "connect-src 'self' https://accounts.google.com/gsi/; frame-src https://accounts.google.com/gsi/; "
    "base-uri 'none'; form-action 'self'; frame-ancestors 'none'"
)
HEADERS = {
    "Content-Security-Policy": CSP,
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
}
CONFIG = {
    "framework": "fastapi",
    "regions": ["sin1"],
    "outputDirectory": "public",
    "headers": [
        {
            "source": "/(.*)",
            "headers": [{"key": k, "value": v} for k, v in HEADERS.items()],
        },
        {
            "source": "/google.html",
            "headers": [
                {"key": "Content-Security-Policy", "value": GOOGLE_CSP},
                {
                    "key": "Cross-Origin-Opener-Policy",
                    "value": "same-origin-allow-popups",
                },
                {"key": "Referrer-Policy", "value": "strict-origin-when-cross-origin"},
                {"key": "Cache-Control", "value": "private, no-store"},
            ],
        },
    ],
    "redirects": [{"source": "/landing.html", "destination": "/", "permanent": False}],
}


def package(output):
    revision = subprocess.check_output(
        ["git", "rev-parse", "HEAD"], cwd=ROOT, text=True
    ).strip()
    if not re.fullmatch("[0-9a-f]{40}", revision):
        raise ValueError("Expected a Git commit.")
    files = {
        PRODUCT + f"{module}/{name}.py": f"{module}/{name}.py"
        for module, names in MODULES.items()
        for name in names
    }
    files.update({PRODUCT + "workspace/ui/" + name: "public/" + name for name in UI})
    files.update({PRODUCT + "ui/" + name: "public/" + name for name in ASSETS})
    files["deployment/workspace-requirements.txt"] = "requirements.txt"
    archive = subprocess.check_output(
        ["git", "archive", "--format=tar", revision, "--", *files], cwd=ROOT
    )
    output.mkdir(parents=True, exist_ok=False)
    with tarfile.open(fileobj=io.BytesIO(archive), mode="r:") as tree:
        for src, dest in files.items():
            entry = tree.getmember(src)
            if not entry.isfile():
                raise ValueError(src)
            data = tree.extractfile(entry).read()
            if dest == "public/demo.html":
                data = (
                    data.replace(b"/landing.html", b"/")
                    .replace(b"Explore KESTREL", b"Workspace")
                    .replace(b"Launch Console", b"Sign in")
                    .replace(b"Authenticated console", b"Sign in")
                    .replace(b"KESTREL overview", b"Workspace")
                )
            path = output / dest
            path.parent.mkdir(exist_ok=True, parents=True)
            path.write_bytes(data)
    (output / ".python-version").write_text("3.13\n", encoding="ascii")
    (output / "app.py").write_text(
        "from workspace.app import create_app\n"
        "from fastapi.responses import HTMLResponse\n\n"
        f"app = create_app(revision={revision!r})\n\n"
        "@app.get('/', response_class=HTMLResponse)\n"
        "def home():\n"
        f"    return {(output / 'public/index.html').read_text(encoding='utf-8')!r}\n",
        encoding="utf-8",
    )
    (output / "vercel.json").write_text(
        json.dumps(CONFIG, indent=2) + "\n", encoding="ascii"
    )
    print(f"Packaged workspace {revision} in {output}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "output", type=Path, help="New directory, outside any public directory"
    )
    package(parser.parse_args().output)
