"""
tests/test_executor.py
Run with: pytest tests/ -v
Requires the API to be running on localhost:8000
"""

import asyncio
import json

import httpx
import pytest
import websockets


BASE_URL = "http://localhost:8000"
WS_URL   = "ws://localhost:8000"


# ---------------------------------------------------------------------------
# REST tests
# ---------------------------------------------------------------------------


class TestExecuteREST:
    def test_hello_world(self):
        r = httpx.post(f"{BASE_URL}/execute", json={"code": 'print("hello world")'})
        assert r.status_code == 200
        d = r.json()
        assert d["stdout"].strip() == "hello world"
        assert d["exit_code"] == 0

    def test_stdin_input(self):
        code = "name = input()\nprint(f'Hello, {name}!')"
        r = httpx.post(f"{BASE_URL}/execute", json={"code": code, "stdin": "Alice"})
        assert r.status_code == 200
        assert "Hello, Alice!" in r.json()["stdout"]

    def test_multiline_stdin(self):
        code = "a = int(input())\nb = int(input())\nprint(a + b)"
        r = httpx.post(f"{BASE_URL}/execute", json={"code": code, "stdin": "3\n7"})
        assert r.status_code == 200
        assert "10" in r.json()["stdout"]

    def test_syntax_error(self):
        r = httpx.post(f"{BASE_URL}/execute", json={"code": "def foo(:"})
        assert r.status_code == 200
        d = r.json()
        assert d["exit_code"] != 0
        assert "SyntaxError" in d["stderr"]

    def test_runtime_error(self):
        r = httpx.post(f"{BASE_URL}/execute", json={"code": "1/0"})
        assert r.status_code == 200
        d = r.json()
        assert d["exit_code"] != 0
        assert "ZeroDivisionError" in d["stderr"]

    def test_infinite_loop_timeout(self):
        r = httpx.post(
            f"{BASE_URL}/execute",
            json={"code": "while True: pass"},
            timeout=20,
        )
        assert r.status_code == 200
        d = r.json()
        assert d["exit_code"] != 0
        assert "Timeout" in d["stderr"] or d["exit_code"] == 124

    def test_no_network_access(self):
        code = "import urllib.request; urllib.request.urlopen('http://example.com')"
        r = httpx.post(f"{BASE_URL}/execute", json={"code": code}, timeout=20)
        assert r.status_code == 200
        d = r.json()
        assert d["exit_code"] != 0   # should fail — no network

    def test_empty_code_rejected(self):
        r = httpx.post(f"{BASE_URL}/execute", json={"code": "   "})
        assert r.status_code == 422

    def test_duration_reported(self):
        r = httpx.post(f"{BASE_URL}/execute", json={"code": "print(1)"})
        assert r.status_code == 200
        assert r.json()["duration_ms"] > 0

    def test_health(self):
        r = httpx.get(f"{BASE_URL}/health")
        assert r.status_code == 200
        assert r.json()["status"] == "ok"


# ---------------------------------------------------------------------------
# WebSocket tests
# ---------------------------------------------------------------------------


class TestExecuteWebSocket:
    def _run(self, coro):
        return asyncio.get_event_loop().run_until_complete(coro)

    def test_ws_hello(self):
        async def go():
            async with websockets.connect(f"{WS_URL}/ws/execute") as ws:
                await ws.send(json.dumps({"code": 'print("ws works")'}))
                msgs = []
                async for raw in ws:
                    msgs.append(json.loads(raw))
            return msgs

        msgs = self._run(go())
        types = [m["type"] for m in msgs]
        assert "running" in types
        assert "stdout"  in types
        assert "done"    in types
        stdout_msg = next(m for m in msgs if m["type"] == "stdout")
        assert "ws works" in stdout_msg["data"]

    def test_ws_stdin(self):
        async def go():
            async with websockets.connect(f"{WS_URL}/ws/execute") as ws:
                await ws.send(json.dumps({
                    "code":  "x = input()\nprint(x * 3)",
                    "stdin": "ab",
                }))
                msgs = []
                async for raw in ws:
                    msgs.append(json.loads(raw))
            return msgs

        msgs = self._run(go())
        stdout_msg = next((m for m in msgs if m["type"] == "stdout"), None)
        assert stdout_msg is not None
        assert "ababab" in stdout_msg["data"]
