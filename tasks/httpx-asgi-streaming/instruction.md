# Upgrade `ASGITransport` for True Incremental Streaming and Disconnect Lifecycle

## Objective
Upgrade `httpx.ASGITransport` so that ASGI responses stream incrementally as the application produces them, rather than buffering the entire response body until the ASGI application exits. The implementation must preserve full compatibility with both `asyncio` and `trio` backends.

---

## Requirements

### 1. Incremental & Bidirectional Streaming
- `ASGITransport.handle_async_request(request)` must return the `Response` as soon as the ASGI application sends `http.response.start` (without waiting for `more_body=False` or for the ASGI callable to return).
- Iterating the response (e.g., via `async with client.stream(...) as response:` and `response.aiter_bytes()` / `aiter_raw()` / `aiter_lines()`) must yield non-empty `http.response.body` chunks incrementally as the application calls `send(...)`.
- Bidirectional/duplex streaming must work without deadlocking: an ASGI application that interleaves reading request body chunks from `receive()` and sending response body chunks via `send()` must stream incrementally in both directions.
- For `HEAD` requests, response body bytes must be suppressed even if the application sends `http.response.body` messages, while still completing cleanly.
- If the ASGI application returns cleanly after `http.response.start` without explicitly sending `more_body=False`, the response stream must terminate cleanly rather than hanging.

### 2. Early Close, `http.disconnect` & Cancellation Lifecycle
- When the caller closes a streaming response early (for example, breaking out of `async for chunk in response.aiter_bytes()` and exiting `async with client.stream(...)`, or calling `await response.aclose()`), the transport must:
  - Unblock `receive()` with `{"type": "http.disconnect"}`.
  - Cleanly shut down/cancel any background application execution so `aclose()` returns promptly without hanging or leaking tasks.
- When the response completes normally (`more_body=False`), a subsequent `await receive()` must still receive `{"type": "http.disconnect"}` as required by the ASGI specification.
- Cancelling the caller task while waiting for `http.response.start` or while streaming response chunks must cancel/clean up the ASGI application execution and propagate cancellation (`BaseException`).

### 3. Exception Propagation (`raise_app_exceptions`)
- **Pre-start exceptions** (raised before `http.response.start`):
  - `raise_app_exceptions=True`: `handle_async_request` raises the application exception.
  - `raise_app_exceptions=False`: `handle_async_request` returns a `500` `Response`.
- **Mid-stream / post-start exceptions** (raised after `http.response.start`, either while streaming chunks or after `more_body=False`):
  - `raise_app_exceptions=True`: any already-sent chunks may be yielded, and then iterating or closing the response raises the application exception.
  - `raise_app_exceptions=False`: the response stream terminates cleanly without raising.

### 4. Backend & Backward Compatibility
- Must work identically on both `asyncio` and `trio` (`anyio`).
- Must preserve the public signature of `ASGITransport` and pass all existing `httpx` tests.
