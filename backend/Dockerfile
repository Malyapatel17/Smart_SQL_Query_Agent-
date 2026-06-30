# syntax=docker/dockerfile:1
# ------------------------------------------------------------------------------
# Backend image — FastAPI + LangGraph SQL agent
# Builds a reproducible Python environment that can talk to PostgreSQL, MySQL,
# SQLite, and MSSQL, and serves the API with uvicorn.
# ------------------------------------------------------------------------------

# Small Debian-based image with Python 3.11 (satisfies the project's "3.10+").
FROM python:3.11-slim

# Runtime behaviour for Python inside the container:
#   PYTHONUNBUFFERED      -> stdout/stderr stream out immediately (live logs)
#   PYTHONDONTWRITEBYTECODE -> don't litter the image with .pyc files
#   HF_HOME               -> HuggingFace/sentence-transformers cache location.
#                            Backed by a named volume (see docker-compose.yml)
#                            so the embedding model downloads only once.
ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    HF_HOME=/cache/huggingface

# All subsequent commands run from /app, and our code will live there.
WORKDIR /app

# --- System dependencies for ALL supported database drivers ---------------- #
# build-essential : compilers, in case a wheel needs to build from source
# libpq-dev       : PostgreSQL client lib (psycopg2)
# unixodbc-dev    : ODBC layer that pyodbc binds against
# curl, gnupg     : needed to add Microsoft's apt repository below
# msodbcsql18     : Microsoft ODBC Driver 18 for SQL Server (MSSQL)
# (MySQL is handled by the pure-Python PyMySQL; SQLite is built into Python.)
# Everything is one RUN so it forms a single layer; we clean apt lists at the
# end to keep the image smaller.
RUN apt-get update && apt-get install -y --no-install-recommends \
      build-essential libpq-dev unixodbc-dev curl gnupg \
 && curl -sSL https://packages.microsoft.com/keys/microsoft.asc \
      | gpg --dearmor -o /usr/share/keyrings/microsoft-prod.gpg \
 && curl -sSL https://packages.microsoft.com/config/debian/12/prod.list \
      -o /etc/apt/sources.list.d/mssql-release.list \
 && apt-get update \
 && ACCEPT_EULA=Y apt-get install -y --no-install-recommends msodbcsql18 \
 && apt-get purge -y --auto-remove curl gnupg \
 && rm -rf /var/lib/apt/lists/*

# --- Python dependency layer (changes rarely -> stays cached) --------------- #
# Copy ONLY requirements first so editing source code below doesn't bust this
# slow layer.
COPY requirements.txt .

# Install the CPU-only build of torch from PyTorch's dedicated index FIRST, so
# its special --index-url does not affect the rest of the packages, and so we
# avoid pulling the multi-gigabyte CUDA build we don't need on a CPU host.
RUN pip install --no-cache-dir torch==2.10.0 \
      --index-url https://download.pytorch.org/whl/cpu \
 && pip install --no-cache-dir -r requirements.txt

# --- Application source layer (changes often -> placed last) ---------------- #
COPY backend/ ./backend/

# Document the port the app listens on (informational; publishing is in compose).
EXPOSE 8000

# Start the API. --host 0.0.0.0 is REQUIRED inside containers: binding to
# localhost would only be reachable from within the container itself.
CMD ["uvicorn", "backend.main:app", "--host", "0.0.0.0", "--port", "8000"]
