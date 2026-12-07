"""Create a local-only TLS certificate without modifying the OS trust store."""

import os
import shutil
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main():
    directory = ROOT / ".integration-local"
    directory.mkdir(mode=0o700, exist_ok=True)
    cert, key = directory / "localhost.crt", directory / "localhost.key"
    if cert.exists() or key.exists():
        raise SystemExit("TLS files exist; no files overwritten")
    executable = shutil.which("openssl")
    if not executable and os.name == "nt":
        candidate = Path("C:/Program Files/Git/usr/bin/openssl.exe")
        if candidate.is_file():
            executable = str(candidate)
    if not executable:
        raise SystemExit(
            "OpenSSL required, or provision localhost.crt/key from your local CA"
        )
    subprocess.run(
        [
            executable,
            "req",
            "-x509",
            "-newkey",
            "rsa:2048",
            "-nodes",
            "-keyout",
            str(key),
            "-out",
            str(cert),
            "-days",
            "30",
            "-subj",
            "/CN=localhost",
            "-addext",
            "subjectAltName=DNS:localhost,IP:127.0.0.1",
        ],
        check=True,
        capture_output=True,
        timeout=30,
    )
    key.chmod(0o600)
    print("Created local TLS certificate; OS trust settings unchanged")


if __name__ == "__main__":
    main()
