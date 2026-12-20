import { useEffect, useRef, useState } from 'react'
import DialogView from './components/DialogView'
import EnrollPanel from './components/EnrollPanel'
import NotulenEditor from './components/NotulenEditor'
import StatusBar from './components/StatusBar'
import { useSession } from './hooks/useSession'

// Contoh data untuk melihat tampilan tanpa backend: buka http://localhost:5173/?demo
const DEMO_LINES = [
  { type: 'final', utt_id: 1, speaker: 'Andi', speaker_final: true, text: 'Oke jadi untuk minggu depan kita bagi tugas ya.', audio_start: 134 },
  { type: 'final', utt_id: 2, speaker: 'Budi', speaker_final: true, text: 'Aku bisa handle bagian slide, tapi butuh datanya dulu.', audio_start: 139 },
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

function CenterCard({ children }) {
  return (
    <div className="flex min-h-screen items-center justify-center bg-slate-50 p-6">
      <div className="w-full max-w-sm rounded-lg border border-slate-200 bg-white p-6 shadow-sm">
        <h1 className="mb-4 text-xl font-bold text-slate-900">Notulen Live</h1>
        {children}
      </div>
    </div>
  )
}

export default function App() {
  const session = useSession()
  if (session.busy) {
    return (
      <CenterCard>
        <p className="text-sm text-slate-600">
          Server sedang dipakai orang lain. Hanya satu orang yang bisa mencoba dalam satu waktu.
          Halaman ini akan tersambung otomatis begitu server kosong.
        </p>
      </CenterCard>
    )
  }
  return <MainApp {...session} />
}

function MainApp({ connected, status, lines, sessionId, profiles, enroll, notice, send, startSession, startEnroll }) {
  const demo = new URLSearchParams(window.location.search).has('demo')
  const shown = demo ? DEMO_LINES : lines
  const running = RUNNING.includes(status.state)
  const recording = status.state === 'listening' || status.state === 'speech'
  const canStart = connected && enroll === null && (status.state === 'idle' || status.state === 'stopped')
  const editing = !demo && status.state === 'stopped' && sessionId  // setelah Stop: edit dan export

  // Peserta yang ikut rapat. Default: semua profil. Profil baru otomatis ikut.
  const [excluded, setExcluded] = useState([])
  const selected = profiles.profiles.map((p) => p.name).filter((n) => !excluded.includes(n))
  const toggle = (name) => setExcluded((ex) => (ex.includes(name) ? ex.filter((n) => n !== name) : [...ex, name]))

  // Auto-scroll ke baris terbaru.
  const bottomRef = useRef(null)
  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: 'smooth', block: 'end' })
  }, [shown])

  return (
    <div className="min-h-screen bg-slate-50">
      <div className="mx-auto flex h-screen max-w-6xl flex-col gap-4 p-6">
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

        {notice && (
          <div className={`rounded border px-4 py-2 text-sm ${notice.kind === 'error'
            ? 'border-red-200 bg-red-50 text-red-700' : 'border-emerald-200 bg-emerald-50 text-emerald-700'}`}>
            {notice.text}
          </div>
        )}

        <div className="flex min-h-0 flex-1 gap-4">
          <div className="w-72 shrink-0 overflow-y-auto">
            <EnrollPanel profiles={profiles} enroll={enroll} disabled={!connected || running || status.state === 'loading'}
              selected={selected} onToggle={toggle} send={send} onEnroll={startEnroll} />
          </div>

          <div className="flex min-w-0 flex-1 flex-col gap-4">
            <main className="flex-1 overflow-y-auto rounded-lg border border-slate-200 bg-white p-5 shadow-sm">
              {editing ? (
                <NotulenEditor sessionId={sessionId} profileNames={profiles.profiles.map((p) => p.name)} />
              ) : (
                <DialogView lines={shown} />
              )}
              <div ref={bottomRef} />
            </main>

            <footer className="flex flex-wrap items-center justify-between gap-3">
              <StatusBar status={status} />
              <div className="flex gap-2">
                <Button primary onClick={() => startSession(selected)} disabled={!canStart}>Start</Button>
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
      </div>
    </div>
  )
}
