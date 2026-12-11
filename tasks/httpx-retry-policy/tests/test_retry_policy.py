from __future__ import annotations

import datetime
from email.utils import format_datetime

import anyio
import pytest

import httpx


def test_retry_config_defaults_and_validation():
    retry = httpx.Retry()
    assert retry.max_retries == 0
    assert retry.backoff_factor == 0.0
    assert retry.max_backoff == 60.0
    assert retry.retry_on_status == frozenset({429, 500, 502, 503, 504})
    assert "GET" in retry.allowed_methods
    assert "POST" not in retry.allowed_methods
    assert retry.respect_retry_after is True

    custom = httpx.Retry(
        max_retries=3,
        backoff_factor=0.5,
        max_backoff=10.0,
        retry_on_status=[503],
        allowed_methods=["post", "get"],
        respect_retry_after=False,
    )
    assert custom.allowed_methods == frozenset({"POST", "GET"})
    assert custom == httpx.Retry(
        max_retries=3,
        backoff_factor=0.5,
        max_backoff=10.0,
        retry_on_status=(503,),
        allowed_methods=("POST", "GET"),
        respect_retry_after=False,
    )
    assert "Retry(" in repr(custom)

    all_methods = httpx.Retry(max_retries=1, allowed_methods=None)
    assert all_methods.allowed_methods is None

    with pytest.raises(ValueError):
        httpx.Retry(max_retries=-1)
    with pytest.raises(ValueError):
        httpx.Retry(backoff_factor=-0.1)
    with pytest.raises(ValueError):
        httpx.Retry(max_backoff=-1.0)


def test_client_retry_property_and_type_validation():
    client = httpx.Client(retry=2)
    assert client.retry == httpx.Retry(max_retries=2)
    client.retry = None
    assert client.retry is None
    client.retry = 3
    assert client.retry == httpx.Retry(max_retries=3)
    client.close()

    with pytest.raises(TypeError):
        httpx.Client(retry=True)  # type: ignore[arg-type]


def test_sync_retry_on_status_and_exhaustion():
    attempts = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        if attempts < 3:
            return httpx.Response(503, text="unavailable")
        return httpx.Response(200, text="ok")

    transport = httpx.MockTransport(handler)
    with httpx.Client(transport=transport, retry=httpx.Retry(max_retries=2)) as client:
        response = client.get("https://example.com/")
        assert response.status_code == 200
        assert response.text == "ok"
        assert attempts == 3

    attempts = 0
    with httpx.Client(transport=transport, retry=httpx.Retry(max_retries=1)) as client:
        response = client.get("https://example.com/")
        assert response.status_code == 503
        assert attempts == 2


@pytest.mark.anyio
async def test_async_retry_on_status_and_exhaustion():
    attempts = 0

    async def handler(request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        if attempts < 3:
            return httpx.Response(502, text="bad gateway")
        return httpx.Response(200, text="ok")

    transport = httpx.MockTransport(handler)
    async with httpx.AsyncClient(
        transport=transport, retry=httpx.Retry(max_retries=2)
    ) as client:
        response = await client.get("https://example.com/")
        assert response.status_code == 200
        assert response.text == "ok"
        assert attempts == 3

    attempts = 0
    async with httpx.AsyncClient(
        transport=transport, retry=httpx.Retry(max_retries=1)
    ) as client:
        response = await client.get("https://example.com/")
        assert response.status_code == 502
        assert attempts == 2


def test_sync_retry_on_exceptions_and_non_retryable_passthrough():
    attempts = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            raise httpx.ReadTimeout("timed out", request=request)
        if attempts == 2:
            raise httpx.ConnectError("connect failed", request=request)
        return httpx.Response(200, text="recovered")

    transport = httpx.MockTransport(handler)
    with httpx.Client(transport=transport, retry=2) as client:
        response = client.get("https://example.com/")
        assert response.status_code == 200
        assert attempts == 3

    def bad_handler(request: httpx.Request) -> httpx.Response:
        raise ValueError("programming bug")

    with httpx.Client(transport=httpx.MockTransport(bad_handler), retry=3) as client:
        with pytest.raises(ValueError, match="programming bug"):
            client.get("https://example.com/")


@pytest.mark.anyio
async def test_async_retry_on_exceptions():
    attempts = 0

    async def handler(request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        if attempts < 2:
            raise httpx.RemoteProtocolError("reset", request=request)
        return httpx.Response(200, text="ok")

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(handler), retry=2
    ) as client:
        response = await client.get("https://example.com/")
        assert response.status_code == 200
        assert attempts == 2


def test_allowed_methods_and_per_request_override():
    attempts = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        return httpx.Response(503)

    transport = httpx.MockTransport(handler)
    with httpx.Client(transport=transport, retry=3) as client:
        # POST not retried by default
        resp = client.post("https://example.com/", json={"a": 1})
        assert resp.status_code == 503
        assert attempts == 1

        # Override allows POST
        attempts = 0
        resp = client.post(
            "https://example.com/",
            json={"a": 1},
            retry=httpx.Retry(max_retries=2, allowed_methods=None),
        )
        assert resp.status_code == 503
        assert attempts == 3

        # Per-request retry=0 disables client default
        attempts = 0
        resp = client.get("https://example.com/", retry=0)
        assert resp.status_code == 503
        assert attempts == 1


def test_retry_after_and_exponential_backoff_sync(monkeypatch: pytest.MonkeyPatch):
    sleeps: list[float] = []
    monkeypatch.setattr("time.sleep", lambda s: sleeps.append(s))

    future_dt = datetime.datetime.now(datetime.timezone.utc) + datetime.timedelta(
        seconds=5
    )
    responses = [
        httpx.Response(429, headers={"Retry-After": "3"}),
        httpx.Response(503, headers={"Retry-After": format_datetime(future_dt)}),
        httpx.Response(503, headers={"Retry-After": "not-a-valid-date"}),
        httpx.Response(503),
        httpx.Response(200, text="ok"),
    ]

    def handler(request: httpx.Request) -> httpx.Response:
        return responses.pop(0)

    policy = httpx.Retry(max_retries=4, backoff_factor=0.5, max_backoff=4.0)
    with httpx.Client(transport=httpx.MockTransport(handler), retry=policy) as client:
        resp = client.get("https://example.com/")
        assert resp.status_code == 200

    assert len(sleeps) == 4
    assert sleeps[0] == pytest.approx(3.0)
    assert sleeps[1] == pytest.approx(4.0)  # clamped to max_backoff=4.0
    assert sleeps[2] == pytest.approx(2.0)  # fallback exponential attempt 3: 0.5 * 2^2
    assert sleeps[3] == pytest.approx(4.0)  # attempt 4: 0.5 * 2^3 = 4.0


@pytest.mark.anyio
async def test_retry_after_and_exponential_backoff_async(
    monkeypatch: pytest.MonkeyPatch,
):
    sleeps: list[float] = []

    async def fake_sleep(delay: float) -> None:
        sleeps.append(delay)

    monkeypatch.setattr(anyio, "sleep", fake_sleep)

    responses = [
        httpx.Response(429, headers={"Retry-After": "1.5"}),
        httpx.Response(503),
        httpx.Response(200, text="ok"),
    ]

    async def handler(request: httpx.Request) -> httpx.Response:
        return responses.pop(0)

    policy = httpx.Retry(max_retries=3, backoff_factor=0.25, max_backoff=10.0)
    async with httpx.AsyncClient(
        transport=httpx.MockTransport(handler), retry=policy
    ) as client:
        resp = await client.get("https://example.com/")
        assert resp.status_code == 200

    assert sleeps == [pytest.approx(1.5), pytest.approx(0.5)]


def test_intermediate_responses_closed_before_retry_sync():
    closed_ids: list[int] = []

    class TrackingSyncStream(httpx.SyncByteStream):
        def __init__(self, idx: int, data: bytes) -> None:
            self.idx = idx
            self.data = data

        def __iter__(self):
            yield self.data

        def close(self) -> None:
            closed_ids.append(self.idx)

    attempts = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        if attempts < 3:
            return httpx.Response(503, stream=TrackingSyncStream(attempts, b"err"))
        return httpx.Response(200, stream=TrackingSyncStream(attempts, b"ok"))

    with httpx.Client(transport=httpx.MockTransport(handler), retry=2) as client:
        resp = client.get("https://example.com/")
        assert resp.status_code == 200
        assert resp.content == b"ok"

    assert closed_ids == [1, 2, 3]


@pytest.mark.anyio
async def test_intermediate_responses_closed_before_retry_async():
    closed_ids: list[int] = []

    class TrackingAsyncStream(httpx.AsyncByteStream):
        def __init__(self, idx: int, data: bytes) -> None:
            self.idx = idx
            self.data = data

        async def __aiter__(self):
            yield self.data

        async def aclose(self) -> None:
            closed_ids.append(self.idx)

    attempts = 0

    async def handler(request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        if attempts < 2:
            return httpx.Response(503, stream=TrackingAsyncStream(attempts, b"err"))
        return httpx.Response(200, stream=TrackingAsyncStream(attempts, b"ok"))

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(handler), retry=2
    ) as client:
        resp = await client.get("https://example.com/")
        assert resp.status_code == 200
        assert resp.content == b"ok"

    assert closed_ids == [1, 2]


def test_non_replayable_stream_not_retried_sync():
    attempts = 0

    def body_gen():
        yield b"chunk1"
        yield b"chunk2"

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        # Consume request stream
        _ = b"".join(request.stream)
        return httpx.Response(503)

    policy = httpx.Retry(max_retries=3, allowed_methods=None)
    with httpx.Client(transport=httpx.MockTransport(handler), retry=policy) as client:
        resp = client.put("https://example.com/upload", content=body_gen())
        assert resp.status_code == 503
        assert attempts == 1

    # Replayable bytes body IS retried
    attempts = 0
    with httpx.Client(transport=httpx.MockTransport(handler), retry=policy) as client:
        resp = client.put("https://example.com/upload", content=b"replayable")
        assert resp.status_code == 503
        assert attempts == 4


@pytest.mark.anyio
async def test_non_replayable_stream_not_retried_async():
    attempts = 0

    async def body_gen():
        yield b"chunk1"

    async def handler(request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        async for _ in request.stream:
            pass
        return httpx.Response(503)

    policy = httpx.Retry(max_retries=2, allowed_methods=None)
    async with httpx.AsyncClient(
        transport=httpx.MockTransport(handler), retry=policy
    ) as client:
        resp = await client.put("https://example.com/upload", content=body_gen())
        assert resp.status_code == 503
        assert attempts == 1


def test_stream_retries_before_yielding_sync():
    attempts = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            return httpx.Response(503, content=b"retry me")
        return httpx.Response(200, content=b"streamed ok")

    with httpx.Client(transport=httpx.MockTransport(handler), retry=2) as client:
        with client.stream("GET", "https://example.com/") as resp:
            assert resp.status_code == 200
            assert resp.read() == b"streamed ok"
    assert attempts == 2


@pytest.mark.anyio
async def test_stream_retries_before_yielding_async():
    attempts = 0

    async def handler(request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            return httpx.Response(503, content=b"retry me")
        return httpx.Response(200, content=b"streamed ok")

    async with httpx.AsyncClient(
        transport=httpx.MockTransport(handler), retry=2
    ) as client:
        async with client.stream("GET", "https://example.com/") as resp:
            assert resp.status_code == 200
            assert await resp.aread() == b"streamed ok"
    assert attempts == 2


def test_redirect_and_auth_interaction_with_retries():
    calls: list[tuple[str, str | None]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append((request.url.path, request.headers.get("Authorization")))
        if request.url.path == "/start":
            return httpx.Response(302, headers={"Location": "/target"})
        if request.url.path == "/target" and len(calls) == 2:
            return httpx.Response(503)
        return httpx.Response(200, text="done")

    with httpx.Client(
        transport=httpx.MockTransport(handler),
        auth=("user", "pass"),
        follow_redirects=True,
        retry=2,
    ) as client:
        resp = client.get("https://example.com/start")
        assert resp.status_code == 200
        assert resp.text == "done"
        assert len(resp.history) == 1
        assert resp.history[0].status_code == 302
        assert calls[1][1] == calls[2][1]


@pytest.mark.anyio
async def test_async_cancellation_propagates_during_backoff():
    async def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(503)

    policy = httpx.Retry(max_retries=5, backoff_factor=10.0)
    async with httpx.AsyncClient(
        transport=httpx.MockTransport(handler), retry=policy
    ) as client:
        with anyio.move_on_after(0.05) as scope:
            await client.get("https://example.com/")
        assert scope.cancelled_caught
