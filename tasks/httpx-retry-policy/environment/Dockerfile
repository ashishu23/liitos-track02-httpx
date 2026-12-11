FROM python:3.12-slim

RUN apt-get update \
    && apt-get install -y --no-install-recommends git \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

RUN git clone https://github.com/encode/httpx.git /app \
    && git checkout e347fb5e93b91f7cf63a575f595f33db8d90fe20 \
    && rm -rf /app/.git \
    && git init \
    && git config user.email "benchmark@example.com" \
    && git config user.name "Benchmark Base" \
    && git add -A \
    && git commit -m "base"

RUN pip install --no-cache-dir \
    -e ".[brotli,cli,http2,socks,zstd]" \
    pytest==8.4.1 \
    trio==0.31.0 \
    trustme==1.2.1 \
    uvicorn==0.38.0 \
    chardet==5.2.0 \
    "click<8.3"
