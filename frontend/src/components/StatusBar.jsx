const STATE_LABEL = {
  disconnected: 'Backend tidak terhubung',
  loading: 'Memuat model...',
  idle: 'Siap',
  listening: 'Listening',
  speech: 'Speech detected',
  paused: 'Paused',
  stopped: 'Selesai',
  error: 'Error',
}

// Status, latency, dan RTF (FR-31, FR-32).
export default function StatusBar({ status }) {
  const latency = status.last_latency_s != null ? `${status.last_latency_s.toFixed(2)} s` : '-'
  const rtf = status.rtf != null ? status.rtf.toFixed(2) : '-'
  return (
    <div className="flex flex-wrap gap-x-6 gap-y-1 text-sm text-slate-600">
      <span>Status: <strong className="text-slate-900">{STATE_LABEL[status.state] ?? status.state}</strong></span>
      <span>Latency: <strong className="text-slate-900">{latency}</strong></span>
      <span>RTF: <strong className="text-slate-900">{rtf}</strong></span>
    </div>
  )
}
