# ── Base ─────────────────────────────────────────────────────────────────────
# python:3.12-slim keeps the image small while matching the project's runtime.
FROM python:3.12-slim

# ── System libraries ──────────────────────────────────────────────────────────
# build-essential  → C extensions (numpy, etc.)
# libsndfile1      → audio file I/O (resampy / soundfile)
# libgomp1         → OpenMP runtime required by PyTorch CPU kernels
# curl + git       → uv installer + some pip install --editable scenarios
RUN apt-get update && apt-get install -y --no-install-recommends \
        build-essential \
        curl \
        git \
        libsndfile1 \
        libgomp1 \
    && rm -rf /var/lib/apt/lists/*

# ── uv ───────────────────────────────────────────────────────────────────────
# Copy the uv binary directly from Astral's official image — no curl/shell
# installer needed, keeps the layer cache clean and the binary pinned.
COPY --from=ghcr.io/astral-sh/uv:latest /uv /usr/local/bin/uv

# ── Working directory ─────────────────────────────────────────────────────────
WORKDIR /app

# ── PyTorch (CPU-only) ────────────────────────────────────────────────────────
# Install torch/torchaudio from the CPU wheel index BEFORE the rest of the
# project dependencies.  Without this, pip resolves torch from PyPI and pulls
# in the CUDA build (~2 GB).  The CPU build is ~250 MB and is all we need for
# Silero VAD inference in a server container.
RUN uv pip install --system --no-cache \
        torch \
        torchaudio \
        --index-url https://download.pytorch.org/whl/cpu

# ── Project dependencies ──────────────────────────────────────────────────────
# Copy only the dependency manifest first so Docker can cache this layer
# independently of source-code changes.
COPY pyproject.toml ./

# Install everything declared in pyproject.toml (torch is already satisfied
# above so the CPU build is not replaced).  --no-build-isolation lets uv reuse
# the already-installed build backends (hatchling, etc.).
RUN uv pip install --system --no-cache -e . --no-build-isolation

# ── Application source ────────────────────────────────────────────────────────
# Copy after dependency install so code changes don't bust the dep cache.
COPY . .

# ── Runtime config ────────────────────────────────────────────────────────────
# All secrets are injected at runtime via environment variables or a bind-mounted
# .env file — never baked into the image.
# Required env vars:
#   DEEPGRAM_API_KEY
#   CARTESIA_API_KEY
#   CARTESIA_VOICE_ID
#   GROQ_API_KEY
EXPOSE 8000

# Run as the default Python user (root inside the container is fine for local
# testing; add a non-root USER directive for production hardening).
CMD ["uvicorn", "voice_agent.main:app", "--host", "0.0.0.0", "--port", "8000"]
