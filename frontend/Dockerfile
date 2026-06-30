# syntax=docker/dockerfile:1
# ------------------------------------------------------------------------------
# Frontend image — Next.js 16 chat UI
# Multi-stage: install deps -> build -> tiny runtime that serves the standalone
# output. Build context is the REPO ROOT (see docker-compose.yml), so paths are
# prefixed with "frontend/".
# ------------------------------------------------------------------------------

# ---- Stage 1: deps -----------------------------------------------------------
# Installs node_modules exactly as locked. This stage is reused as the dev
# target (it contains devDependencies needed by `next dev`).
FROM node:20-slim AS deps
WORKDIR /app
COPY frontend/package.json frontend/package-lock.json ./
# npm ci = clean, reproducible install straight from the lockfile.
# Retry config: registry connections can drop (ECONNRESET) on flaky/proxied
# networks — make npm wait longer and retry instead of failing on first reset.
RUN npm config set fetch-retries 5 \
 && npm config set fetch-retry-mintimeout 20000 \
 && npm config set fetch-retry-maxtimeout 120000 \
 && npm config set fetch-timeout 600000 \
 && npm ci

# ---- Stage 2: build ----------------------------------------------------------
FROM node:20-slim AS build
WORKDIR /app
# Reuse the already-installed modules from the deps stage.
COPY --from=deps /app/node_modules ./node_modules
# Bring in the rest of the frontend source.
COPY frontend/ ./
# IMPORTANT: anything prefixed NEXT_PUBLIC_ is compiled INTO the browser bundle
# at build time. The browser runs on the user's host (not the Docker network),
# so this must be the host-published backend URL, NOT the compose service name.
ARG NEXT_PUBLIC_API_URL=http://localhost:8000
ENV NEXT_PUBLIC_API_URL=$NEXT_PUBLIC_API_URL
# Produces .next/standalone (because next.config.ts sets output: "standalone").
RUN npm run build

# ---- Stage 3: runtime --------------------------------------------------------
# Minimal image: no full node_modules, just the traced standalone server.
FROM node:20-slim AS runtime
WORKDIR /app
ENV NODE_ENV=production \
    HOSTNAME=0.0.0.0 \
    PORT=3000
# The standalone folder contains a minimal server.js plus only the node_modules
# files actually used. static/ and public/ are copied separately because the
# standalone tracer intentionally omits them.
COPY --from=build /app/.next/standalone ./
COPY --from=build /app/.next/static ./.next/static
COPY --from=build /app/public ./public
EXPOSE 3000
# HOSTNAME=0.0.0.0 (set above) makes server.js listen on all interfaces so the
# published port is reachable from the host.
CMD ["node", "server.js"]
