# Backend image: the pipeline and the API (same code, different command). Build context: repo root.
FROM python:3.12.16-slim-bookworm@sha256:44cf1793efa7c7a476bb0f2cff81443f4a072c90c1cb127e2924933daa3e8c64

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    SATIM_RAW_DIR=/data/raw \
    SATIM_OUTPUTS_DIR=/data/outputs \
    SATIM_DB_PATH=/data/processed/satim.duckdb \
    SATIM_ACTIONS_DB_PATH=/data/actions/operator_actions.sqlite \
    SATIM_LIVE_DB_PATH=/data/actions/live.sqlite \
    SATIM_CONFIG_DIR=/app/config

# LightGBM (the E9 rejected alternative) needs the OpenMP runtime, absent from the slim image.
RUN apt-get update     && apt-get install -y --no-install-recommends libgomp1=12.2.0-14+deb12u1     && rm -rf /var/lib/apt/lists/*

WORKDIR /app/backend
COPY backend/requirements.txt ./requirements.txt
RUN pip install -r requirements.txt

COPY config /app/config
COPY backend/satim ./satim

# Non-root; the data folders are created writable for it. The PAN secret comes from the
# environment at run time (never baked into the image).
RUN useradd --uid 10001 --no-create-home --shell /usr/sbin/nologin satim \
    && mkdir -p /data/raw /data/outputs /data/processed /data/actions \
    && chown -R satim /data
USER satim

EXPOSE 8000
HEALTHCHECK --interval=10s --timeout=3s --start-period=5s --retries=6 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/api/v1/health', timeout=2)"

# Inside the container the API listens on all interfaces; compose publishes it on 127.0.0.1 only.
CMD ["python", "-m", "uvicorn", "--factory", "satim.api.main:create_app", "--host", "0.0.0.0", "--port", "8000"]
