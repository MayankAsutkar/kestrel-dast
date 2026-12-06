FROM python:3.12-slim
WORKDIR /app
COPY requirements.lock ./
RUN python -m pip install --no-cache-dir -r requirements.lock \
    && useradd --create-home kestrel
COPY discovery /app/discovery
COPY fixtures /app/fixtures
USER kestrel
ENV KESTREL_STATE_DIR=/home/kestrel/.state
CMD ["python", "-m", "discovery.api"]
