from __future__ import annotations

import anyio
import pytest

import httpx


@pytest.mark.anyio
async def test_incremental_response_streaming():
    chunk1_received = anyio.Event()

    async def app(scope, receive, send):
        await send(
            {
                "type": "http.response.start",
                "status": 200,
                "headers": [(b"content-type", b"text/plain")],
            }
        )
        await send(
            {"type": "http.response.body", "body": b"part1-", "more_body": True}
        )
        await chunk1_received.wait()
        await send(
            {"type": "http.response.body", "body": b"part2", "more_body": False}
        )

    transport = httpx.ASGITransport(app=app)
    received: list[bytes] = []
    with anyio.fail_after(2.0):
        async with httpx.AsyncClient(transport=transport) as client:
            async with client.stream("GET", "http://example.com/stream") as response:
                assert response.status_code == 200
                async for chunk in response.aiter_bytes():
                    received.append(chunk)
                    if len(received) == 1:
                        chunk1_received.set()

    assert b"".join(received) == b"part1-part2"
    assert len(received) >= 2


@pytest.mark.anyio
async def test_bidirectional_streaming():
    async def duplex_app(scope, receive, send):
        await send(
            {
                "type": "http.response.start",
                "status": 200,
                "headers": [(b"content-type", b"text/plain")],
            }
        )
        while True:
            msg = await receive()
            if msg["type"] == "http.disconnect":
                break
            body = msg.get("body", b"")
            more = msg.get("more_body", False)
            if body:
                await send(
                    {
                        "type": "http.response.body",
                        "body": body.upper(),
                        "more_body": more,
                    }
                )
            elif not more:
                await send(
                    {"type": "http.response.body", "body": b"", "more_body": False}
                )
                break

    first_echo_seen = anyio.Event()

    async def request_stream():
        yield b"hello-"
        await first_echo_seen.wait()
        yield b"world"

    transport = httpx.ASGITransport(app=duplex_app)
    chunks: list[bytes] = []
    with anyio.fail_after(2.0):
        async with httpx.AsyncClient(transport=transport) as client:
            async with client.stream(
                "POST", "http://example.com/duplex", content=request_stream()
            ) as response:
                assert response.status_code == 200
                async for chunk in response.aiter_bytes():
                    chunks.append(chunk)
                    first_echo_seen.set()

    assert b"".join(chunks) == b"HELLO-WORLD"


@pytest.mark.anyio
async def test_early_close_signals_http_disconnect():
    disconnect_seen = anyio.Event()

    async def infinite_or_wait_app(scope, receive, send):
        await send(
            {
                "type": "http.response.start",
                "status": 200,
                "headers": [(b"content-type", b"text/plain")],
            }
        )
        await send(
            {"type": "http.response.body", "body": b"first", "more_body": True}
        )
        while True:
            msg = await receive()
            if msg["type"] == "http.disconnect":
                disconnect_seen.set()
                break

    transport = httpx.ASGITransport(app=infinite_or_wait_app)
    with anyio.fail_after(2.0):
        async with httpx.AsyncClient(transport=transport) as client:
            async with client.stream("GET", "http://example.com/infinite") as response:
                async for chunk in response.aiter_bytes():
                    assert chunk == b"first"
                    break
        assert disconnect_seen.is_set()


@pytest.mark.anyio
async def test_mid_stream_exception_raise_true():
    async def failing_stream_app(scope, receive, send):
        await send(
            {
                "type": "http.response.start",
                "status": 200,
                "headers": [(b"content-type", b"text/plain")],
            }
        )
        await send(
            {"type": "http.response.body", "body": b"partial", "more_body": True}
        )
        raise RuntimeError("mid-stream boom")

    transport = httpx.ASGITransport(app=failing_stream_app, raise_app_exceptions=True)
    received: list[bytes] = []
    with pytest.raises(RuntimeError, match="mid-stream boom"):
        async with httpx.AsyncClient(transport=transport) as client:
            async with client.stream("GET", "http://example.com/fail") as response:
                assert response.status_code == 200
                async for chunk in response.aiter_bytes():
                    received.append(chunk)

    assert b"".join(received) == b"partial"


@pytest.mark.anyio
async def test_mid_stream_exception_raise_false():
    async def failing_stream_app(scope, receive, send):
        await send(
            {
                "type": "http.response.start",
                "status": 200,
                "headers": [(b"content-type", b"text/plain")],
            }
        )
        await send(
            {"type": "http.response.body", "body": b"partial", "more_body": True}
        )
        raise RuntimeError("mid-stream boom")

    transport = httpx.ASGITransport(app=failing_stream_app, raise_app_exceptions=False)
    received: list[bytes] = []
    with anyio.fail_after(2.0):
        async with httpx.AsyncClient(transport=transport) as client:
            async with client.stream("GET", "http://example.com/fail") as response:
                assert response.status_code == 200
                async for chunk in response.aiter_bytes():
                    received.append(chunk)

    assert b"".join(received) == b"partial"


@pytest.mark.anyio
async def test_app_returns_without_more_body_false():
    async def abrupt_return_app(scope, receive, send):
        await send(
            {
                "type": "http.response.start",
                "status": 200,
                "headers": [(b"content-type", b"text/plain")],
            }
        )
        await send(
            {"type": "http.response.body", "body": b"only-chunk", "more_body": True}
        )

    transport = httpx.ASGITransport(app=abrupt_return_app)
    with anyio.fail_after(2.0):
        async with httpx.AsyncClient(transport=transport) as client:
            response = await client.get("http://example.com/abrupt")
            assert response.status_code == 200
            assert response.content == b"only-chunk"


@pytest.mark.anyio
async def test_head_request_suppresses_body():
    async def streaming_app(scope, receive, send):
        await send(
            {
                "type": "http.response.start",
                "status": 200,
                "headers": [(b"content-type", b"text/plain")],
            }
        )
        await send(
            {"type": "http.response.body", "body": b"secret-body", "more_body": False}
        )

    transport = httpx.ASGITransport(app=streaming_app)
    with anyio.fail_after(2.0):
        async with httpx.AsyncClient(transport=transport) as client:
            response = await client.head("http://example.com/head")
            assert response.status_code == 200
            assert response.content == b""


@pytest.mark.anyio
async def test_caller_cancellation_cleans_up_app():
    app_cancelled_or_exited = anyio.Event()

    async def slow_streaming_app(scope, receive, send):
        try:
            await send(
                {
                    "type": "http.response.start",
                    "status": 200,
                    "headers": [(b"content-type", b"text/plain")],
                }
            )
            await send(
                {"type": "http.response.body", "body": b"chunk1", "more_body": True}
            )
            await anyio.sleep(10.0)
        finally:
            app_cancelled_or_exited.set()

    transport = httpx.ASGITransport(app=slow_streaming_app)
    async with httpx.AsyncClient(transport=transport) as client:
        with anyio.move_on_after(0.05) as scope:
            async with client.stream("GET", "http://example.com/slow") as response:
                async for _ in response.aiter_bytes():
                    pass
        assert scope.cancelled_caught

    assert app_cancelled_or_exited.is_set()
