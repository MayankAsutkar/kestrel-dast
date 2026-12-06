# Kestrel product (Mission Control BFF + static UI). Integrated mode needs
# KESTREL_CONTROLLER_URL at runtime; nothing secret is baked into the image.
FROM python:3.13-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 \
    KESTREL_BIND_HOST=0.0.0.0 KESTREL_ALLOW_NON_LOOPBACK_BIND=1 KESTREL_PORT=8105
WORKDIR /app
COPY requirements.lock .
RUN pip install --no-cache-dir -r requirements.lock
COPY server/ server/
COPY ui/ ui/
COPY fixtures/ fixtures/
COPY benchmarks/__init__.py benchmarks/__init__.py
COPY benchmarks/scoring/ benchmarks/scoring/
COPY benchmarks/runner/ benchmarks/runner/
RUN useradd --uid 10001 --no-create-home kestrel && chown -R kestrel /app
USER 10001
EXPOSE 8105
CMD ["python", "-m", "server.app"]
