FROM python:3.11-slim@sha256:7032841967d07aa3353905945dc186901c89b6b319c61425f4439f677a4a8a34
WORKDIR /app
COPY requirements.lock ./
RUN python -m pip install --no-cache-dir -r requirements.lock
COPY controller ./controller
COPY scripts/demo.py ./scripts/demo.py
RUN useradd --create-home --uid 10001 kestrel \
    && mkdir -p /state /app/.tmp \
    && chown kestrel:kestrel /state /app/.tmp
USER 10001
ENV KESTREL_STATE_DIR=/state
EXPOSE 8101
HEALTHCHECK --interval=30s --timeout=3s --start-period=10s --retries=3 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8101/v1/health', timeout=2).read()" || exit 1
CMD ["python", "-m", "uvicorn", "controller.api:app", "--host", "0.0.0.0", "--port", "8101"]
