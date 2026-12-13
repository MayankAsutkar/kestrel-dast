# UNTESTED on the authoring host (no Docker available). Review before use.
FROM python:3.12-slim@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
RUN useradd --system --uid 10001 --no-create-home warden
WORKDIR /app
COPY requirements.lock pyproject.toml ./
RUN pip install --no-cache-dir -r requirements.lock
COPY warden ./warden
COPY lab ./lab
USER 10001
EXPOSE 8104
CMD ["python", "-m", "warden"]
