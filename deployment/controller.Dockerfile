FROM python:3.11-slim@sha256:7032841967d07aa3353905945dc186901c89b6b319c61425f4439f677a4a8a34
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
COPY components/controller/requirements.lock ./
RUN python -m pip install --no-cache-dir -r requirements.lock && python -m pip check \
    && mkdir -p /var/data && chown 10001:10001 /var/data && chmod 700 /var/data
COPY components/controller/controller/ ./controller/
COPY deployment/staging.py ./
USER 10001:10001
EXPOSE 8101
ENTRYPOINT ["python", "staging.py", "controller"]
