# Research and adoption record

Reviewed 2026-12-04. Sources below are design references, not evidence that
Kestrel has been evaluated with those systems. Their upstream versions can
change; no code from these projects has been imported.

Implementation review on 2026-12-05 kept the local SQLite scheduler and
deterministic fixture provider. No new framework, provider SDK, model service
or upstream implementation code was adopted. The direct runtime versions
below remain pinned in `requirements.lock`; a 2026-12-05 `pip-audit` with a new
cache directory returned no known vulnerabilities for the pinned set. This
does not establish artifact provenance, transitive licensing or future safety.

| Reference | Reviewed capability and decision |
|---|---|
| [LiteLLM proxy](https://github.com/BerriAI/litellm-docs/blob/main/docs/proxy/docker_quick_start.md) | Provides provider gateway and spend controls; upstream documents that a database is necessary to enforce its global budget. Not adopted; the local ledger remains the gate, and the gateway cannot call paid providers. Version/license not selected or verified for adoption. |
| [LangGraph](https://github.com/langchain-ai/langgraph) | Stateful agent orchestration, upstream MIT license. Useful as an architecture reference; not adopted. |
| [Wraith](https://github.com/p4rr4/wraith) | Autonomous web testing agent, upstream describes MIT licensing. Not adopted; unrestricted target execution is outside the controller's role. |
| [PentestGPT](https://github.com/GreyDGL/PentestGPT) | Multi-stage testing agent, upstream MIT license. Not adopted; autonomous tools cannot replace Warden authorization. |
| [Pydantic](https://docs.pydantic.dev/) | Typed validation; pinned runtime dependency. Per-field validation is not an authorization boundary. Installed version is recorded in `requirements.lock`; a full license and vulnerability review remains required. |
| [Presidio](https://github.com/data-privacy-stack/presidio/blob/main/docs/project_transition.md) | PII identification, upstream MIT license. Not adopted; probabilistic redaction cannot replace the existing alias-only allowlist. |
| [Ollama](https://github.com/ollama/ollama/blob/main/LICENSE) | Local inference, upstream MIT license. Not adopted; local inference still needs bounded resources and output validation. |
| [AgentDojo](https://arxiv.org/abs/2406.13352) | Prompt-injection evaluation environment. Not run; no claim of benchmark performance. |
| [InjecAgent](https://arxiv.org/abs/2403.02691) | Indirect prompt-injection benchmark. Not run; no claim of benchmark performance. |
| [OWASP prompt injection guidance](https://genai.owasp.org/llm2026/llm012026-prompt-injection/) | Untrusted text can alter model behavior. Keep model payload allowlisted and output incapable of granting authority; no sanitization can prove immunity. |

No provider prices or retention commitments have been verified. Paid providers
are disabled. Reassess package versions, transitive licenses, hashes, security
advisories and upstream terms before deployment.

Installed package metadata on the local Python 3.11 environment reports:
FastAPI 0.165.1 MIT, Pydantic 2.14.4 MIT, Uvicorn 0.55.0 BSD-3-Clause,
HTTPX 0.29.0 BSD-3-Clause, pytest 9.2.0 MIT and Ruff 0.17.6 MIT. This is a
metadata check of direct packages, not an independent audit of transitive
licenses or a security advisory review.
