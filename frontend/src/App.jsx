import { useCallback, useEffect, useState } from 'react'
import './App.css'

const API_BASE = 'http://localhost:8000'
const YOUTUBE_URL = 'https://www.youtube.com/embed/l_Wip8bEDFQ' 
const SAMPLE_NOTEBOOK = [
  'demo = "This is demo"\nprint(demo)',
  'print("Hello World")',
  'a = 1\nb = 1\nprint(a + b)',
]

const initialNotebook = SAMPLE_NOTEBOOK.map((code, index) => ({
  id: index + 1,
  code,
  output: '',
  error: '',
  running: false,
  executionCount: 0,
}))

function runCellApi(cell) {
  return fetch(`${API_BASE}/execute`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ code: cell.value, stdin: cell.stdin }),
  }).then(async res => {
    const data = await res.json()
    if (!res.ok) throw new Error(data.detail || `HTTP ${res.status}`)
    return data
  })
}

function CodeEditor({ code, stdin, onCodeChange, onStdinChange, onRun, result, running }) {
  return (
    <div className="pane-shell editor-shell">
      <div className="panel-header">
        <div>
          <div className="eyebrow">Code Editor</div>
          <div className="subtle">Write Python and execute it on the backend</div>
        </div>
        <button className="primary-btn" onClick={onRun} disabled={running}>
          {running ? 'Running...' : 'Run Python'}
        </button>
      </div>

      <div className="editor-card">
        <textarea className="code-area" value={code} onChange={e => onCodeChange(e.target.value)} spellCheck="false" placeholder="# Write Python code here" />
        <div className="input-strip">
          <span>stdin</span>
          <textarea className="input-area" value={stdin} onChange={e => onStdinChange(e.target.value)} spellCheck="false" placeholder="Input for input()" />
        </div>
      </div>

      <div className="output-card">
        <div className="output-title">Output</div>
        <pre>{result?.stdout || result?.stderr || result?.error || 'Run code to see output.'}</pre>
      </div>
    </div>
  )
}

function NotebookCell({ cell, onChange, onRun, onDelete, onMoveUp, onMoveDown }) {
  return (
    <div className="cell">
      <div className="cell-head">
        <div className="cell-head-left">
          <span className="cell-number">In [{cell.executionCount || ' '}]:</span>
        </div>
        <div className="cell-head-actions">
          <button className="ghost-btn tiny" onClick={onMoveUp}>↑</button>
          <button className="ghost-btn tiny" onClick={onMoveDown}>↓</button>
          <button className="ghost-btn" onClick={onRun} disabled={cell.running}>
            {cell.running ? 'Running...' : 'Run'}
          </button>
          <button className="ghost-btn danger" onClick={onDelete}>
            Delete
          </button>
        </div>
      </div>

      <textarea className="code-area notebook" value={cell.code} onChange={e => onChange({ code: e.target.value })} spellCheck="false" placeholder="# Write Python here" />

      <div className="output-card notebook-output">
        <div className="output-title">Out[{cell.executionCount || ' '}]:</div>
        <pre>{cell.output || cell.error || 'Execute to keep output below this cell.'}</pre>
      </div>
    </div>
  )
}

export default function App() {
  const [mode, setMode] = useState('editor')
  const [code, setCode] = useState('print("Hello, World!")')
  const [stdin, setStdin] = useState('')
  const [result, setResult] = useState(null)
  const [running, setRunning] = useState(false)
  const [notebook, setNotebook] = useState(initialNotebook)

  const runEditor = useCallback(async () => {
    if (!code.trim()) return
    setRunning(true)
    setResult(null)
    try {
      const data = await runCellApi({ value: code, stdin })
      setResult(data)
    } catch (err) {
      setResult({ error: err.message })
    } finally {
      setRunning(false)
    }
  }, [code, stdin])

  const runNotebookCell = useCallback(async id => {
    const cell = notebook.find(c => c.id === id)
    if (!cell) return null

    setNotebook(prev => prev.map(c => (c.id === id ? { ...c, running: true, output: '', error: '' } : c)))
    try {
      const data = await runCellApi({ value: cell.code, stdin: '' })
      setNotebook(prev => prev.map(c => (c.id === id ? { ...c, running: false, executionCount: (c.executionCount || 0) + 1, output: data.stdout || '', error: data.stderr || data.error || '' } : c)))
      return data
    } catch (err) {
      setNotebook(prev => prev.map(c => (c.id === id ? { ...c, running: false, error: err.message } : c)))
      return null
    }
  }, [notebook])

  const updateNotebookCell = (id, patch) => {
    setNotebook(prev => prev.map(c => (c.id === id ? { ...c, ...patch } : c)))
  }

  const addNotebookCell = () => {
    const nextId = Math.max(0, ...notebook.map(c => c.id)) + 1
    setNotebook(prev => [...prev, { id: nextId, code: '# New cell\nprint("hello")', output: '', error: '', running: false, executionCount: 0 }])
  }

  const deleteNotebookCell = id => {
    setNotebook(prev => (prev.length === 1 ? prev : prev.filter(c => c.id !== id)))
  }

  const moveCell = (id, direction) => {
    setNotebook(prev => {
      const index = prev.findIndex(c => c.id === id)
      const target = index + direction
      if (index < 0 || target < 0 || target >= prev.length) return prev
      const next = [...prev]
      const [item] = next.splice(index, 1)
      next.splice(target, 0, item)
      return next
    })
  }

  const runAllCells = async () => {
    for (const cell of notebook) {
      // Sequential to preserve notebook-style execution order.
      await runNotebookCell(cell.id)
    }
  }

  useEffect(() => {
    const onKeyDown = e => {
      if ((e.metaKey || e.ctrlKey) && e.key === 'Enter') {
        e.preventDefault()
        if (mode === 'editor') runEditor()
      }
    }
    window.addEventListener('keydown', onKeyDown)
    return () => window.removeEventListener('keydown', onKeyDown)
  }, [mode, runEditor])

  return (
    <div className="app-shell">
      <div className="left-pane">
        <div className="hero-card">
          <div className="panel-header compact">
            <div>
              <div className="eyebrow">Lesson Video</div>
              <div className="subtle">Set `VITE_YOUTUBE_URL` in `.env`</div>
            </div>
            <span className="status-pill">Live lesson</span>
          </div>
          <iframe
            title="lesson-video"
            src={YOUTUBE_URL}
            className="video-frame"
            allow="accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture"
            allowFullScreen
          />
        </div>
      </div>

      <div className="right-pane">
        <div className="topbar">
          <div className="brand-block">
            <div className="brand-title">PyExec Studio</div>
            <div className="subtle">Light theme only · code editor + notebook</div>
          </div>
          <div className="mode-switch">
            <button className={mode === 'editor' ? 'switch active' : 'switch'} onClick={() => setMode('editor')}>Code Editor</button>
            <button className={mode === 'notebook' ? 'switch active' : 'switch'} onClick={() => setMode('notebook')}>Py Notebook</button>
          </div>
        </div>

        {mode === 'editor' ? (
          <CodeEditor
            code={code}
            stdin={stdin}
            onCodeChange={setCode}
            onStdinChange={setStdin}
            onRun={runEditor}
            result={result}
            running={running}
          />
        ) : (
          <div className="notebook-shell">
            <div className="notebook-topbar">
              <div>
                <div className="eyebrow">Py Notebook</div>
                <div className="subtle">Jupyter-style cells with persistent output</div>
              </div>
              <div className="notebook-actions">
                <button className="ghost-btn" onClick={addNotebookCell}>Add cell</button>
                <button className="primary-btn" onClick={runAllCells}>Run all</button>
              </div>
            </div>

            {notebook.map(cell => (
              <NotebookCell
                key={cell.id}
                cell={cell}
                onChange={patch => updateNotebookCell(cell.id, patch)}
                onRun={() => runNotebookCell(cell.id)}
                onDelete={() => deleteNotebookCell(cell.id)}
                onMoveUp={() => moveCell(cell.id, -1)}
                onMoveDown={() => moveCell(cell.id, 1)}
              />
            ))}
          </div>
        )}
      </div>
    </div>
  )
}
