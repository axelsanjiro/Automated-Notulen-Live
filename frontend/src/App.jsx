import { useEffect, useRef } from 'react'
import DialogView from './components/DialogView'
import StatusBar from './components/StatusBar'
import { useSession } from './hooks/useSession'

// Contoh data untuk melihat tampilan tanpa backend: buka http://localhost:5173/?demo
const DEMO_LINES = [
  { type: 'final', utt_id: 1, speaker: 'Andi', text: 'Oke jadi untuk minggu depan kita bagi tugas ya.', audio_start: 134 },
  { type: 'final', utt_id: 2, speaker: 'Budi', text: 'Aku bisa handle bagian slide, tapi butuh datanya dulu.', audio_start: 139 },
  { type: 'partial', utt_id: 3, speaker: 'Citra', speaker_final: false, committed: 'Datanya aku kirim besok', tentative: 'pagi', audio_start: 145 },
]

const RUNNING = ['listening', 'speech', 'paused']

function Button({ children, primary = false, ...props }) {
  const style = primary
    ? 'bg-slate-900 text-white hover:bg-slate-700'
    : 'border border-slate-300 text-slate-800 hover:bg-slate-100'
  return (
    <button {...props} className={`rounded px-4 py-2 text-sm font-medium transition disabled:cursor-not-allowed disabled:opacity-40 ${style}`}>
      {children}
    </button>
  )
}

export default function App() {
  const { connected, status, lines, sessionId, error, send } = useSession()
  const demo = new URLSearchParams(window.location.search).has('demo')
  const shown = demo ? DEMO_LINES : lines
  const running = RUNNING.includes(status.state)
  const recording = status.state === 'listening' || status.state === 'speech'
  const canStart = connected && (status.state === 'idle' || status.state === 'stopped')

  // Auto-scroll ke baris terbaru.
  const bottomRef = useRef(null)
  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: 'smooth', block: 'end' })
  }, [shown])

  return (
    <div className="min-h-screen bg-slate-50">
      <div className="mx-auto flex h-screen max-w-4xl flex-col gap-4 p-6">
        <header className="flex items-center justify-between">
          <div>
            <h1 className="text-xl font-bold text-slate-900">Notulen Live</h1>
            {sessionId && <p className="text-xs text-slate-400">Sesi {sessionId}</p>}
          </div>
          <span className={`flex items-center gap-2 text-sm ${recording ? 'text-red-600' : 'text-slate-400'}`}>
            <span className={`h-2.5 w-2.5 rounded-full ${recording ? 'animate-pulse bg-red-600' : 'bg-slate-300'}`} />
            {recording ? 'Recording' : status.state === 'paused' ? 'Paused' : connected ? 'Tidak merekam' : 'Offline'}
          </span>
        </header>

        {error && (
          <div className="rounded border border-red-200 bg-red-50 px-4 py-2 text-sm text-red-700">{error}</div>
        )}

        <main className="flex-1 overflow-y-auto rounded-lg border border-slate-200 bg-white p-5 shadow-sm">
          <DialogView lines={shown} />
          <div ref={bottomRef} />
        </main>

        <footer className="flex flex-wrap items-center justify-between gap-3">
          <StatusBar status={status} />
          <div className="flex gap-2">
            <Button primary onClick={() => send('start')} disabled={!canStart}>Start</Button>
            {status.state === 'paused' ? (
              <Button onClick={() => send('resume')} disabled={!connected}>Resume</Button>
            ) : (
              <Button onClick={() => send('pause')} disabled={!connected || !running}>Pause</Button>
            )}
            <Button onClick={() => send('stop')} disabled={!connected || !running}>Stop</Button>
          </div>
        </footer>
      </div>
    </div>
  )
}
