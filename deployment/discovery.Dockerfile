FROM python:3.12-slim@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
COPY components/discovery/requirements.lock ./
RUN python -m pip install --no-cache-dir -r requirements.lock && python -m pip check \
    && mkdir -p /var/data && chown 10001:10001 /var/data && chmod 700 /var/data
COPY components/discovery/discovery/ ./discovery/
COPY deployment/staging.py ./
USER 10001:10001
EXPOSE 8102
ENTRYPOINT ["python", "staging.py", "discovery"]
