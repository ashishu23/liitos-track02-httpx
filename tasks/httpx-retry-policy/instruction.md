# Implement Configurable HTTP Retry Policy (`httpx.Retry`)

## Objective
Add a configurable, client-level and per-request HTTP retry policy to `httpx` via a new `httpx.Retry` configuration class, supporting both synchronous (`httpx.Client`) and asynchronous (`httpx.AsyncClient` on both `asyncio` and `trio`) execution.

---

## Requirements

### 1. `httpx.Retry` Configuration Class
Expose `Retry` from `httpx` (i.e., `httpx.Retry` and in `httpx.__all__`) with the following constructor signature and defaults:

```python
class Retry:
    def __init__(
        self,
        max_retries: int = 0,
        *,
        backoff_factor: float = 0.0,
        max_backoff: float = 60.0,
        retry_on_status: Iterable[int] = (429, 500, 502, 503, 504),
        retry_on_exceptions: Iterable[type[Exception]] = (
            ConnectError,
            ConnectTimeout,
            ReadTimeout,
            WriteTimeout,
            PoolTimeout,
            RemoteProtocolError,
        ),
        allowed_methods: Iterable[str] | None = (
            "GET",
            "HEAD",
            "OPTIONS",
            "PUT",
            "DELETE",
            "TRACE",
        ),
        respect_retry_after: bool = True,
    ) -> None:
```

- **Validation:** Raise `ValueError` if `max_retries < 0`, `backoff_factor < 0`, or `max_backoff < 0`.
- **Normalization:**
  - `retry_on_status` -> `frozenset[int]`
  - `retry_on_exceptions` -> `tuple[type[Exception], ...]`
  - `allowed_methods` -> `frozenset[str]` with uppercase method names, or `None` (meaning any HTTP method is eligible for retries).
- Implement value equality (`__eq__`) and a clear `__repr__`.

### 2. Client & Per-Request Integration
- **`Client.__init__` and `AsyncClient.__init__`:**
  - Accept `retry: Retry | int | None = None`.
  - Passing an `int` (excluding `bool`) is equivalent to `Retry(max_retries=retry)`; passing `None` disables retries; passing an invalid type raises `TypeError`.
  - Expose a `retry` property (`Retry | None`) with a setter on both `Client` and `AsyncClient`.
- **Per-request override:**
  - Accept `retry: Retry | int | None | UseClientDefault = USE_CLIENT_DEFAULT` on `request()`, `stream()`, `send()`, and HTTP method helpers (`get`, `options`, `head`, `post`, `put`, `patch`, `delete`) on both `Client` and `AsyncClient`.
  - A per-request `retry` overrides the client-level policy for that request (e.g., `retry=0` or `retry=None` disables retries even if the client has a default `Retry` configured).

### 3. Retry Behavior, Backoff & Edge Cases
1. **Retry Eligibility:**
   - `max_retries=0` performs 1 attempt total and 0 retries.
   - Only retry if the request method is in `allowed_methods` (case-insensitive) or `allowed_methods is None`. By default, `POST` and `PATCH` are NOT retried.
   - Retry when a response's `status_code` is in `retry_on_status`, or when an exception matching `retry_on_exceptions` is raised during transport dispatch.
   - If retries are exhausted, return the final response (for status-code retries) or re-raise the final exception (for exception retries).
2. **Non-Replayable Request Bodies:**
   - Requests with replayable in-memory bodies (such as empty bodies, `bytes`/`str` `content`, `data` mappings, or `json`) are eligible for retries.
   - Requests with non-replayable streaming bodies (such as generators, iterators, or custom `SyncByteStream`/`AsyncByteStream` instances) MUST NOT be retried after dispatch.
3. **Response Resource Cleanup:**
   - Whenever an intermediate retryable response is received and another attempt will be made, that response MUST be closed (`response.close()` in sync, `await response.aclose()` in async) **before** sleeping and retrying.
4. **`Retry-After` & Exponential Backoff:**
   - When `respect_retry_after=True` and the response contains a `Retry-After` header:
     - Numeric seconds (integer or float) are clamped to `[0.0, max_backoff]`.
     - HTTP-date values (RFC 7231 / `email.utils.parsedate_to_datetime`) are converted to seconds relative to current UTC time and clamped to `[0.0, max_backoff]` (past dates clamp to `0.0`).
     - Malformed/unparseable `Retry-After` values MUST NOT raise; fall back to exponential backoff.
   - When `Retry-After` is absent, ignored (`respect_retry_after=False`), or unparseable, compute exponential backoff for 1-indexed retry attempt `k` (`1..max_retries`):
     `delay = min(backoff_factor * (2 ** (k - 1)), max_backoff)`.
   - When `delay > 0`, sleep using `time.sleep(delay)` in sync `Client` and `await anyio.sleep(delay)` in `AsyncClient` (supporting both `asyncio` and `trio`).
5. **`stream()`, Redirects, Auth & Cancellation:**
   - For `client.stream(...)` / `async_client.stream(...)`, retries apply while obtaining the initial response headers (closing intermediate retryable responses before yielding the final `Response` to the caller). Mid-body read errors after yielding are not retried.
   - During redirect chains, failed retry attempts on a hop MUST NOT be appended to `response.history`.
   - When `Auth` is configured, retrying a hop preserves auth behavior cleanly.
   - Async cancellation (`asyncio.CancelledError`, `trio.Cancelled`) and `KeyboardInterrupt`/`SystemExit` MUST NEVER be caught or retried, and any open intermediate response must be closed on cancellation.
6. **Backward Compatibility:**
   - All existing `httpx` behavior and tests must continue to pass unchanged when `retry=None`.
