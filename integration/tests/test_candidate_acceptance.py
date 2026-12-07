"""Configured actual factories on separate loopback sockets; no target access."""

import asyncio
import hashlib
import hmac
import json
import os
import socket
import subprocess
import threading
import time
from contextlib import ExitStack, contextmanager
from pathlib import Path

import httpx
import pytest
import uvicorn
from controller.api import create_app as controller_app
from discovery.api import create_app as discovery_app
from test_reviewed_candidate_flow import offline_flow, principal
from verification.api import create_app as verification_app
from warden.api import create_app as warden_app
from warden.service import Settings

from contracts.candidate_transport import NetworkCandidateClient
from contracts.review_v11 import canonical


@contextmanager
def serve(app, *, tls=False):
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    origin = f"{'https' if tls else 'http'}://127.0.0.1:{sock.getsockname()[1]}"
    root = Path(__file__).resolve().parents[2]
    ssl = (
        {
            "ssl_certfile": str(root / ".integration-local/localhost.crt"),
            "ssl_keyfile": str(root / ".integration-local/localhost.key"),
        }
        if tls
        else {}
    )
    server = uvicorn.Server(
        uvicorn.Config(
            app,
            log_level="critical",
            lifespan="on" if tls else "off",
            timeout_graceful_shutdown=2,
            **ssl,
        )
    )
    app.state.acceptance_server = server

    def run():
        factory = (
            asyncio.ProactorEventLoop if os.name == "nt" else asyncio.SelectorEventLoop
        )
        with asyncio.Runner(loop_factory=factory) as runner:
            runner.run(server.serve(sockets=[sock]))

    thread = threading.Thread(target=run, daemon=True)
    app.state.acceptance_thread = thread
    thread.start()
    try:
        for _ in range(150):
            if server.started:
                break
            time.sleep(0.02)
        assert server.started
        yield origin
    finally:
        server.should_exit = True
        thread.join(5)
        sock.close()
        assert not thread.is_alive()


@pytest.mark.parametrize("browser", [False, True])
def test_signed_four_service_network_and_product_projection(
    tmp_path, monkeypatch, browser
):
    from controller.review_v11 import CandidateController
    from fastapi.testclient import TestClient
    from server.app import create_app as product_app
    from server.config import load_settings
    from warden.candidate_ownership import produce_synthetic_ownership

    (
        _policy,
        context,
        _item,
        _record,
        _measurement,
        reviewed,
        _backend,
        _observer,
        event,
    ) = offline_flow(tmp_path)
    key = b"operator-fixture-key-for-config-only-32"
    keyfile = tmp_path / "operator-key"
    keyfile.write_bytes(key)
    monkeypatch.setenv("KESTREL_CANDIDATE_OPERATOR_KEY_FILE", str(keyfile))
    monkeypatch.setenv("KESTREL_CANDIDATE_REGISTRATION", "synthetic")
    monkeypatch.setenv("KESTREL_STATE_DIR", str(tmp_path / "verification-state"))

    def config(service, roles, batches, source=None):
        doc = {
            "schema_version": "1.1",
            "service": service,
            "principals": [
                principal(name, token, role).model_dump() for name, token, role in roles
            ],
            "contexts": [context.model_dump()],
            "batches": batches,
            "state_path": str(tmp_path / f"{service}-candidate.db"),
        }
        if source:
            doc["observation_service"] = source
        path = tmp_path / f"{service}.json"
        path.write_text(
            json.dumps(
                {
                    "document": doc,
                    "signature": hmac.new(
                        key, canonical(doc), hashlib.sha256
                    ).hexdigest(),
                }
            )
        )
        monkeypatch.setenv("KESTREL_CANDIDATE_CONFIG", str(path))
        return doc, path

    batches = {
        context.run_id: {"schema_version": "1.1", "items": [reviewed.model_dump()]}
    }
    config("warden", [("discovery", "discovery-secret", "discovery")], batches)
    settings = Settings(
        mode="integrated",
        port=0,
        state_dir=str(tmp_path / "warden-state"),
        anchor_dir=str(tmp_path / "warden-anchor"),
        anchor_key="a" * 64,
        policy_file=str(tmp_path / "not-enrolled"),
        principals_file=None,
        observer_url=None,
        observer_token=None,
        revision="synthetic-candidate",
    )
    wa = warden_app(settings)
    with ExitStack() as stack:
        warden_origin = stack.enter_context(serve(wa))
        config(
            "discovery",
            [
                ("controller", "controller-secret", "controller"),
                ("deployer", "deploy-secret", "deployer"),
            ],
            {},
            {"origin": warden_origin, "token": "discovery-secret"},
        )
        da = discovery_app(mode="integrated", state_dir=tmp_path / "discovery-state")
        discovery_origin = stack.enter_context(serve(da))
        controller_doc, controller_config = config(
            "controller",
            [("product", "product-secret", "controller")],
            {},
            {"origin": discovery_origin, "token": "controller-secret"},
        )
        ca = controller_app(
            {
                "mode": "integrated",
                "state_dir": str(tmp_path / "controller-state"),
                "identities": {
                    "product-secret": {
                        "identity_ref": "product",
                        "roles": ["viewer"],
                        "targets": [context.target_ref],
                    }
                },
                "limits": {},
            }
        )
        controller_origin = stack.enter_context(serve(ca))
        binding = {
            "run_id": context.run_id,
            "target_ref": context.target_ref,
            "revision": context.revision,
            "plan_id": "plan-1",
            "identity_ref": context.identity_ref,
            "resource_ref": "resource-1",
            "snapshot_ref": "snapshot-1",
            "authorization_digest": "a" * 64,
            "oracle_ref": "oracle-1",
            "audit_ref": "audit-1",
            "issued_at": "2026-01-01T00:00:00Z",
            "expires_at": context.expires_at,
        }
        captures, source_keys = [], {"primary": b"p" * 32, "independent": b"i" * 32}
        for source, source_key in source_keys.items():
            data = {
                name: binding[name]
                for name in (
                    "run_id",
                    "target_ref",
                    "revision",
                    "plan_id",
                    "identity_ref",
                    "resource_ref",
                    "snapshot_ref",
                    "authorization_digest",
                )
            }
            data.update(
                source_ref=source,
                observed_at="2026-01-01T00:00:01Z",
                access=False,
                positive_control=True,
                negative_control=True,
                authentication_valid=True,
            )
            captures.append(
                {
                    "data": data,
                    "signature": hmac.new(
                        source_key, canonical(data), hashlib.sha256
                    ).hexdigest(),
                }
            )
        evidence = produce_synthetic_ownership(
            binding=binding,
            captures=captures,
            source_keys=source_keys,
            now="2026-01-01T00:00:02Z",
        )
        config(
            "verification",
            [("controller", "verification-secret", "controller")],
            {context.run_id: {"evidence": evidence, "expected": binding}},
        )
        va = verification_app(
            mode="integrated",
            token="verification-secret",
            tokens={
                "verification-secret": {
                    "principal_id": "controller",
                    "targets": [context.target_ref],
                    "runs": [context.run_id],
                }
            },
            integrated_policy_approved=False,
        )
        verification_origin = stack.enter_context(serve(va))

        async def calls():
            await NetworkCandidateClient(discovery_origin, "deploy-secret").call(
                "revision", event
            )
            graph = await NetworkCandidateClient(
                controller_origin, "product-secret"
            ).call(
                "refresh", {"run_id": context.run_id, "target_ref": context.target_ref}
            )
            assert graph["revision"] == context.revision
            result = await NetworkCandidateClient(
                verification_origin, "verification-secret"
            ).call(
                "refresh", {"run_id": context.run_id, "target_ref": context.target_ref}
            )
            assert result == {
                "status": "eligible_for_review",
                "source": "test_fixture",
                "finding": None,
            }
            with pytest.raises(ValueError):
                await NetworkCandidateClient(warden_origin, "product-secret").call(
                    "refresh",
                    {"run_id": context.run_id, "target_ref": context.target_ref},
                )

        with asyncio.Runner(
            loop_factory=asyncio.ProactorEventLoop
            if os.name == "nt"
            else asyncio.SelectorEventLoop
        ) as runner:
            runner.run(calls())
        with httpx.Client(trust_env=False) as client:
            for origin in (controller_origin, discovery_origin, warden_origin):
                response = client.get(origin + "/v1/health")
                assert response.status_code in {200, 503}
                if "data" in response.json():
                    assert not response.json()["data"].get(
                        "ready", response.json()["data"].get("readiness")
                    )
            verification_health = client.get(
                verification_origin + "/v1/health",
                headers={"Authorization": "Bearer verification-secret"},
            )
            assert (
                verification_health.status_code == 200
                and verification_health.json()["data"]["readiness"] is False
            )
            assert (
                client.post(
                    verification_origin + "/v1/verify",
                    headers={"Authorization": "Bearer verification-secret"},
                    json={},
                ).status_code
                == 503
            )
        product = product_app(
            load_settings(
                {
                    "KESTREL_MODE": "integrated",
                    "KESTREL_CONTROLLER_URL": controller_origin,
                }
            )
        )
        with TestClient(
            product,
            base_url="https://localhost",
            backend_options={
                "loop_factory": asyncio.ProactorEventLoop
                if os.name == "nt"
                else asyncio.SelectorEventLoop
            },
        ) as client:
            assert (
                client.get(f"/api/v1/candidate/runs/{context.run_id}").status_code
                == 401
            )
            assert (
                client.post(
                    "/api/session", json={"token": "product-secret"}
                ).status_code
                == 200
            )
            response = client.get(f"/api/v1/candidate/runs/{context.run_id}")
            assert response.status_code == 200, response.text
            value = response.json()["data"]
            assert (
                value["source"] == "synthetic_candidate"
                and value["verified_live_finding"] is False
            )
            assert (
                value["inventory"]["status"] == "available"
                and value["evidence"]["status"] == "unavailable"
            )
            assert client.get("/api/v1/candidate/runs/not-scoped").status_code == 403
        if browser:
            root = Path(__file__).resolve().parents[2]
            if (
                not (root / ".integration-local/localhost.crt").is_file()
                or not (
                    root / "components/product/node_modules/@playwright/test"
                ).is_dir()
            ):
                pytest.skip("Local reviewed TLS fixture or Playwright unavailable")
            browser_product = product_app(
                load_settings(
                    {
                        "KESTREL_MODE": "integrated",
                        "KESTREL_CONTROLLER_URL": controller_origin,
                    }
                )
            )
            with serve(browser_product, tls=True) as product_origin:
                script = """
const { chromium } = require('@playwright/test');
(async () => {
 const browser = await chromium.launch({channel:'msedge', headless:true});
 try {
  const context = await browser.newContext({ignoreHTTPSErrors:true, viewport:{width:390,height:844}});
  const login = await context.request.post(process.argv[1]+'/api/session', {data:{token:'product-secret'}});
  if (login.status() !== 200) throw Error('login failed');
  const page = await context.newPage();
  page.setDefaultTimeout(7000);
  await page.goto(process.argv[1]+'/#/candidate?run=run-1');
  try { await page.getByRole('heading',{name:'Synthetic candidate',exact:true}).waitFor(); }
  catch(e) { throw Error(e.message+' BODY: '+await page.locator('body').innerText()); }
  await page.getByText('SYNTHETIC CANDIDATE — NOT ACQUIRED EVIDENCE OR VERIFIED LIVE FINDINGS',{exact:true}).waitFor();
  await page.getByText('Evidence: unavailable. No verified live finding is asserted.',{exact:true}).waitFor();
  if (await page.locator('body').evaluate(el => el.scrollWidth > window.innerWidth + 1)) throw Error('mobile overflow');
  console.log('PASS_CANDIDATE_TLS_BROWSER');
 } finally { await browser.close(); }
})().catch(err=>{console.error(err.message);process.exit(1)});
"""
                result = subprocess.run(
                    ["node", "-e", script, product_origin],
                    check=False,
                    cwd=root / "components/product",
                    capture_output=True,
                    text=True,
                    timeout=45,
                )
                assert result.returncode == 0, result.stderr
                assert "PASS_CANDIDATE_TLS_BROWSER" in result.stdout
        persisted = CandidateController(controller_doc["state_path"], None, "")
        assert (
            persisted.inventory(run_id=context.run_id, target_ref=context.target_ref)[
                "revision"
            ]
            == context.revision
        )
        # Same signed generation is restartable; mutation of an existing generation is not.
        monkeypatch.setenv("KESTREL_CANDIDATE_CONFIG", str(controller_config))
        controller_app(
            {
                "mode": "integrated",
                "state_dir": str(tmp_path / "controller-restart"),
                "identities": {},
                "limits": {},
            }
        )
        controller_doc["batches"] = {"changed": {}}
        controller_config.write_text(
            json.dumps(
                {
                    "document": controller_doc,
                    "signature": hmac.new(
                        key, canonical(controller_doc), hashlib.sha256
                    ).hexdigest(),
                }
            )
        )
        with pytest.raises(ValueError, match="mutation"):
            controller_app(
                {
                    "mode": "integrated",
                    "state_dir": str(tmp_path / "controller-mutated"),
                    "identities": {},
                    "limits": {},
                }
            )
        controller_doc["batches"] = {}
        controller_doc["generation"] = 2

        def save_controller_configuration():
            controller_config.write_text(
                json.dumps(
                    {
                        "document": controller_doc,
                        "signature": hmac.new(
                            key, canonical(controller_doc), hashlib.sha256
                        ).hexdigest(),
                    }
                )
            )

        save_controller_configuration()
        controller_app(
            {
                "mode": "integrated",
                "state_dir": str(tmp_path / "controller-generation2"),
                "identities": {},
                "limits": {},
            }
        )
        controller_doc["generation"] = 1
        save_controller_configuration()
        with pytest.raises(ValueError, match="rollback"):
            controller_app(
                {
                    "mode": "integrated",
                    "state_dir": str(tmp_path / "controller-rollback"),
                    "identities": {},
                    "limits": {},
                }
            )
        controller_doc["generation"] = 3
        controller_doc["contexts"][0]["revision"] = "mutated-existing-run"
        save_controller_configuration()
        with pytest.raises(ValueError, match="immutable"):
            controller_app(
                {
                    "mode": "integrated",
                    "state_dir": str(tmp_path / "controller-context-mutation"),
                    "identities": {},
                    "limits": {},
                }
            )
        monkeypatch.delenv("KESTREL_CANDIDATE_REGISTRATION")
        disabled = controller_app(
            {
                "mode": "integrated",
                "state_dir": str(tmp_path / "controller-disabled"),
                "identities": {},
                "limits": {},
            }
        )
        assert not hasattr(disabled.state, "candidate_backend")
        assert (
            CandidateController(controller_doc["state_path"], None, "").inventory(
                run_id=context.run_id, target_ref=context.target_ref
            )["revision"]
            == context.revision
        )
        # Remove the observation dependency; refresh fails without overwriting the stored graph.
        wa.state.acceptance_server.should_exit = True
        wa.state.acceptance_thread.join(5)
        assert not wa.state.acceptance_thread.is_alive()
        with httpx.Client(trust_env=False) as client:
            response = client.post(
                controller_origin + "/candidate/v1.1/refresh",
                headers={
                    "Authorization": "Bearer product-secret",
                    "Accept": "application/vnd.kestrel.candidate+json;version=1.1",
                },
                json={
                    "schema_version": "1.1",
                    "request_id": "dependency-test",
                    "data": {
                        "run_id": context.run_id,
                        "target_ref": context.target_ref,
                    },
                },
            )
            assert response.status_code != 200
        assert (
            persisted.inventory(run_id=context.run_id, target_ref=context.target_ref)[
                "revision"
            ]
            == context.revision
        )
    wa.state.svc.close()
