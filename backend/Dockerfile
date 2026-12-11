# The API image for Render (ADR 0022). Build from backend/: docker build -t samarthansathi-api .
# One stage: every dependency installs from a wheel, so there is no compiler to leave behind.
FROM python:3.11-slim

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
COPY requirements.txt .
RUN pip install -r requirements.txt

# The code stays owned by root: the app user can read it but not change it.
COPY . .
RUN useradd --create-home --uid 10001 app
USER app

EXPOSE 8000

# Migrations run at startup: Render's free plan has no pre-deploy step (ADR 0022). Safe only
# because there is exactly one instance. One uvicorn worker: the rate limits count in-process and
# a second worker would load a second spaCy model (512 MB limit).
CMD ["sh", "-c", "alembic upgrade head && exec uvicorn app.main:app --host 0.0.0.0 --port \"$PORT\" --workers 1"]
