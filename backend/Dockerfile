# The API image for Render (ADR 0022). Build from backend/: docker build -t samarthansathi-api .
# One stage: every dependency installs from a wheel, so there is no compiler to leave behind.
# Pinned by digest, so a build gets exactly the base that was scanned (Phase 9A); move it on
# deliberately: docker pull python:3.11-slim, then copy the new digest from docker inspect.
FROM python:3.11-slim@sha256:7032841967d07aa3353905945dc186901c89b6b319c61425f4439f677a4a8a34

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PORT=8000

WORKDIR /app

# The database's TLS is verified against this CA bundle (ADR 0029). python:3.11-slim ships it
# (Debian's ca-certificates); fail the build if a new base image ever doesn't.
RUN test -s /etc/ssl/certs/ca-certificates.crt

# Dependencies first, so a code change doesn't reinstall them. Includes the pinned spaCy model wheel.
# Then setuptools and wheel go: nothing runs them, and the base image's copies carry known
# vulnerabilities (trivy, Phase 9A).
COPY requirements.txt .
RUN pip install -r requirements.txt && pip uninstall -y setuptools wheel

# The code stays owned by root: the app user can read it but not change it.
COPY . .
RUN useradd --create-home --uid 10001 app
USER app

EXPOSE 8000

# Migrations run at startup: Render's free plan has no pre-deploy step (ADR 0022). Safe only
# because there is exactly one instance. One uvicorn worker: the rate limits count in-process and
# a second worker would load a second spaCy model (512 MB limit).
# --timeout-graceful-shutdown 5: on SIGTERM uvicorn otherwise waits for every open live stream to
# end. In a deploy Render moves traffic to the new instance, keeps the old one for 60 s, then sends
# SIGTERM and kills it after 30 s; by then only streams are left on the old instance, and 5 s is
# ample for any other request to finish. The streams end, and their dashboards reconnect to the
# new instance and refetch (ADR 0028 amendment). CI's docker job measures the stop.
CMD ["sh", "-c", "alembic upgrade head && exec uvicorn app.main:app --host 0.0.0.0 --port \"$PORT\" --workers 1 --timeout-graceful-shutdown 5"]
