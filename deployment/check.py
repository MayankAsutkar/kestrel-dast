"""Check deployment settings and both static configurations without network access."""

import json
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path, PurePosixPath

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
assert service["autoDeployTrigger"] == "off"
assert service["branch"] == "deployment/hosted-product"
assert service["healthCheckPath"] == "/readyz" and service.get("numInstances", 1) == 1
assert ROOT / service["dockerContext"] == PRODUCT
assert ROOT / service["dockerfilePath"] == PRODUCT / "Dockerfile.demo"
assert service["envVars"] == [
    {"key": "WEB_CONCURRENCY", "value": "1"},
    {"key": "KESTREL_DEMO_TOKEN", "sync": False},
]
rules = (PRODUCT / "Dockerfile.demo.dockerignore").read_text().splitlines()
assert rules[0] == "**"
image_files = set()
for rule in rules[1:]:
    assert re.fullmatch(
        r"!(requirements\.lock|demo_runtime\.py|(?:fixtures/(?:controller/)?|server/)\w+\.py"
        r"|ui/data/evaluation-summary\.json|ui/(?:js/|css/|fonts/)?[\w.-]+\.(?:html|css|js|svg|woff2|txt))",
        rule,
    ), rule
    path = rule[1:]
    assert (PRODUCT / path).is_file() and not (PRODUCT / path).is_symlink(), path
    image_files.add(path)
copied = set()
for line in (PRODUCT / "Dockerfile.demo").read_text().splitlines():
    if line.startswith("COPY "):
        _, *sources, destination = line.split()
        for source in sources:
            assert PurePosixPath(source).parent == PurePosixPath(destination), source
            copied.add(source)
assert image_files == copied, image_files ^ copied
assert {
    "requirements.lock",
    "demo_runtime.py",
    "server/app.py",
    "server/challenge_public.py",
    "fixtures/controller/fixture_controller.py",
    "ui/index.html",
    "ui/landing.html",
    "ui/demo.html",
    "ui/data/evaluation-summary.json",
} <= image_files


def check_assets(files, console_link):
    """Check page references, fonts, ES module imports and lazy-loaded assets."""
    for name, data in files.items():
        if name.endswith(".js"):
            for module in re.findall(
                r"""(?:\bfrom\s+|\bimport\s*(?:\(\s*)?)["']([^"']+)["']""",
                data.decode(),
            ):
                asset = (PurePosixPath(name).parent / module).as_posix()
                assert module.startswith("./") and asset in files, (name, module)
        if name.endswith((".css", ".html")):
            text = data.decode()
            for url in re.findall(r"""(?:src=|href=|url\()["']([^"']+)""", text):
                if url.startswith("#"):
                    assert f'id="{url[1:]}"' in text, (name, url)
                elif url != console_link and not url.startswith("https://github.com/"):
                    path = url.partition("?")[0]
                    assert (
                        path.startswith("/") and (path[1:] or "index.html") in files
                    ), (
                        name,
                        url,
                    )


image_ui = {
    path.removeprefix("ui/"): (PRODUCT / path).read_bytes()
    for path in image_files
    if path.startswith("ui/")
}
check_assets(image_ui, "/#/login")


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
    for invalid in (
        "http://demo.test",
        "https://user@demo.test",
        "https://demo.test/?key=private",
        "https://demo.test/",
        "https://demo.test/#/login",
        "https://demo.test:443",
        "https://" + "a." * 126 + "test",
    ):
        build(folder, invalid, success=False)
        assert not dist.exists()
    for origin in (console, ""):
        build(folder, origin)
        files = snapshot(dist)
        build(folder, origin)
        assert snapshot(dist) == files and files["landing.html"] == files["index.html"]
        assert len(files) == (20 if origin else 21)
        assert ("unavailable.html" in files) == (not origin)
        assert files.keys() - {"404.html", "unavailable.html"} <= image_ui.keys()
        assert files.keys().isdisjoint(
            {
                "js/app.js",
                "js/api.js",
                "js/boot.js",
                "js/challenge_page.js",
                "js/lab_pages.js",
                "js/pages.js",
                "css/app.css",
                "data/evaluation-summary.json",
            }
        )
        assert all(b"DO-NOT-PUBLISH" not in value for value in files.values())
        home = files["index.html"].decode()
        assert "data-public-demo" in home and "PUBLIC SYNTHETIC DEMO" in home
        assert 'href="#capabilities"' in home and 'href="/demo.html"' in home
        assert "CHECKING ENVIRONMENT" not in home and "real run data" not in home
        link = origin + "/#/login" if origin else "/unavailable.html"
        for name in ("index.html", "demo.html"):
            text = files[name].decode()
            original = image_ui["landing.html" if name == "index.html" else name]
            assert (
                text.count(f'href="{link}"') == original.count(b'href="/#/login"') > 0
            )
            assert 'href="/#/login"' not in text and 'href="/"' not in text
            assert ("Console unavailable" in text) == (not origin)
        check_assets(files, link)
    (dist / "unexpected.log").touch()
    build(folder, success=False)
print("Deployment settings, links, determinism and file exclusions passed")
