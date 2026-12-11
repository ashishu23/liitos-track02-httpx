# Task 1: `httpx-retry-policy`

- **Repository:** `https://github.com/encode/httpx`
- **Base Commit:** `e347fb5e93b91f7cf63a575f595f33db8d90fe20`
- **License:** BSD-3-Clause

## Overview
Adds a configurable `httpx.Retry` policy to `Client` and `AsyncClient` with sync/async parity (`asyncio` and `trio`), `Retry-After` (seconds and HTTP-date) and exponential backoff, intermediate response cleanup, non-replayable stream protection, `stream()` retry-before-yield, redirect/auth interaction, and cancellation safety.

## Verification
- Baseline: `tests/test_retry_policy.py` fails on the untouched base commit while `tests/` passes.
- Oracle: `solution/solve.sh` applies `solution/reference.patch` and passes both `tests/test_retry_policy.py` and the full non-network `httpx` test suite.
