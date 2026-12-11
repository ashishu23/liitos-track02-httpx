# Task 2: `httpx-asgi-streaming`

- **Repository:** `https://github.com/encode/httpx`
- **Base Commit:** `e347fb5e93b91f7cf63a575f595f33db8d90fe20`
- **License:** BSD-3-Clause

## Overview
Upgrades `httpx.ASGITransport` to support true incremental response streaming, bidirectional request/response streaming, early disconnect signaling (`http.disconnect`), `HEAD` body suppression, and pre-start/mid-stream exception & cancellation lifecycle across both `asyncio` and `trio`.

## Verification
- Baseline: `tests/test_asgi_streaming.py` fails on the untouched base commit while `tests/` passes.
- Oracle: `solution/solve.sh` applies `solution/reference.patch` and passes both `tests/test_asgi_streaming.py` and the full non-network `httpx` test suite.
