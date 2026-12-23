"""Check one deployed workspace revision using a disposable account, entirely in memory."""

import argparse
import json
import re
import secrets
import sys
from http.client import HTTPSConnection
from http.cookies import SimpleCookie
from uuid import UUID

ORIGINS = {"https://kestrel-dast.vercel.app", "https://kestrel-workspace.onrender.com"}
COOKIE = "__Host-kestrel-workspace"
AUTH = "/api/auth"
PROJECTS = "/api/projects"


class CheckError(Exception):
    """Only messages built from local constants and HTTP status codes may be logged."""


def require(condition, message):
    if not condition:
        raise CheckError(message)


class Workspace:
    def __init__(self, origin, revision):
        require(
            origin in ORIGINS,
            "Use an approved HTTPS workspace origin without a trailing slash.",
        )
        require(
            re.fullmatch("[0-9a-f]{40}", revision),
            "Supply the full lowercase Git commit SHA.",
        )
        self.origin = origin
        self.revision = revision
        self.credentials = {
            "username": "smoke-" + secrets.token_hex(12),
            "password": secrets.token_urlsafe(32),
        }
        self.cookie = self.csrf = None
        self.cleanup_needed = False

    def request(self, path, payload=None, expected=200):
        method = "GET" if payload is None else "POST"
        headers = {"Origin": self.origin, "Cache-Control": "no-cache"}
        body = None
        if self.cookie:
            headers["Cookie"] = f"{COOKIE}={self.cookie}"
        if payload is not None:
            headers["Content-Type"] = "application/json"
            body = json.dumps(payload).encode()
            if self.csrf:
                headers["X-Kestrel-CSRF"] = self.csrf
        # Direct TLS, no ambient cookies or proxies, no redirect handling.
        timeout = 120 if path == "/api/ready" else 30
        conn = HTTPSConnection(self.origin.removeprefix("https://"), timeout=timeout)
        try:
            if path == AUTH + "/signup":
                # A connection failure can occur after the registration commits.
                self.cleanup_needed = True
            conn.request(method, path, body, headers)
            response = conn.getresponse()
            if path == AUTH + "/signup" and 300 <= response.status < 500:
                self.cleanup_needed = False
            route = re.sub(r"[0-9a-f-]{36}", "{id}", path)
            require(
                response.status == expected,
                f"{method} {route} returned HTTP {response.status}.",
            )
            raw = response.read(1_000_001)
            require(len(raw) <= 1_000_000, f"Oversized response at {route}.")
            markdown = path.endswith("/report.md")
            media = "text/markdown" if markdown else "application/json"
            require(
                response.headers.get_content_type() == media,
                f"Unexpected content at {route}.",
            )
            if path.endswith(("/report.md", "/report.json")):
                disposition = response.headers.get("Content-Disposition", "")
                require(
                    disposition.startswith("attachment;"),
                    "Missing report download header.",
                )
            if path in {
                AUTH + "/signup",
                AUTH + "/login",
                AUTH + "/logout",
                AUTH + "/delete",
            }:
                self.read_cookie(
                    response.headers, path.endswith(("/logout", "/delete"))
                )
            return raw.decode("utf-8") if markdown else json.loads(raw)
        finally:
            conn.close()

    def read_cookie(self, headers, signed_out):
        cookies = [
            SimpleCookie(line).get(COOKIE) for line in headers.get_all("Set-Cookie", [])
        ]
        matches = [cookie for cookie in cookies if cookie is not None]
        require(len(matches) == 1, "Missing or duplicate workspace cookie.")
        cookie = matches[0]
        require(
            cookie["secure"]
            and cookie["httponly"]
            and cookie["samesite"].lower() == "strict"
            and cookie["path"] == "/"
            and not cookie["domain"],
            "Workspace cookie flags are incorrect.",
        )
        if signed_out:
            require(
                cookie["max-age"] == "0" and not cookie.value,
                "Session cookie was not cleared.",
            )
            self.cookie = self.csrf = None
        else:
            require(
                re.fullmatch(r"[A-Za-z0-9_-]{43}", cookie.value),
                "Invalid workspace session cookie.",
            )
            self.cookie = cookie.value

    def authenticate(self, action):
        self.cookie = self.csrf = None
        result = self.request(f"{AUTH}/{action}", self.credentials)
        require(
            result.get("authenticated") is True
            and result.get("username") == self.credentials["username"]
            and re.fullmatch("[0-9a-f]{64}", result.get("csrf", "")),
            "Account identity or CSRF check failed.",
        )
        self.csrf = result["csrf"]
        if action == "signup":
            require(
                re.fullmatch(r"[A-Za-z0-9_-]{43}", result.pop("recovery_code", "")),
                "Missing recovery code.",
            )
        return result

    def check_projects(self):
        require(self.request(PROJECTS) == [], "The new workspace was not empty.")
        metadata = {
            "name": "Workspace check",
            "description": "Temporary project",
            "revision": "1.0",
        }
        project = self.request(PROJECTS, metadata, expected=201)
        path = f"{PROJECTS}/{UUID(project['id'])}"
        require(
            metadata.items() <= project.items() and project["version"] == 1,
            "Project creation failed.",
        )
        require(self.request(path) == project, "Project read failed.")
        document = {
            "openapi": "3.1.0",
            "info": {"title": "Inventory", "version": "1.0"},
            "paths": {"/items": {"get": {"responses": {"200": {"description": "OK"}}}}},
        }
        project = self.request(
            path + "/import", {"version": project["version"], "document": document}
        )
        endpoint = {
            "path": "/items",
            "method": "GET",
            "classification": "unknown",
            "origin": "OpenAPI document",
        }
        require(
            len(project["endpoints"]) == 1
            and endpoint.items() <= project["endpoints"][0].items(),
            "OpenAPI inventory import failed.",
        )
        record = {
            "title": "Review documentation",
            "severity": "low",
            "detail": "Missing example",
            "remediation": "Document the response",
        }
        project = self.request(
            path + "/findings", {"version": project["version"], **record}
        )
        (finding,) = project["findings"]
        require(
            record.items() <= finding.items()
            and finding["status"] == "open"
            and finding["origin"] == "Manual entry",
            "Manual finding creation failed.",
        )
        review = {
            "version": project["version"],
            "status": "resolved",
            "note": "Example added",
        }
        project = self.request(f"{path}/findings/{UUID(finding['id'])}", review)
        require(
            project["findings"] == [dict(finding, status="resolved")]
            and project["history"][0]["action"] == "Manual review"
            and review["note"] in project["history"][0]["detail"],
            "Review or activity history failed.",
        )

        try:
            require(
                self.request(AUTH + "/logout", {}) == {"authenticated": False},
                "Logout failed.",
            )
        finally:
            # If the logout response is lost, cleanup needs a fresh session.
            self.cookie = self.csrf = None
        require(
            self.request(AUTH + "/session") == {"authenticated": False},
            "Session remained active.",
        )
        self.request(path, expected=401)
        session = self.authenticate("login")
        require(self.request(AUTH + "/session") == session, "Sign-in session failed.")
        require(self.request(path) == project, "Project did not persist after sign-in.")

        report = self.request(path + "/report.json")
        require(
            report["report_schema"] == "kestrel.workspace.report"
            and report["report_version"] == "1.0"
            and report["generated_at"]
            and all(
                report[key] == project[key]
                for key in (*metadata, "endpoints", "findings", "history")
            ),
            "JSON report does not match the saved project.",
        )
        markdown = self.request(path + "/report.md")
        fields = (
            "# Workspace check",
            "### Review documentation",
            "Status **resolved**",
            "GET | /items",
            "Example added",
        )
        require(
            all(field in markdown for field in fields), "Markdown report is incomplete."
        )

    def run(self):
        ready = self.request("/api/ready")
        require(
            ready.get("ready") is True
            and ready.get("mode") == "workspace"
            and ready.get("revision") == self.revision,
            "Workspace is not ready at the requested revision.",
        )
        try:
            session = self.authenticate("signup")
            require(
                self.request(AUTH + "/session") == session,
                "Registration session failed.",
            )
            self.check_projects()
        finally:
            if self.cleanup_needed:
                try:
                    if not self.csrf:
                        self.authenticate("login")
                    deleted = self.request(
                        AUTH + "/delete", {"password": self.credentials["password"]}
                    )
                    require(deleted == {"authenticated": False}, "Deletion failed.")
                except Exception:  # noqa: BLE001 - avoid printing any credential material
                    raise CheckError(
                        "Could not confirm temporary account deletion."
                    ) from None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--origin", required=True)
    parser.add_argument("--revision", required=True)
    args = parser.parse_args()
    try:
        Workspace(args.origin, args.revision).run()
    except CheckError as exc:
        print(f"Workspace check failed. {exc}", file=sys.stderr)
        return 1
    except Exception:  # noqa: BLE001 - avoid printing any credential material
        # Transport, cookie and parsing exceptions may contain sensitive material.
        print(
            "Workspace check failed. Connection error or invalid response.",
            file=sys.stderr,
        )
        return 1
    print(
        "Sign-in, persistence, inventory, review and report checks passed. Temporary account deleted."
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
