# Python Code Executor — Production Setup

A self-hosted Python code execution engine built with **FastAPI + Docker**.  
No third-party APIs. No rate limits you don't control.

---

## Architecture

```
User → POST /execute or WS /ws/execute
          ↓
       FastAPI (thread pool, 10 workers)
          ↓
       DockerExecutor.run()
          ↓
       docker run python-sandbox   ← isolated container
          |  network_disabled
          |  mem_limit=128m
          |  cpu_quota=50%
          |  read_only FS
          |  runs as UID 1000
          ↓
       runner.py (inside container)
          ↓
       JSON result → FastAPI → client
```

---

## Quick Start

### 1. Build the sandbox image (once)

```bash
docker build -t python-sandbox:latest -f docker/Dockerfile.sandbox docker/
```

This is the image every code execution runs inside.

### 2. Start the API

```bash
# Development (direct)
pip install -r requirements.txt
uvicorn app.main:app --reload --port 8000

# Production (Docker Compose)
docker compose up --build
```

### 3. Run code

```bash
# Simple execution
curl -X POST http://localhost:8000/execute \
  -H "Content-Type: application/json" \
  -d '{"code": "print(\"Hello!\")"}'

# With stdin input
curl -X POST http://localhost:8000/execute \
  -H "Content-Type: application/json" \
  -d '{"code": "name = input()\nprint(f\"Hi {name}\")", "stdin": "Alice"}'

# Multiple inputs
curl -X POST http://localhost:8000/execute \
  -H "Content-Type: application/json" \
  -d '{"code": "a=int(input())\nb=int(input())\nprint(a+b)", "stdin": "3\n7"}'
```

### 4. WebSocket (real-time streaming)

```javascript
const ws = new WebSocket("ws://localhost:8000/ws/execute");
ws.onopen = () => ws.send(JSON.stringify({
  code: 'print("hello")',
  stdin: ""
}));
ws.onmessage = (e) => {
  const msg = JSON.parse(e.data);
  // msg.type: "running" | "stdout" | "stderr" | "done" | "error"
  if (msg.type === "stdout") console.log(msg.data);
  if (msg.type === "done")   console.log(`Exit ${msg.exit_code} in ${msg.duration_ms}ms`);
};
```

---

## API Reference

### POST /execute

| Field  | Type   | Required | Description                  |
|--------|--------|----------|------------------------------|
| code   | string | ✓        | Python source code            |
| stdin  | string |          | Text fed to `input()` calls   |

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

### WS /ws/execute

**Send** (once after connect):
```json
{ "code": "...", "stdin": "..." }
```

**Receive** (multiple frames):
```json
{ "type": "running" }
{ "type": "stdout",  "data": "Hello!\n" }
{ "type": "stderr",  "data": "" }
{ "type": "done",    "exit_code": 0, "duration_ms": 843 }
```

---

## Security

| Control               | Value                        |
|-----------------------|------------------------------|
| Network               | Disabled (no internet)       |
| Memory                | 128 MB hard cap              |
| CPU                   | 50% of 1 core                |
| Execution timeout     | 10 seconds (inner) + 12s kill|
| Filesystem            | Read-only; /tmp tmpfs 32MB   |
| Syscalls              | `no-new-privileges`          |
| User                  | UID 1000 (non-root)          |
| Output cap            | 512 KB                       |

---

## Scaling

To handle more concurrent users, increase `MAX_WORKERS` in `app/main.py`  
and run multiple API instances behind a load balancer (nginx / AWS ALB).  
All instances share the same Docker daemon.

For full horizontal scaling, add Redis-backed job queue (see architecture diagram).

---

## Running Tests

```bash
# Start the API first, then:
pip install pytest httpx websockets
pytest tests/ -v
```
