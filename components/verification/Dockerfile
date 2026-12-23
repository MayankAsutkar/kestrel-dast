FROM python:3.12-slim@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    KESTREL_MODE=standalone \
    KESTREL_PORT=8103 \
    KESTREL_CONTRACT_VERSION=1.0 \
    KESTREL_STATE_DIR=/var/lib/kestrel \
    KESTREL_ENABLE_P1_MOCK=false \
    KESTREL_INTEGRATED_POLICY_APPROVED=false

WORKDIR /app

COPY requirements.lock pyproject.toml ./
RUN python -m pip install --no-cache-dir -r requirements.lock

COPY verification ./verification
COPY policies ./policies
RUN python -m pip install --no-cache-dir --no-deps .

RUN useradd --create-home --uid 10001 kestrel && \
    mkdir -p /var/lib/kestrel && \
    chown -R kestrel:kestrel /app /var/lib/kestrel

USER kestrel
EXPOSE 8103

HEALTHCHECK --interval=30s --timeout=3s --start-period=5s --retries=3 \
    CMD python -c "import os, urllib.request; req = urllib.request.Request(f'http://127.0.0.1:{os.getenv(\"KESTREL_PORT\",\"8103\")}/v1/health', headers={'Authorization': f'Bearer {os.getenv(\"KESTREL_SERVICE_TOKEN\",\"\")}'}); urllib.request.urlopen(req, timeout=2)"

CMD ["python", "-m", "uvicorn", "verification.api:create_app", "--factory", "--host", "0.0.0.0", "--port", "8103"]
