FROM python:3.12-slim@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016
WORKDIR /app
COPY requirements.lock ./
RUN python -m pip install --no-cache-dir -r requirements.lock \
    && useradd --create-home kestrel
COPY discovery /app/discovery
COPY fixtures /app/fixtures
USER kestrel
ENV KESTREL_STATE_DIR=/home/kestrel/.state
CMD ["python", "-m", "discovery.api"]
