FROM python:3.11-alpine@sha256:66efe2080936ef8bc36355278e0df15159d1287a020af34176d0079e9b8d4586
WORKDIR /app
COPY requirements.txt .
RUN apk add --no-cache --upgrade busybox=1.38.0-r12 busybox-binsh=1.38.0-r12 ssl_client=1.38.0-r12 sqlite-libs=3.54.1-r1 && pip install --no-cache-dir -r requirements.txt && pip uninstall -y pip setuptools && adduser -D -u 10001 appuser
COPY --chown=appuser:appuser app.py wsgi.py ./
ENV APP_DB_PATH=/tmp/lab09.db
ENV PYTHONUNBUFFERED=1
ENV PYTHONDONTWRITEBYTECODE=1
USER appuser
EXPOSE 8080
HEALTHCHECK --interval=10s --timeout=3s --start-period=5s --retries=3 CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8080/', timeout=2)"
CMD ["gunicorn", "--bind", "0.0.0.0:8080", "--workers", "1", "--threads", "2", "--worker-tmp-dir", "/tmp", "--access-logfile", "-", "--error-logfile", "-", "wsgi:app"]
