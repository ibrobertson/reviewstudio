import { Component, StrictMode, type ErrorInfo, type ReactNode } from 'react'
import { createRoot } from 'react-dom/client'
import './styles.css'
import App from './App'
import { startMobileTableLabels } from './mobileTables'

// Send only a fixed category and bundle position. Error messages may contain private content.
let remainingReports = 5
const reported = new WeakSet<Error>()
async function report(code: string, error: unknown, line = 0, column = 0) {
  if (!remainingReports || (error instanceof Error && reported.has(error))) return
  if (error instanceof Error) reported.add(error)
  remainingReports--
  try {
    const project = new URLSearchParams(location.search).get('project') || ''
    const kind = error instanceof Error ? error.name : 'Unknown'
    const error_type = ['Error','TypeError','RangeError','ReferenceError','SyntaxError'].includes(kind) ? kind : 'Unknown'
    const position = error instanceof Error ? error.stack?.match(/\/assets\/[^\s:]+\.js:(\d+):(\d+)/) : null
    const response = await fetch('/api/diagnostics/browser', {
      method:'POST', headers:{'Content-Type':'application/json'}, keepalive:true,
      body: JSON.stringify({code, project, error_type, line:line || Number(position?.[1] || 0),
        column:column || Number(position?.[2] || 0)}),
    })
    if (response.ok) return String((await response.json()).request_id)
  } catch { /* Reporting must never cause another failure. */ }
}
window.addEventListener('error', e=>void report('UI_EXCEPTION', e.error, e.lineno, e.colno))
window.addEventListener('unhandledrejection', e=>void report('UI_REJECTION', e.reason))

class ErrorBoundary extends Component<{ children: ReactNode }, { error: Error | null; trace?: string }> {
  state: { error: Error | null; trace?: string } = { error: null }

  static getDerivedStateFromError(error: Error) {
    return { error }
  }

  componentDidCatch(error: Error, info: ErrorInfo) {
    console.error('ReviewStudio UI error:', error, info)
    void report('UI_RENDER', error).then(trace => { if (trace) this.setState({trace}) })
  }

  render() {
    if (this.state.error) {
      return (
        <div style={{ padding: 32, maxWidth: 640, margin: '48px auto', background: '#1e2023', border: '1px solid #5c3534', borderRadius: 8 }}>
          <h2 style={{ marginBottom: 8, color: '#f19690' }}>Something went wrong rendering this view</h2>
          {this.state.trace && <p>Request {this.state.trace}</p>}
          <pre style={{ whiteSpace: 'pre-wrap', fontSize: 12, color: '#d6dbe0', background: '#141517', padding: 12, borderRadius: 6, overflow: 'auto' }}>
            {this.state.error.message}
          </pre>
          <div style={{ display: 'flex', gap: 8, marginTop: 14 }}>
            <button className="btn primary" onClick={() => window.location.assign('/')}>
              Return to Needs You
            </button>
            <button className="btn" onClick={() => window.location.reload()}>
              Reload
            </button>
          </div>
        </div>
      )
    }
    return this.props.children
  }
}

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <ErrorBoundary>
      <App />
    </ErrorBoundary>
  </StrictMode>,
)

startMobileTableLabels()
