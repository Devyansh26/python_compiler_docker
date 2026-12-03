# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## Project Overview

ML Sprint — an interactive ML learning platform where users watch lessons and solve Python coding challenges. The backend executes user-submitted code inside isolated Docker sandbox containers; the frontend is a React SPA.

## Architecture

```
React SPA (Vite)  →  FastAPI (port 8000)  →  DockerExecutor  →  one sandbox container
                      POST /execute             (thread pool)      per request:
                      POST /judge                                    network_disabled
                      GET  /platform                                 read-only FS
                      WS   /ws/execute                               UID 1000
                                                                     cpu=50%

                      language → image (LANGUAGES in app/executor.py):
                        python  → python-sandbox  mem=128m  timeout=12s
                        cpp     → cpp-sandbox     mem=512m  timeout=25s
                        java    → java-sandbox    mem=512m  timeout=25s
```

**Key design**: The API never runs user code in-process. `DockerExecutor.run()` (`app/executor.py`) spawns a sibling Docker container per request using the Docker socket. Code and stdin are passed via base64-encoded environment variables `USER_CODE_B64` / `USER_STDIN_B64`.

**Per-language sandboxes**: `LANGUAGES` in `app/executor.py` maps a language to a `LanguageSpec` (image, memory limit, timeout, whether it needs the `/build` scratch dir). Python runs its source inline via an explicit `command=[python -c ...]`; compiled languages fall through to the image `CMD`, which is a runner script (`docker/cpp_runner.sh`, `docker/java_runner.sh`) that compiles into `/build` then executes. Compile errors are written to stderr so the API reports them separately from program stdout. Adding a language = new Dockerfile + runner script + one `LanguageSpec` entry; `SUPPORTED_LANGUAGES` and the request validator derive from the map. See `CPP_SETUP.md`.

**`/judge` and `/platform` are Python-only** and belong to the ML-course layer, not the execution engine. `run_judge_in_thread()` calls `run_in_thread(script, "")` without a language, so it always uses the Python sandbox. `README.md` lists what to drop to reduce this repo to a pure code-execution API.

**Challenge judging** (`/judge`): `app/challenges.py:build_judge_script()` wraps user code in a judge harness that runs test cases with scikit-learn datasets (`load_diabetes`, `fetch_california_housing`), then prints a JSON verdict on stdout. The API parses that stdout as the result. Each challenge runs 3 fixed cases via `run_case(...)`; `should_keep_shape=True` for Cap challenges (row count must stay constant), `False` for Trim challenges (rows must be removed). The user must define `solve(df, column, ...)` returning a pandas DataFrame with unchanged column order.

**Frontend state machine**: `App.jsx` manages four screens — `home` → `roadmap` → `topic` → `compiler` — all in a single component with `useState`. Challenge/lesson data is fetched from `GET /platform` on mount, with `PLATFORM_DEFAULT` as a fallback.

**Gotchas that contradict the docs/naming**:
- `WS /ws/execute` does **not** stream output incrementally despite the name. `main.py` blocks on the whole container run, then sends `stdout`/`stderr` in single frames before `done`. The frame protocol (`running`/`stdout`/`stderr`/`done`/`error`) exists but output arrives all at once.
- `docker/runner.py` is **dead code**. `Dockerfile.python` declares `CMD ["python", "-u", "/sandbox/runner.py"]`, but `executor.py` always passes an explicit `command=`, which overrides the CMD — and the file is never `COPY`d into the image anyway. `docker-compose.yml` still bind-mounts it for nothing.
- tmpfs mounts **must** carry an explicit `mode=1777`. Docker applies its default 1777 only to a mount point that does *not* already exist in the image; `/build` does exist, so without the mode it lands as `root:root 0755` and UID 1000 cannot write its source file (`/build/code.cpp: Permission denied`). A `chown` in the Dockerfile does not help — the tmpfs mounts over it at runtime.
- Rate limiting is effectively **global, not per-IP**. `execute()` and `judge()` take `client_ip: str = "unknown"` as a plain default arg that is never populated from the request, so every caller shares one bucket. Wire up a real client IP (e.g. via `Request`) before relying on per-user limits.

## Commands

### Backend

```bash
# First-time: build the sandbox images (must rebuild after a Dockerfile.* change)
docker build -t python-sandbox:latest -f docker/Dockerfile.python docker/
docker build -t cpp-sandbox:latest    -f docker/Dockerfile.cpp    docker/
docker build -t java-sandbox:latest   -f docker/Dockerfile.java   docker/

# Dev server (requires Docker running)
pip install -r requirements.txt
uvicorn app.main:app --reload --port 8000

# Production
docker compose up --build
```

### Frontend

```bash
cd frontend
npm install
npm run dev      # Vite dev server, proxies to localhost:8000
npm run build    # Production build
npm run lint     # ESLint
```

### Tests

```bash
# Start the API first — tests hit a live server on localhost:8000, they don't spin one up.
pip install pytest httpx websockets
pytest tests/ -v

# Single test / class
pytest tests/test_executor.py::TestExecuteREST::test_hello_world -v

# The language matrix — every example in examples/payloads.json
pytest tests/test_executor.py::TestExamplePayloads -v
pytest tests/test_executor.py::TestExamplePayloads -v -k java
```

`TestExecuteWebSocket` (2 tests) fails until the `/ws/execute` route in `app/main.py` is uncommented. Expect ~4 minutes for a full run — the timeout cases are deliberate waits.

**Example payloads**: `examples/payloads.json` is the single source of truth for documented request bodies. Each entry carries its own `expect` block, and `TestExamplePayloads` runs all of them, so a new documented example is automatically covered. Add examples there rather than hardcoding them in tests.

## Key Configuration

- `app/main.py`: `MAX_WORKERS=10` (concurrent containers), `RATE_LIMIT_RPM=20`, `MAX_CODE_LENGTH=50_000`
- `app/executor.py`: `LANGUAGES` holds the per-language image/memory/timeout. Image names are overridable via `SANDBOX_IMAGE`, `CPP_SANDBOX_IMAGE`, `JAVA_SANDBOX_IMAGE`. Python: `TIMEOUT_SECONDS=12`, `MEM_LIMIT=128m`; compiled: `COMPILED_TIMEOUT_SECONDS=25`, `COMPILED_MEM_LIMIT=512m`
- `frontend/src/App.jsx:5`: `API_BASE = 'http://localhost:8000'` — hardcoded, change for deployment
- Sandbox package set (numpy, pandas, scikit-learn, scipy, matplotlib, seaborn, statsmodels) is installed in `docker/Dockerfile.python`

## Adding a New Language

1. `docker/Dockerfile.<lang>` — toolchain base image, UID 1000 (guard the `useradd`; some bases already use 1000), create `/build` + `/sandbox`, copy the runner, `CMD` it
2. `docker/<lang>_runner.sh` — decode `USER_CODE_B64` → source file, decode `USER_STDIN_B64` → stdin file, compile with errors to **stderr**, exec the result with stdin redirected
3. `app/executor.py` — add a `LanguageSpec` to `LANGUAGES` with `needs_build_dir=True`
4. `examples/payloads.json` — add examples; `TestExamplePayloads` picks them up automatically
5. Build the image, then test `/execute` with the new `language` value

Full walkthrough and pitfall table: `CPP_SETUP.md`.

## Adding a New Challenge

1. Add a `Challenge(...)` entry to `CHALLENGES` in `app/challenges.py`
2. Add an `elif challenge_id == '...'` block in `build_judge_script()` with the `eval_block` test cases
3. Add matching entry to `PLATFORM_DEFAULT.challenges` and `PLATFORM_DEFAULT.lessons` in `frontend/src/App.jsx`

## Security Notes

Containers run with `network_disabled=True`, read-only filesystem, `/tmp` tmpfs (32 MB, noexec, mode=1777), `no-new-privileges`, and UID 1000. Compiled languages additionally get `/build` (256 MB tmpfs, **exec**, mode=1777) because a binary cannot be executed off a `noexec` mount. The in-memory `RateLimiter` (`app/rate_limiter.py`) is not shared across processes — replace with Redis for multi-instance deployments.