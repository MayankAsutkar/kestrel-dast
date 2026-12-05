# UNTESTED on the authoring host (no Docker available). Review before use.
FROM python:3.12-slim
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
