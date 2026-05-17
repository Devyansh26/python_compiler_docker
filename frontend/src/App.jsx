import { useState, useRef, useEffect, useCallback } from "react";

const API_BASE = "http://localhost:8000";

const SAMPLE_SNIPPETS = [
  { label: "Hello World", code: `print("Hello, World!")`, stdin: "" },
  {
    label: "User Input",
    code: `name = input("Enter your name: ")\nage  = input("Enter your age: ")\nprint(f"Hi {name}! You are {age} years old.")`,
    stdin: "Alice\n25",
  },
  {
    label: "FizzBuzz",
    code: `for i in range(1, 21):\n    if i % 15 == 0:\n        print("FizzBuzz")\n    elif i % 3 == 0:\n        print("Fizz")\n    elif i % 5 == 0:\n        print("Buzz")\n    else:\n        print(i)`,
    stdin: "",
  },
  {
    label: "Fibonacci",
    code: `n = int(input())\na, b = 0, 1\nfor _ in range(n):\n    print(a, end=" ")\n    a, b = b, a + b`,
    stdin: "10",
  },
  {
    label: "List ops",
    code: `nums = list(map(int, input().split()))\nprint("Sum    :", sum(nums))\nprint("Max    :", max(nums))\nprint("Min    :", min(nums))\nprint("Sorted :", sorted(nums))`,
    stdin: "5 3 8 1 9 2 7",
  },
];

const MONO = { fontFamily: "'JetBrains Mono', 'Fira Code', monospace" };

function LineNumbers({ code }) {
  const count = (code.match(/\n/g) || []).length + 1;
  return (
    <div style={{ ...MONO, width: 44, minHeight: "100%", padding: "14px 12px 14px 0", textAlign: "right", color: "#3d4a5c", fontSize: 13, lineHeight: "1.65", userSelect: "none", borderRight: "1px solid #1a2030", flexShrink: 0 }}>
      {Array.from({ length: count }, (_, i) => <div key={i}>{i + 1}</div>)}
    </div>
  );
}

function StatusDot({ status }) {
  const map = { idle: "#3d4a5c", running: "#f6ad55", success: "#68d391", error: "#fc8181" };
  return <span style={{ display: "inline-block", width: 8, height: 8, borderRadius: "50%", background: map[status] || map.idle, boxShadow: status === "running" ? `0 0 8px ${map.running}` : "none", transition: "all 0.3s" }} />;
}

function Spinner() {
  return <div style={{ width: 13, height: 13, flexShrink: 0, border: "2px solid #2d3748", borderTop: "2px solid #f6ad55", borderRadius: "50%", animation: "spin 0.7s linear infinite" }} />;
}

function TabBar({ tabs, active, onSelect, onAdd, onRemove }) {
  return (
    <div style={{ display: "flex", alignItems: "center", gap: 2, padding: "8px 16px 0", borderBottom: "1px solid #1a2030", overflowX: "auto" }}>
      {tabs.map(tab => (
        <div key={tab.id} onClick={() => onSelect(tab.id)} style={{ display: "flex", alignItems: "center", gap: 8, padding: "6px 14px", borderRadius: "6px 6px 0 0", cursor: "pointer", fontSize: 12, ...MONO, color: active === tab.id ? "#e2e8f0" : "#4a5568", background: active === tab.id ? "#1a2030" : "transparent", border: active === tab.id ? "1px solid #2d3748" : "1px solid transparent", borderBottom: active === tab.id ? "1px solid #1a2030" : "1px solid transparent", marginBottom: active === tab.id ? -1 : 0, transition: "all 0.15s", whiteSpace: "nowrap", userSelect: "none" }}>
          <StatusDot status={tab.status} />
          <span>{tab.name}</span>
          {tabs.length > 1 && <span onClick={e => { e.stopPropagation(); onRemove(tab.id); }} style={{ marginLeft: 4, color: "#4a5568", fontSize: 14, cursor: "pointer", padding: "0 2px" }} onMouseEnter={e => e.target.style.color = "#fc8181"} onMouseLeave={e => e.target.style.color = "#4a5568"}>×</span>}
        </div>
      ))}
      <button onClick={onAdd} style={{ background: "none", border: "none", color: "#4a5568", cursor: "pointer", fontSize: 18, padding: "4px 8px" }} onMouseEnter={e => e.target.style.color = "#a0aec0"} onMouseLeave={e => e.target.style.color = "#4a5568"}>+</button>
    </div>
  );
}

function OutputPanel({ result, status, rawResponse }) {
  const [showDebug, setShowDebug] = useState(false);
  return (
    <div style={{ flex: 1, display: "flex", flexDirection: "column", overflow: "hidden", background: "#080d14" }}>
      <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", padding: "10px 16px", borderBottom: "1px solid #1a2030", flexShrink: 0 }}>
        <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
          <StatusDot status={status} />
          <span style={{ fontSize: 11, color: "#4a5568", ...MONO, letterSpacing: "0.08em", textTransform: "uppercase" }}>
            {status === "running" ? "Executing…" : status === "idle" ? "Output" : status === "success" ? "Success" : "Error"}
          </span>
        </div>
        <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
          {result && <span style={{ fontSize: 11, color: "#4a5568", ...MONO }}>{result.duration_ms}ms · exit {result.exit_code}</span>}
          {rawResponse && (
            <button onClick={() => setShowDebug(v => !v)} style={{ background: showDebug ? "#1a2030" : "none", border: `1px solid ${showDebug ? "#4299e1" : "#1a2030"}`, color: showDebug ? "#4299e1" : "#4a5568", padding: "3px 8px", borderRadius: 4, cursor: "pointer", fontSize: 11, ...MONO, transition: "all 0.15s" }}>
              raw {showDebug ? "▲" : "▼"}
            </button>
          )}
        </div>
      </div>

      {showDebug && rawResponse && (
        <div style={{ borderBottom: "1px solid #1a2030", background: "#0a0f18", padding: "12px 16px", flexShrink: 0, animation: "fadeIn 0.15s ease" }}>
          <div style={{ fontSize: 11, color: "#4a5568", ...MONO, marginBottom: 6, textTransform: "uppercase", letterSpacing: "0.08em" }}>raw api response</div>
          <pre style={{ margin: 0, color: "#718096", fontSize: 12, ...MONO, whiteSpace: "pre-wrap", wordBreak: "break-all", maxHeight: 160, overflowY: "auto" }}>{JSON.stringify(rawResponse, null, 2)}</pre>
        </div>
      )}

      <div style={{ flex: 1, overflowY: "auto", padding: 16, ...MONO, fontSize: 13, lineHeight: 1.7 }}>
        {status === "running" && <div style={{ display: "flex", alignItems: "center", gap: 10, color: "#f6ad55" }}><Spinner /><span>Running your code…</span></div>}
        {!result && status === "idle" && <div style={{ color: "#2d3748" }}>Press <kbd style={{ background: "#1a2030", color: "#a0aec0", padding: "2px 6px", borderRadius: 4, border: "1px solid #2d3748", fontFamily: "inherit" }}>⌘ Enter</kbd> or click Run</div>}
        {result?.error && <div><div style={{ color: "#4a5568", marginBottom: 6, fontSize: 11, textTransform: "uppercase", letterSpacing: "0.08em" }}>Infrastructure Error</div><pre style={{ margin: 0, color: "#fc8181", whiteSpace: "pre-wrap" }}>{result.error}</pre></div>}
        {result?.stdout && (
          <div>
            {result.stderr && <div style={{ color: "#4a5568", fontSize: 11, marginBottom: 4, textTransform: "uppercase", letterSpacing: "0.08em" }}>stdout</div>}
            <pre style={{ margin: 0, color: "#e2e8f0", whiteSpace: "pre-wrap", wordBreak: "break-word" }}>{result.stdout}</pre>
          </div>
        )}
        {result?.stderr && (
          <div style={{ marginTop: result.stdout ? 16 : 0 }}>
            <div style={{ color: "#4a5568", fontSize: 11, marginBottom: 4, textTransform: "uppercase", letterSpacing: "0.08em" }}>stderr</div>
            <pre style={{ margin: 0, color: "#fc8181", whiteSpace: "pre-wrap", wordBreak: "break-word" }}>{result.stderr}</pre>
          </div>
        )}
        {result && !result.stdout && !result.stderr && !result.error && <span style={{ color: "#4a5568", fontStyle: "italic" }}>No output</span>}
      </div>
    </div>
  );
}

let tabCounter = 2;

export default function App() {
  const [tabs, setTabs]           = useState([{ id: 1, name: "main.py", status: "idle" }]);
  const [activeTab, setActiveTab] = useState(1);
  const [editors, setEditors]     = useState({ 1: { code: `print("Hello, World!")`, stdin: "" } });
  const [results, setResults]     = useState({});
  const [rawResponses, setRawResponses] = useState({});
  const [statuses, setStatuses]   = useState({ 1: "idle" });
  const [showStdin, setShowStdin] = useState(false);
  const [showSnippets, setShowSnippets] = useState(false);

  const current     = editors[activeTab] || { code: "", stdin: "" };
  const result      = results[activeTab];
  const rawResponse = rawResponses[activeTab];
  const status      = statuses[activeTab] || "idle";

  const setCode  = code  => setEditors(e => ({ ...e, [activeTab]: { ...e[activeTab], code } }));
  const setStdin = stdin => setEditors(e => ({ ...e, [activeTab]: { ...e[activeTab], stdin } }));

  const updateTabStatus = (id, s) => {
    setStatuses(st => ({ ...st, [id]: s }));
    setTabs(ts => ts.map(t => t.id === id ? { ...t, status: s } : t));
  };

  const runCode = useCallback(async () => {
    if (status === "running") return;
    const tabId = activeTab;
    const { code, stdin } = editors[tabId] || {};
    if (!code?.trim()) return;

    updateTabStatus(tabId, "running");
    setResults(r => ({ ...r, [tabId]: null }));
    setRawResponses(r => ({ ...r, [tabId]: null }));

    try {
      const res  = await fetch(`${API_BASE}/execute`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ code, stdin: stdin || "" }),
      });
      const data = await res.json();
      setRawResponses(r => ({ ...r, [tabId]: data }));

      if (!res.ok) {
        setResults(r => ({ ...r, [tabId]: { error: data.detail || `HTTP ${res.status}`, exit_code: res.status, duration_ms: 0 } }));
        updateTabStatus(tabId, "error");
        return;
      }

      setResults(r => ({ ...r, [tabId]: data }));
      updateTabStatus(tabId, (data.error || data.exit_code !== 0) ? "error" : "success");
    } catch (e) {
      const errResult = { error: `Cannot reach API at ${API_BASE}.\n\nMake sure the server is running:\n  uvicorn app.main:app --port 8000`, exit_code: 1, duration_ms: 0, stdout: "", stderr: "" };
      setResults(r => ({ ...r, [tabId]: errResult }));
      setRawResponses(r => ({ ...r, [tabId]: { fetchError: e.message } }));
      updateTabStatus(tabId, "error");
    }
  }, [activeTab, editors, status]);

  useEffect(() => {
    const handler = e => { if ((e.metaKey || e.ctrlKey) && e.key === "Enter") { e.preventDefault(); runCode(); } };
    window.addEventListener("keydown", handler);
    return () => window.removeEventListener("keydown", handler);
  }, [runCode]);

  const handleKeyDown = e => {
    if (e.key === "Tab") {
      e.preventDefault();
      const ta = e.target, s = ta.selectionStart;
      const newCode = current.code.substring(0, s) + "    " + current.code.substring(ta.selectionEnd);
      setCode(newCode);
      requestAnimationFrame(() => { ta.selectionStart = ta.selectionEnd = s + 4; });
    }
  };

  const addTab = () => {
    const id = ++tabCounter;
    setTabs(t => [...t, { id, name: `script_${id}.py`, status: "idle" }]);
    setEditors(e => ({ ...e, [id]: { code: "", stdin: "" } }));
    setStatuses(s => ({ ...s, [id]: "idle" }));
    setActiveTab(id);
  };

  const removeTab = id => {
    const remaining = tabs.filter(t => t.id !== id);
    setTabs(remaining);
    if (activeTab === id) setActiveTab(remaining[remaining.length - 1].id);
  };

  const loadSnippet = s => {
    setCode(s.code);
    setStdin(s.stdin);
    setShowSnippets(false);
    if (s.stdin) setShowStdin(true);
  };

  return (
    <div style={{ height: "100vh", display: "flex", flexDirection: "column", background: "#0d1117", color: "#e2e8f0", fontFamily: "system-ui, sans-serif" }}>
      <style>{`* { box-sizing: border-box; } body { margin: 0; } ::-webkit-scrollbar { width: 6px; height: 6px; } ::-webkit-scrollbar-track { background: #0d1117; } ::-webkit-scrollbar-thumb { background: #2d3748; border-radius: 3px; } @keyframes spin { to { transform: rotate(360deg); } } @keyframes fadeIn { from { opacity: 0; transform: translateY(-4px); } to { opacity: 1; transform: translateY(0); } } textarea { resize: none; outline: none; } textarea::selection { background: #1e3a5f; }`}</style>

      {/* Topbar */}
      <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", padding: "0 16px", height: 48, borderBottom: "1px solid #1a2030", flexShrink: 0, background: "#080d14" }}>
        <div style={{ display: "flex", alignItems: "center", gap: 10 }}>
          <div style={{ width: 26, height: 26, background: "linear-gradient(135deg, #4299e1, #667eea)", borderRadius: 6, display: "flex", alignItems: "center", justifyContent: "center", fontSize: 12 }}>▶</div>
          <span style={{ fontWeight: 600, fontSize: 14, letterSpacing: "-0.01em" }}>PyExec</span>
          <span style={{ fontSize: 11, color: "#2d3748", ...MONO }}>v1.0</span>
        </div>
        <div style={{ display: "flex", alignItems: "center", gap: 8 }}>
          <div style={{ position: "relative" }}>
            <button onClick={() => setShowSnippets(v => !v)} style={{ background: "none", border: "1px solid #1a2030", color: "#718096", padding: "5px 10px", borderRadius: 6, cursor: "pointer", fontSize: 12, ...MONO }}>examples ▾</button>
            {showSnippets && (
              <div style={{ position: "absolute", top: "calc(100% + 6px)", right: 0, background: "#111827", border: "1px solid #2d3748", borderRadius: 8, overflow: "hidden", zIndex: 100, minWidth: 160, animation: "fadeIn 0.15s ease", boxShadow: "0 8px 24px rgba(0,0,0,0.5)" }}>
                {SAMPLE_SNIPPETS.map(s => (
                  <div key={s.label} onClick={() => loadSnippet(s)} style={{ padding: "9px 14px", cursor: "pointer", fontSize: 12, color: "#a0aec0", ...MONO, borderBottom: "1px solid #1a2030" }} onMouseEnter={e => e.currentTarget.style.background = "#1a2030"} onMouseLeave={e => e.currentTarget.style.background = "transparent"}>{s.label}</div>
                ))}
              </div>
            )}
          </div>
          <button onClick={() => setShowStdin(v => !v)} style={{ background: showStdin ? "#1a2e4a" : "none", border: `1px solid ${showStdin ? "#4299e1" : "#1a2030"}`, color: showStdin ? "#4299e1" : "#718096", padding: "5px 10px", borderRadius: 6, cursor: "pointer", fontSize: 12, ...MONO, transition: "all 0.15s" }}>stdin {showStdin ? "▲" : "▼"}</button>
          <button onClick={runCode} disabled={status === "running"} style={{ display: "flex", alignItems: "center", gap: 7, background: status === "running" ? "#1a2030" : "linear-gradient(135deg, #3182ce, #4299e1)", border: "none", color: status === "running" ? "#4a5568" : "#fff", padding: "6px 18px", borderRadius: 6, cursor: status === "running" ? "not-allowed" : "pointer", fontSize: 13, fontWeight: 600, transition: "all 0.15s", boxShadow: status === "running" ? "none" : "0 2px 8px rgba(66,153,225,0.3)" }}>
            {status === "running" ? <Spinner /> : <span style={{ fontSize: 11 }}>▶</span>}
            {status === "running" ? "Running" : "Run"}
          </button>
        </div>
      </div>

      <TabBar tabs={tabs} active={activeTab} onSelect={setActiveTab} onAdd={addTab} onRemove={removeTab} />

      <div style={{ flex: 1, display: "flex", overflow: "hidden" }}>
        <div style={{ flex: 1, display: "flex", flexDirection: "column", overflow: "hidden", borderRight: "1px solid #1a2030" }}>
          <div style={{ flex: 1, display: "flex", overflow: "hidden" }}>
            <LineNumbers code={current.code} />
            <textarea value={current.code} onChange={e => setCode(e.target.value)} onKeyDown={handleKeyDown} spellCheck={false} placeholder="# Write your Python code here…" style={{ ...MONO, flex: 1, background: "transparent", border: "none", color: "#e2e8f0", padding: "14px 16px", fontSize: 13, lineHeight: "1.65", caretColor: "#4299e1" }} />
          </div>
          {showStdin && (
            <div style={{ borderTop: "1px solid #1a2030", background: "#080d14", flexShrink: 0, animation: "fadeIn 0.15s ease" }}>
              <div style={{ padding: "7px 16px", display: "flex", alignItems: "center", justifyContent: "space-between", borderBottom: "1px solid #1a2030" }}>
                <span style={{ fontSize: 11, color: "#4a5568", ...MONO, textTransform: "uppercase", letterSpacing: "0.08em" }}>stdin / input</span>
                <span style={{ fontSize: 11, color: "#2d3748", ...MONO }}>one input() call reads one line</span>
              </div>
              <textarea value={current.stdin} onChange={e => setStdin(e.target.value)} placeholder={"Alice\n25"} rows={3} style={{ ...MONO, width: "100%", background: "transparent", border: "none", color: "#a0aec0", padding: "12px 16px", fontSize: 13, lineHeight: "1.65", caretColor: "#4299e1" }} />
            </div>
          )}
        </div>
        <div style={{ width: "45%", display: "flex", flexDirection: "column", overflow: "hidden" }}>
          <OutputPanel result={result} status={status} rawResponse={rawResponse} />
        </div>
      </div>

      <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", padding: "4px 16px", borderTop: "1px solid #1a2030", background: "#080d14", flexShrink: 0, height: 28 }}>
        <div style={{ display: "flex", gap: 16 }}>
          <span style={{ fontSize: 11, color: "#2d3748", ...MONO }}>Python 3.12</span>
          <span style={{ fontSize: 11, color: "#2d3748", ...MONO }}>{current.code.split("\n").length} lines</span>
          <span style={{ fontSize: 11, color: "#2d3748", ...MONO }}>{API_BASE}</span>
        </div>
        <div style={{ display: "flex", alignItems: "center", gap: 12 }}>
          {result && <button onClick={() => { setResults(r => ({ ...r, [activeTab]: null })); updateTabStatus(activeTab, "idle"); }} style={{ background: "none", border: "none", color: "#4a5568", fontSize: 11, cursor: "pointer", ...MONO, padding: 0 }} onMouseEnter={e => e.target.style.color = "#a0aec0"} onMouseLeave={e => e.target.style.color = "#4a5568"}>clear output</button>}
          <span style={{ fontSize: 11, color: "#2d3748", ...MONO }}>⌘↵ to run</span>
        </div>
      </div>
    </div>
  );
}