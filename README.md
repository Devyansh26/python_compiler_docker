# Code Execution Engine — self-hosted, Judge0-style

A self-hosted multi-language code execution API built with **FastAPI + Docker**.
Submit source code, get back `stdout` / `stderr` / `exit_code`. Every submission
runs in a throwaway, network-less, read-only container.

No third-party APIs. No rate limits you don't control.

> **Where this sits relative to Judge0:** the *execution core* is the same idea —
> one locked-down container per submission, per-language images, resource caps.
> What's missing is Judge0's API surface (async tokens, batches, per-submission
> limits, `expected_output` grading, 60+ languages). See
> [What's still missing for a true Judge0 clone](#whats-still-missing-for-a-true-judge0-clone).

---

## Supported languages

| `language` | Image | Base | Compiler / runtime | Memory | Timeout |
|------------|-------|------|--------------------|--------|---------|
| `python` (default) | `python-sandbox:latest` | `python:3.12-slim` | CPython 3.12, runs source inline | 128 MB | 12 s |
| `cpp` | `cpp-sandbox:latest` | `gcc:13.2` | `g++ -std=c++17 -O2` | 512 MB | 25 s |
| `java` | `java-sandbox:latest` | `eclipse-temurin:17-jdk` | `javac` + `java` (JDK 17) | 512 MB | 25 s |

Compiled languages get more memory and wall time because compiling costs both on
top of running. Limits live in `LANGUAGES` in `app/executor.py`.

The Python image also preinstalls numpy, pandas, scikit-learn, scipy, matplotlib,
seaborn and statsmodels.

---

## Architecture

```
Client → POST /execute   {code, stdin, language}
            ↓
         FastAPI (thread pool, 10 workers)   app/main.py
            ↓
         DockerExecutor.run(code, stdin, language)   app/executor.py
            ↓  picks image from LANGUAGES[language]
         docker create + start   ← one throwaway sibling container
            |  network_disabled=True
            |  read_only=True root filesystem
            |  /tmp   tmpfs 32 MB  noexec  mode=1777
            |  /build tmpfs 256 MB exec    mode=1777   (compiled languages only)
            |  mem_limit, cpu_quota=50% of one core
            |  no-new-privileges, UID 1000
            ↓
         code + stdin arrive as base64 env vars
         USER_CODE_B64 / USER_STDIN_B64
            ↓
         python:  command=[python -c <decode+exec>]
         cpp:     image CMD → docker/cpp_runner.sh   (g++ → run)
         java:    image CMD → docker/java_runner.sh  (javac → java)
            ↓
         container.wait(timeout) → collect logs → remove container
            ↓
         JSON result → client
```

**Key design**: the API never runs user code in-process. One container per
request, removed in a `finally` block whatever happens.

---

## Quick Start

### 1. Build the sandbox images (once)

One image per language — build the ones you need:

```bash
docker build -t python-sandbox:latest -f docker/Dockerfile.python docker/
docker build -t cpp-sandbox:latest    -f docker/Dockerfile.cpp    docker/
docker build -t java-sandbox:latest   -f docker/Dockerfile.java   docker/
```

Separate images keep each one small — a Python submission doesn't pull a JDK or
a GCC toolchain. Override a name with the `SANDBOX_IMAGE`, `CPP_SANDBOX_IMAGE` or
`JAVA_SANDBOX_IMAGE` env var.

If you change a `docker/Dockerfile.*`, **rebuild that image** or the old one
keeps being used.

### 2. Start the API

```bash
# Development (requires Docker running)
pip install -r requirements.txt
uvicorn app.main:app --reload --port 8000

# Production
docker compose up --build
```

The API needs the Docker socket to spawn sibling containers — `docker-compose.yml`
mounts `/var/run/docker.sock` for this.

### 3. Run code

```bash
# Python (language defaults to "python")
curl -X POST http://localhost:8000/execute \
  -H "Content-Type: application/json" \
  -d '{"code": "print(\"Hello!\")"}'

# Python with stdin
curl -X POST http://localhost:8000/execute \
  -H "Content-Type: application/json" \
  -d '{"code": "name = input()\nprint(f\"Hi {name}\")", "stdin": "Alice"}'

# C++
curl -X POST http://localhost:8000/execute \
  -H "Content-Type: application/json" \
  -d '{"language": "cpp", "stdin": "Alice", "code": "#include <iostream>\n#include <string>\nint main(){ std::string n; std::getline(std::cin,n); std::cout << \"Hi \" << n << std::endl; }"}'

# Java — the public class may have any name; the runner renames the file to match
curl -X POST http://localhost:8000/execute \
  -H "Content-Type: application/json" \
  -d '{"language": "java", "stdin": "Alice", "code": "import java.util.*;\npublic class Main { public static void main(String[] a){ Scanner s = new Scanner(System.in); System.out.println(\"Hi \" + s.nextLine()); } }"}'
```

---

## Example payloads

**[`examples/payloads.json`](examples/payloads.json)** holds 22 ready-to-use
request bodies — hello-world, stdin echo, two-line stdin arithmetic, compile
errors, runtime errors, infinite-loop timeouts, and a stdlib/ML-stack sample for
each language. Each entry carries its own expected outcome, and
`tests/test_executor.py` runs all of them, so the examples are verified rather
than decorative.

Shape of one entry:

```json
{
  "name": "cpp-compile-error",
  "language": "cpp",
  "description": "g++ diagnostics go to stderr; stdout stays empty.",
  "payload": { "language": "cpp", "code": "int main(){ undeclared_thing(); }" },
  "expect": { "exit_code_nonzero": true, "stdout_empty": true,
              "stderr_contains": "undeclared_thing" }
}
```

Fire any single example at a running API:

```bash
# by name
python - <<'EOF'
import json, urllib.request
ex = {e["name"]: e for e in json.load(open("examples/payloads.json"))["examples"]}
name = "java-named-class"
req = urllib.request.Request("http://localhost:8000/execute",
    data=json.dumps(ex[name]["payload"]).encode(),
    headers={"Content-Type": "application/json"})
print(json.load(urllib.request.urlopen(req)))
EOF
```

### What the output looks like

| Case | `stdout` | `stderr` | `exit_code` |
|------|----------|----------|-------------|
| Success | program output | `""` | `0` |
| Compile error (`cpp`, `java`) | `""` | compiler diagnostics | `1` |
| Syntax error (`python`) | `""` | `SyntaxError` traceback | non-zero |
| Runtime error | output printed before the throw | traceback / stack trace | non-zero |
| Timeout | `""` | `TimeoutError: execution exceeded time limit.` | `124` |
| Infrastructure failure | `""` | `""` | `1`, with `error` populated |

`error` is reserved for *engine* failures (Docker daemon down, image missing). A
program that merely fails reports through `exit_code` and `stderr`, with `error`
empty.

---

## API Reference

### `POST /execute`

| Field | Type | Required | Default | Description |
|-------|------|----------|---------|-------------|
| `code` | string | ✓ | — | Source code. Max 50,000 chars; must not be blank |
| `stdin` | string | | `""` | Text fed to the program's stdin. Max 10,000 chars |
| `language` | string | | `"python"` | `python` \| `cpp` \| `java` |

An unknown `language`, blank `code`, or an over-length field returns **422**.
Exceeding the rate limit returns **429**.

**Response**

```json
{
  "stdout":      "Hello!\n",
  "stderr":      "",
  "exit_code":   0,
  "duration_ms": 843,
  "error":       ""
}
```

`duration_ms` is wall-clock time for the whole container lifecycle — create,
compile, run, collect — not just your program's runtime.

### `GET /health`

```json
{ "status": "ok", "workers": 10 }
```

### `WS /ws/execute` — currently disabled

The route is **commented out** in `app/main.py`. Two notes if you re-enable it:

- It does **not** stream incrementally despite the name. The handler blocks on the
  whole container run, then sends `stdout`/`stderr` as single frames before `done`.
  The frame protocol (`running` / `stdout` / `stderr` / `done` / `error`) exists,
  but output arrives all at once.
- `tests/TestExecuteWebSocket` targets it, so those 2 tests fail (HTTP 403) while
  it stays commented out.

### `GET /platform` and `POST /judge` — the learning-platform extras

These belong to the ML-course layer, not the execution engine. `/platform` serves
lesson and challenge metadata; `/judge` wraps a submission in a pandas/sklearn
test harness and returns a pass/fail verdict. **Both are Python-only** and are not
part of a Judge0-style API — see the table below for dropping them.

---

## Security

| Control | Value |
|---------|-------|
| Network | Disabled (`network_disabled=True`) |
| Root filesystem | Read-only |
| Writable space | `/tmp` tmpfs 32 MB, `noexec` — plus `/build` tmpfs 256 MB, `exec`, for compiled languages only |
| Memory | 128 MB (Python) / 512 MB (C++, Java), swap capped to the same |
| CPU | 50% of one core (`cpu_quota=50000`, `cpu_period=100000`) |
| Timeout | 12 s (Python) / 25 s (C++, Java), then the container is killed → `exit_code: 124` |
| Privileges | `no-new-privileges`, runs as UID 1000 |
| Output cap | 512 KB per stream |
| Input caps | 50,000 chars of code, 10,000 chars of stdin |
| Concurrency | 10 simultaneous containers (`MAX_WORKERS`) |
| Rate limit | 20 req/min (`RATE_LIMIT_RPM`) |

### Two caveats worth knowing

1. **Rate limiting is global, not per-IP.** `execute()` and `judge()` take
   `client_ip: str = "unknown"` as a plain default argument that is never
   populated from the request, so every caller shares one bucket. Wire up a real
   client IP (via FastAPI's `Request`) before relying on per-user limits.
2. **`RateLimiter` is in-memory and per-process** (`app/rate_limiter.py`). It is
   not shared across workers or instances — replace it with Redis for any
   multi-instance deployment.

### Why `mode=1777` is load-bearing

Docker applies its default `1777` mode only to a tmpfs whose mount point does
**not** already exist in the image. `/build` *does* exist in the C++/Java images,
so without an explicit mode the mount lands as `root:root 0755` — and the
image's `chown` is irrelevant, because the tmpfs mounts *over* that directory at
runtime. UID 1000 then can't write its source file, and every compile fails with:

```
/sandbox/cpp_runner.sh: line 10: /build/code.cpp: Permission denied
```

Hence `size=256m,exec,mode=1777`. Full write-up in `CPP_SETUP.md`.

---

## Every file in this repo

### The execution engine — keep all of this

| File | What it does |
|------|--------------|
| `app/main.py` | FastAPI app. Request schemas + validation, thread pool, `POST /execute`, `GET /health`. Also holds the `/judge` + `/platform` extras and the commented-out WebSocket route |
| `app/executor.py` | **The core.** `LanguageSpec`/`LANGUAGES` registry, `DockerExecutor.run()`, container creation with all the sandbox flags, log collection, cleanup |
| `app/rate_limiter.py` | In-memory sliding-window rate limiter |
| `docker/Dockerfile.python` | Python sandbox image (`python:3.12-slim` + the ML stack, UID 1000) |
| `docker/Dockerfile.cpp` | C++ sandbox image (`gcc:13.2`, UID 1000, `/build`) |
| `docker/Dockerfile.java` | Java sandbox image (`eclipse-temurin:17-jdk`, UID 1000, `/build`) |
| `docker/cpp_runner.sh` | C++ entrypoint: decode base64 → `code.cpp` → `g++` → run binary with stdin |
| `docker/java_runner.sh` | Java entrypoint: decode base64 → sniff the public class name → rename file → `javac` → `java` with stdin |
| `Dockerfile` | Image for the **API itself** (`python:3.12-slim` + Docker CLI) |
| `docker-compose.yml` | Runs the API, mounts the Docker socket, sets the three image-name env vars |
| `requirements.txt` | fastapi, uvicorn, docker, pydantic, websockets |
| `tests/test_executor.py` | The suite: REST tests, language-selection tests, and the full `examples/payloads.json` matrix |
| `examples/payloads.json` | 22 verified example request bodies with expected outcomes |
| `.gitignore` | Currently ignores `*env`, `.venv`, `frontend` |

### The ML learning platform — drop all of this for a pure judge

This repo started as "ML Sprint", an interactive course where learners watch
lessons and solve pandas challenges. That layer sits *on top of* the executor and
is irrelevant to a Judge0-style API.

| File | What it does | For a judge? |
|------|--------------|--------------|
| `app/challenges.py` | 208 lines: `Lesson`/`Challenge` dataclasses, the outlier-detection challenge set, and `build_judge_script()` which wraps a submission in a pandas/sklearn harness that runs 3 fixed cases against `load_diabetes` / `fetch_california_housing` and prints a JSON verdict | **Drop** |
| `GET /platform`, `POST /judge` in `app/main.py` | Serve course metadata; grade a pandas challenge | **Drop** |
| `SubmitRequest`, `ChallengeResult`, `PlatformResponse` in `app/main.py` | Schemas for the two endpoints above | **Drop** |
| The ML stack in `docker/Dockerfile.python` | numpy, pandas, scikit-learn, scipy, matplotlib, seaborn, statsmodels — needed only by the challenge harness | **Drop** — most of the 627 MB image is this stack; removing it leaves little more than the `python:3.12-slim` base |
| `frontend/` (whole directory) | React 19 + Vite SPA. A four-screen state machine (`home` → `roadmap` → `topic` → `compiler`) in one component, with lesson videos, a streak counter and a challenge picker. Calls only `/judge`; **never sends a `language` field**, so it is Python-only and has no language selector | **Drop** |
| ↳ `frontend/src/App.jsx` | The entire app — all four screens, plus `PLATFORM_DEFAULT`, a hardcoded copy of the challenge data used as a fallback | |
| ↳ `frontend/src/App.css`, `src/index.css` | Styling | |
| ↳ `frontend/src/main.jsx`, `index.html`, `vite.config.js`, `eslint.config.js`, `package.json`, `package-lock.json` | Vite scaffolding. `vite.config.js` proxies to `localhost:8000` | |
| ↳ `frontend/public/favicon.svg`, `public/icons.svg`, `src/assets/*` | Icons and images | |
| ↳ `frontend/.env.example` | `VITE_API_BASE`, `VITE_YOUTUBE_URL` | |
| ↳ `frontend/README.md`, `frontend/.gitignore` | Vite template leftovers | |

`.gitignore` already lists `frontend`, so you've started down this road. Note
`App.jsx:5` hardcodes `API_BASE = 'http://localhost:8000'` if you do keep it.

### Dead weight — safe to delete now

| File | Why |
|------|-----|
| `docker/runner.py` | **Dead code.** `Dockerfile.python` declares `CMD ["python", "-u", "/sandbox/runner.py"]`, but `executor.py` always passes an explicit `command=[python -c ...]`, which overrides the CMD. The file isn't even `COPY`d into the image, so that CMD would fail if it ever ran. `docker-compose.yml` still bind-mounts it for nothing |
| `uvicorn.log` | A committed log file. Delete and add to `.gitignore` |
| `app/__pycache__/`, `tests/__pycache__/` | Committed bytecode. Add `__pycache__/` to `.gitignore` |

### Documentation

| File | Contents |
|------|----------|
| `README.md` | This file |
| `CPP_SETUP.md` | How the per-language sandboxes work, the two tmpfs traps, the Java wrinkles (UID collision, class-name matching, JVM scratch writes), a pitfall table, and a checklist for adding a fourth language |
| `CLAUDE.md` | Repo guidance for Claude Code |

### Minimal judge: the keep-list

```
app/main.py           (minus /judge, /platform and their schemas)
app/executor.py
app/rate_limiter.py
docker/Dockerfile.python  (minus the ML pip install)
docker/Dockerfile.cpp
docker/Dockerfile.java
docker/cpp_runner.sh
docker/java_runner.sh
Dockerfile
docker-compose.yml
requirements.txt
tests/test_executor.py
examples/payloads.json
```

That's the whole engine — about 300 lines of Python plus three Dockerfiles and
two shell scripts.

---

## What's still missing for a true Judge0 clone

The sandboxing is in decent shape. The API contract and the operational layer are
where the real gaps are:

| Judge0 has | Here | To close the gap |
|------------|------|------------------|
| **Async submissions**: `POST /submissions` → token, `GET /submissions/{token}` → result | Synchronous only; the HTTP request blocks for the whole run | Add a job queue (Redis/RQ, Celery) + a results store, return a token |
| **Batch submissions** (`/submissions/batch`) | One submission per request | Accept an array, fan out across the thread pool |
| **Per-submission limits**: `cpu_time_limit`, `wall_time_limit`, `memory_limit`, `stack_limit`, `max_processes`, `max_file_size` | Fixed per-language constants in `LANGUAGES` | Accept optional overrides, clamp them to a server maximum, pass into `containers.create` |
| **`expected_output` + verdict**: Accepted / Wrong Answer / TLE / Compilation Error / Runtime Error (SIGSEGV, …) | Raw `stdout`/`stderr`/`exit_code`; no comparison, no status enum (the ML `/judge` is challenge-specific) | Add `expected_output`, normalise trailing whitespace, map exit codes and signals onto a status enum |
| **`compile_output` as its own field** | Compiler diagnostics are merged into `stderr` | Have the runner scripts write compile errors to a separate file and return it as its own field |
| **60+ languages**, multiple versions each | 3 | Repeat the `CPP_SETUP.md` pattern; the registry is already per-language |
| **Base64 I/O** (`base64_encoded=true`) for binary-safe payloads | JSON strings only | Accept a flag and decode on the way in |
| **Webhook callbacks** (`callback_url`) | None | POST the result when the job finishes |
| **Auth**: `X-Auth-Token` / `X-Auth-User` | None — wide-open CORS (`allow_origins=["*"]`) | Add API keys and tighten CORS before exposing this |
| **Persistence** (Postgres) + stats | Nothing is stored; results vanish after the response | Add a submissions table |
| **`isolate`** (cgroups/namespaces sandbox purpose-built for judging) | One Docker container per submission | Docker is a reasonable trade-off; isolate is faster per-run but much fussier to operate |
| Distributed rate limiting | In-memory, per-process, and effectively global (see caveats) | Redis-backed limiter keyed on a real client IP |

Container-per-submission also costs ~0.3–4 s of startup+compile per run. Judge0
keeps a worker pool warm; if throughput matters, that's the next thing to fix.

---

## Scaling

Raise `MAX_WORKERS` in `app/main.py` for more concurrent containers, then run
several API instances behind a load balancer (nginx / AWS ALB). All instances can
share one Docker daemon.

Before scaling out, replace the in-memory `RateLimiter` with a Redis-backed one —
it is per-process today, so N instances means N separate buckets.

---

## Running Tests

The suite hits a **live server**; it does not start one for you.

```bash
# 1. Build all three sandbox images (see Quick Start)
# 2. Start the API
uvicorn app.main:app --port 8000

# 3. In another shell
pip install pytest httpx websockets
pytest tests/ -v
```

```bash
# Just the language matrix
pytest tests/test_executor.py::TestExamplePayloads -v

# One language's examples
pytest tests/test_executor.py::TestExamplePayloads -v -k java

# A single test
pytest tests/test_executor.py::TestExecuteREST::test_hello_world -v
```

Expect **2 failures** in `TestExecuteWebSocket` until the `/ws/execute` route in
`app/main.py` is uncommented. Everything else should pass. The timeout cases make
the full run take ~2–3 minutes.
