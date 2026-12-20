"""Tests for safe and complete HTTP request diagnostics."""

from __future__ import annotations

import asyncio
import hashlib

import pytest
from aiohttp import web
from aiohttp.test_utils import make_mocked_request

from custom_components.voltoplus.http_server import VoltoPlusHttpServer


def test_http_diagnostics_record_headers_hash_and_redact_secrets() -> None:
    async def exercise() -> None:
        server = VoltoPlusHttpServer(None, None, "127.0.0.1", 8080)
        request = make_mocked_request(
            "GET",
            "/all",
            headers={
                "Authorization": "Bearer request-secret",
                "X-Debug": "visible",
            },
        )

        async def handler(_request):
            return web.Response(
                body=b'{"ok":true}',
                content_type="application/json",
                headers={
                    "X-Trace-Id": "trace-123",
                    "Set-Cookie": "session=response-secret",
                },
            )

        await server._request_logger(request, handler)
        record = server.last_request
        assert record is not None
        assert record["request_headers"]["X-Debug"] == "visible"
        assert "Authorization" not in record["request_headers"]
        assert record["antwort"]["headers"]["X-Trace-Id"] == "trace-123"
        assert "Set-Cookie" not in record["antwort"]["headers"]
        assert record["antwort"]["sha256"] == hashlib.sha256(b'{"ok":true}').hexdigest()
        assert record["antwort"]["http_version"] == "1.1"

    asyncio.run(exercise())


def test_http_diagnostics_still_record_handler_exceptions() -> None:
    async def exercise() -> None:
        server = VoltoPlusHttpServer(None, None, "127.0.0.1", 8080)
        request = make_mocked_request("GET", "/all")

        async def handler(_request):
            raise RuntimeError("handler failed")

        with pytest.raises(RuntimeError, match="handler failed"):
            await server._request_logger(request, handler)

        record = server.last_request
        assert record is not None
        assert record["antwort"]["status"] == 500
        assert record["antwort"]["bytes"] == 0
        assert record["antwort"]["sha256"] == hashlib.sha256(b"").hexdigest()
        assert record["antwort"]["headers"] == {}
        assert record["antwort"]["http_version"] == "1.1"

    asyncio.run(exercise())
