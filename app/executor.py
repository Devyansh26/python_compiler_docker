"""
executor.py — spins up a Docker sandbox and runs Python code inside it.
"""

import base64
import json
import os
import time
from dataclasses import dataclass

import docker
from docker.errors import DockerException, ImageNotFound

SANDBOX_IMAGE = os.getenv("SANDBOX_IMAGE", "python-sandbox:latest")
TIMEOUT_SECONDS = 12
MEM_LIMIT = "128m"
CPU_QUOTA = 50_000
CPU_PERIOD = 100_000
MAX_OUTPUT_BYTES = 512 * 1024


@dataclass
class ExecutionResult:
    stdout: str = ""
    stderr: str = ""
    exit_code: int = 0
    duration_ms: int = 0
    error: str = ""


class DockerExecutor:
    def __init__(self):
        try:
            self.client = docker.from_env()
        except DockerException as e:
            raise RuntimeError(
                "Cannot connect to Docker daemon. Is Docker running?"
            ) from e

    def run(self, code: str, stdin_input: str = "") -> ExecutionResult:
        start = time.monotonic()
        container = None
        try:
            container = self._create_container(code, stdin_input)
            container.start()

            try:
                status = container.wait(timeout=TIMEOUT_SECONDS)
                exit_code = status.get("StatusCode", -1)
            except Exception:
                try:
                    container.kill()
                except Exception:
                    pass
                return ExecutionResult(
                    stderr="TimeoutError: execution exceeded time limit.",
                    exit_code=124,
                    duration_ms=max(1, int((time.monotonic() - start) * 1000)),
                )

            if exit_code == 0:
                duration_ms = max(1, int((time.monotonic() - start) * 1000))
            else:
                duration_ms = max(1, int((time.monotonic() - start) * 1000))

            stdout = container.logs(stdout=True, stderr=False).decode("utf-8", errors="replace")
            stderr = container.logs(stdout=False, stderr=True).decode("utf-8", errors="replace")
            if len(stdout) > MAX_OUTPUT_BYTES:
                stdout = stdout[:MAX_OUTPUT_BYTES]
            if len(stderr) > MAX_OUTPUT_BYTES:
                stderr = stderr[:MAX_OUTPUT_BYTES]

            return ExecutionResult(
                stdout=stdout,
                stderr=stderr,
                exit_code=exit_code,
                duration_ms=duration_ms,
            )

        except Exception as e:
            if container:
                try:
                    container.remove(force=True)
                except Exception:
                    pass
                container = None
            return ExecutionResult(
                error=f"Unexpected error: {e}",
                exit_code=1,
                duration_ms=max(1, int((time.monotonic() - start) * 1000)),
            )

        finally:
            if container:
                try:
                    container.remove(force=True)
                except:
                    pass


    def _create_container(self, code: str, stdin_input: str):
        code_b64 = base64.b64encode(code.encode("utf-8")).decode("ascii")
        stdin_b64 = base64.b64encode(stdin_input.encode("utf-8")).decode("ascii")

        return self.client.containers.create(
            image=SANDBOX_IMAGE,
            command=[
                "python",
                "-u",
                "-c",
                (
                    "import base64, io, os, sys; "
                    "code = base64.b64decode(os.environ['USER_CODE_B64']).decode('utf-8'); "
                    "user_input = base64.b64decode(os.environ.get('USER_STDIN_B64', '')).decode('utf-8'); "
                    "sys.stdin = io.StringIO(user_input); "
                    "globals_dict = {'__name__': '__main__'}; "
                    "exec(compile(code, '<user_code>', 'exec'), globals_dict, globals_dict)"
                ),
            ],
            network_disabled=True,
            mem_limit=MEM_LIMIT,
            memswap_limit=MEM_LIMIT,
            cpu_quota=CPU_QUOTA,
            cpu_period=CPU_PERIOD,
            read_only=True,
            tmpfs={"/tmp": "size=32m,noexec"},
            security_opt=["no-new-privileges"],
            user="1000",
            environment={
                "PYTHONDONTWRITEBYTECODE": "1",
                "PYTHONUNBUFFERED": "1",
                "USER_CODE_B64": code_b64,
                "USER_STDIN_B64": stdin_b64,
            },
            detach=True
        )
