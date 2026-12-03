"""
executor.py — spins up a Docker sandbox and runs user code inside it.

One sandbox image per language (see docker/Dockerfile.*). Interpreted languages
run the source directly; compiled languages (C++, Java) use the image CMD, which
is a runner script that compiles into /build and then executes.
"""

import base64
import json
import os
import time
from dataclasses import dataclass

import docker
from docker.errors import DockerException, ImageNotFound

SANDBOX_IMAGE = os.getenv("SANDBOX_IMAGE", "python-sandbox:latest")
CPP_SANDBOX_IMAGE = os.getenv("CPP_SANDBOX_IMAGE", "cpp-sandbox:latest")
JAVA_SANDBOX_IMAGE = os.getenv("JAVA_SANDBOX_IMAGE", "java-sandbox:latest")

TIMEOUT_SECONDS = 12
MEM_LIMIT = "128m"
CPU_QUOTA = 50_000
CPU_PERIOD = 100_000
MAX_OUTPUT_BYTES = 512 * 1024

# Compiling costs memory and wall time on top of running, so g++/javac get more
# of both than CPython needs.
COMPILED_MEM_LIMIT = "512m"
COMPILED_TIMEOUT_SECONDS = 25

# Scratch tmpfs sizes. /tmp is noexec everywhere; /build is exec-allowed because
# a compiled binary cannot be executed off a noexec mount.
TMP_TMPFS = "size=32m,noexec,mode=1777"
BUILD_TMPFS = "size=256m,exec,mode=1777"


@dataclass(frozen=True)
class LanguageSpec:
    image: str
    mem_limit: str = MEM_LIMIT
    timeout: int = TIMEOUT_SECONDS
    # Compiled languages need a writable, exec-allowed scratch dir at /build
    # for the source file and the compiler output.
    needs_build_dir: bool = False


LANGUAGES = {
    "python": LanguageSpec(image=SANDBOX_IMAGE),
    "cpp": LanguageSpec(
        image=CPP_SANDBOX_IMAGE,
        mem_limit=COMPILED_MEM_LIMIT,
        timeout=COMPILED_TIMEOUT_SECONDS,
        needs_build_dir=True,
    ),
    "java": LanguageSpec(
        image=JAVA_SANDBOX_IMAGE,
        mem_limit=COMPILED_MEM_LIMIT,
        timeout=COMPILED_TIMEOUT_SECONDS,
        needs_build_dir=True,
    ),
}
SUPPORTED_LANGUAGES = list(LANGUAGES.keys())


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

    def run(self, code: str, stdin_input: str = "", language: str = "python") -> ExecutionResult:
        spec = LANGUAGES.get(language)
        if spec is None:
            return ExecutionResult(
                error=f"Unsupported language: {language}. Supported: {SUPPORTED_LANGUAGES}",
                exit_code=1,
            )
        start = time.monotonic()
        container = None
        try:
            container = self._create_container(code, stdin_input, language)
            container.start()

            try:
                status = container.wait(timeout=spec.timeout)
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


    def _create_container(self, code: str, stdin_input: str, language: str = "python"):
        code_b64 = base64.b64encode(code.encode("utf-8")).decode("ascii")
        stdin_b64 = base64.b64encode(stdin_input.encode("utf-8")).decode("ascii")

        spec = LANGUAGES[language]

        # Python: run source inline via `python -c`. Compiled languages: use the
        # image CMD (cpp_runner.sh / java_runner.sh), which reads
        # USER_CODE_B64 / USER_STDIN_B64 from the environment.
        if language == "python":
            command = [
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
            ]
        else:
            command = None

        # mode=1777 is load-bearing, not cosmetic: Docker only applies a default
        # 1777 mode to a tmpfs whose mount point does *not* already exist in the
        # image. /tmp and /build do exist in the sandbox images, so without an
        # explicit mode the mount lands as root:root 0755 and the sandbox user
        # (UID 1000) gets "Permission denied" writing the source file.
        tmpfs = {"/tmp": TMP_TMPFS}
        if spec.needs_build_dir:
            tmpfs["/build"] = BUILD_TMPFS

        return self.client.containers.create(
            image=spec.image,
            command=command,
            network_disabled=True,
            mem_limit=spec.mem_limit,
            memswap_limit=spec.mem_limit,
            cpu_quota=CPU_QUOTA,
            cpu_period=CPU_PERIOD,
            read_only=True,
            tmpfs=tmpfs,
            security_opt=["no-new-privileges"],
            user="1000",
            environment={
                "USER_CODE_B64": code_b64,
                "USER_STDIN_B64": stdin_b64,
            },
            detach=True
        )
