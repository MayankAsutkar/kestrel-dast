FROM python:3.12-slim@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
COPY components/verification/requirements.lock ./
RUN python -m pip install --no-cache-dir -r requirements.lock && python -m pip check \
    && mkdir -p /var/data && chown 10001:10001 /var/data && chmod 700 /var/data
COPY components/verification/verification/ ./verification/
COPY components/verification/policies/ ./policies/
COPY deployment/staging.py ./
USER 10001:10001
EXPOSE 8103
ENTRYPOINT ["python", "staging.py", "verification"]
