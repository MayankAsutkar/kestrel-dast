FROM python:3.13-slim@sha256:168d3a5d10f2152f8e8d77b6843ac82c22a846cfefeef7afdf9aa630404e82a7
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
COPY components/product/requirements.lock ./
RUN python -m pip install --no-cache-dir -r requirements.lock && python -m pip check \
    && mkdir -p /var/data && chown 10001:10001 /var/data && chmod 700 /var/data
COPY components/product/server/ ./server/
COPY components/product/ui/ ./ui/
COPY deployment/staging.py ./
USER 10001:10001
EXPOSE 10000
ENTRYPOINT ["python", "staging.py", "product"]
