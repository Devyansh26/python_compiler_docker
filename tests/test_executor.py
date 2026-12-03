"""
tests/test_executor.py
Run with: pytest tests/ -v
Requires the API to be running on localhost:8000

The language matrix at the bottom is driven by examples/payloads.json, which is
the same set of example request bodies documented in README.md — so the docs and
the tests cannot drift apart.
"""

import asyncio
import json
from pathlib import Path

import httpx
import pytest
import websockets


BASE_URL = "http://localhost:8000"
WS_URL   = "ws://localhost:8000"

# Compiled languages get a 25s sandbox timeout, so the HTTP client has to wait
# longer than that before giving up.
HTTP_TIMEOUT = 90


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


# ---------------------------------------------------------------------------
# Language selection
# ---------------------------------------------------------------------------


SUPPORTED = ["python", "cpp", "java"]


class TestLanguageSelection:
    def test_python_is_the_default(self):
        """Omitting `language` keeps the original Python-only behaviour."""
        r = httpx.post(f"{BASE_URL}/execute", json={"code": 'print("default")'})
        assert r.status_code == 200
        assert r.json()["stdout"].strip() == "default"

    def test_unsupported_language_rejected(self):
        r = httpx.post(
            f"{BASE_URL}/execute",
            json={"code": "print(1)", "language": "rust"},
        )
        assert r.status_code == 422
        assert "Unsupported language" in r.text

    @pytest.mark.parametrize("language", SUPPORTED)
    def test_language_is_accepted(self, language):
        """Every advertised language must at least have a working image."""
        payload = {"python": 'print(1)',
                   "cpp": '#include <iostream>\nint main(){ std::cout << 1; }',
                   "java": 'public class Main { public static void main(String[] a){ '
                           'System.out.print(1); } }'}[language]
        r = httpx.post(
            f"{BASE_URL}/execute",
            json={"code": payload, "language": language},
            timeout=HTTP_TIMEOUT,
        )
        assert r.status_code == 200
        d = r.json()
        assert d["error"] == "", f"{language}: {d['error']}"
        assert d["exit_code"] == 0, f"{language}: {d['stderr']}"
        assert d["stdout"].strip() == "1"

    @pytest.mark.parametrize("language", SUPPORTED)
    def test_empty_code_rejected(self, language):
        r = httpx.post(
            f"{BASE_URL}/execute",
            json={"code": "   ", "language": language},
        )
        assert r.status_code == 422

    @pytest.mark.parametrize("language", SUPPORTED)
    def test_duration_reported(self, language):
        payload = {"python": 'print(1)',
                   "cpp": 'int main(){}',
                   "java": 'public class Main { public static void main(String[] a){} }'}[language]
        r = httpx.post(
            f"{BASE_URL}/execute",
            json={"code": payload, "language": language},
            timeout=HTTP_TIMEOUT,
        )
        assert r.status_code == 200
        assert r.json()["duration_ms"] > 0


# ---------------------------------------------------------------------------
# Example payload matrix — every entry in examples/payloads.json
# ---------------------------------------------------------------------------


PAYLOADS_FILE = Path(__file__).resolve().parent.parent / "examples" / "payloads.json"


def load_examples():
    with open(PAYLOADS_FILE, encoding="utf-8") as fh:
        return json.load(fh)["examples"]


EXAMPLES = load_examples()


class TestExamplePayloads:
    """Runs each documented example and checks its declared expectations.

    Keeping the assertions in the JSON means a new documented example is
    automatically covered by a test.
    """

    def test_every_language_has_examples(self):
        langs = {e["language"] for e in EXAMPLES}
        assert langs == set(SUPPORTED), f"missing examples for {set(SUPPORTED) - langs}"

    @pytest.mark.parametrize("example", EXAMPLES, ids=[e["name"] for e in EXAMPLES])
    def test_example(self, example):
        r = httpx.post(
            f"{BASE_URL}/execute",
            json=example["payload"],
            timeout=HTTP_TIMEOUT,
        )
        assert r.status_code == 200, r.text
        d = r.json()
        exp = example["expect"]
        ctx = f"{example['name']}: exit={d['exit_code']} stdout={d['stdout']!r} stderr={d['stderr']!r}"

        # `error` is for executor-level failures (missing image, dead daemon) and
        # should always be empty — a failing *program* reports via exit_code.
        assert d["error"] == "", ctx

        if "exit_code" in exp:
            assert d["exit_code"] == exp["exit_code"], ctx
        if exp.get("exit_code_nonzero"):
            assert d["exit_code"] != 0, ctx
        if "stdout_contains" in exp:
            assert exp["stdout_contains"] in d["stdout"], ctx
        if "stderr_contains" in exp:
            assert exp["stderr_contains"] in d["stderr"], ctx
        if exp.get("stdout_empty"):
            assert d["stdout"] == "", ctx
        if exp.get("stderr_empty"):
            assert d["stderr"] == "", ctx

        # Regression guard: the C++/Java sandboxes used to fail with
        # "/build/code.cpp: Permission denied" because the /build tmpfs was
        # mounted root:root 0755. Never let that come back silently.
        assert "Permission denied" not in d["stderr"], ctx
