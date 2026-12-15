"""Check deployment settings and both static configurations without network access."""

import json
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
PRODUCT = ROOT / "components/product"
vercel = json.loads((ROOT / "vercel.json").read_text())
assert vercel["framework"] is None and vercel["installCommand"] == ""
assert (
    vercel["outputDirectory"] == "dist"
    and vercel["buildCommand"] == "node deployment/static.mjs"
)
headers = {h["key"]: h["value"] for h in vercel["headers"][0]["headers"]}
assert vercel["headers"][0]["source"] == "/(.*)"
assert (
    headers["X-Frame-Options"] == "DENY"
    and headers["X-Content-Type-Options"] == "nosniff"
)
assert headers["Referrer-Policy"] == "no-referrer" and "Permissions-Policy" in headers
csp = headers["Content-Security-Policy"]
assert all(
    item in csp
    for item in ("frame-ancestors 'none'", "script-src 'self'", "connect-src 'none'")
)
assert "unsafe-" not in csp and "*" not in csp
(service,) = yaml.safe_load((ROOT / "render.yaml").read_text())["services"]
assert (
    service["runtime"] == "docker"
    and service["type"] == "web"
    and service["plan"] == "free"
)
assert service["autoDeployTrigger"] == "off" and service["branch"] == "main"
assert service["healthCheckPath"] == "/readyz" and service.get("numInstances", 1) == 1
assert ROOT / service["dockerContext"] == PRODUCT
assert ROOT / service["dockerfilePath"] == PRODUCT / "Dockerfile.demo"
assert service["envVars"] == [
    {"key": "WEB_CONCURRENCY", "value": "1"},
    {"key": "KESTREL_DEMO_TOKEN", "sync": False},
]
rules = (PRODUCT / "Dockerfile.demo.dockerignore").read_text().splitlines()
assert rules[0] == "**"
assert all(
    re.fullmatch(
        r"!(requirements\.lock|demo_runtime\.py|(?:fixtures/(?:controller/)?|server/)\w+\.py|ui/(?:js/|css/|fonts/)?[\w.*-]+\.(?:html|css|js|svg|woff2|txt))",
        rule,
    )
    for rule in rules[1:]
)


def build(folder, origin="", success=True):
    result = subprocess.run(
        ["node", ROOT / "deployment/static.mjs"],
        cwd=folder,
        check=False,
        capture_output=True,
        env={**os.environ, "KESTREL_CONSOLE_ORIGIN": origin},
        timeout=30,
    )
    assert (result.returncode == 0) == success, result.stderr


def snapshot(folder):
    return {
        p.relative_to(folder).as_posix(): p.read_bytes()
        for p in folder.rglob("*")
        if p.is_file()
    }


with tempfile.TemporaryDirectory() as tmp:
    folder = Path(tmp)
    ui = folder / "components/product/ui"
    shutil.copytree(PRODUCT / "ui", ui)
    for name in (
        ".env",
        "private.sqlite",
        "js/debug.js",
        "fonts/private.woff2",
        "audit.md",
        "labels.json",
    ):
        (ui / name).write_text("DO-NOT-PUBLISH")
    dist = folder / "dist"
    console = "https://operator.example.test"
    for origin in (console, ""):
        build(folder, origin)
        files = snapshot(dist)
        build(folder, origin)
        assert snapshot(dist) == files and files["landing.html"] == files["index.html"]
        assert len(files) == (23 if origin else 24)
        assert (
            not {"js/app.js", "js/api.js", "js/pages.js", "css/app.css"} & files.keys()
        )
        assert all(b"DO-NOT-PUBLISH" not in value for value in files.values())
        home = files["index.html"].decode()
        assert "data-public-demo" in home and "PUBLIC SYNTHETIC DEMO" in home
        assert 'href="/presentation.html"' in home and 'href="/demo.html"' in home
        for name in ("index.html", "demo.html"):
            text = files[name].decode()
            link = origin + "/" if origin else "/unavailable.html"
            assert f'href="{link}"' in text and 'href="/"' not in text
        for name, data in files.items():
            if name.endswith((".css", ".html")):
                text = data.decode()
                for url in re.findall(r"""(?:src=|href=|url\()["']([^"']+)""", text):
                    if url.startswith("#"):
                        assert f'id="{url[1:]}"' in text, (name, url)
                    elif not url.startswith(("https://github.com/", console + "/")):
                        assert (
                            url.startswith("/") and (url[1:] or "index.html") in files
                        ), (name, url)
    for invalid in (
        "http://demo.test",
        "https://user@demo.test",
        "https://demo.test/?key=private",
    ):
        build(folder, invalid, success=False)
    (dist / "unexpected.log").touch()
    build(folder, success=False)
print("Deployment settings, links, determinism and file exclusions passed")
