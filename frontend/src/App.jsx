import DialogView from './components/DialogView'
import StatusBar from './components/StatusBar'
import { useSession } from './hooks/useSession'

// Contoh data untuk melihat tampilan tanpa backend: buka http://localhost:5173/?demo
const DEMO_LINES = [
  { type: 'final', utt_id: 1, speaker: 'Andi', text: 'Oke jadi untuk minggu depan kita bagi tugas ya.', audio_start: 134 },
  { type: 'final', utt_id: 2, speaker: 'Budi', text: 'Aku bisa handle bagian slide, tapi butuh datanya dulu.', audio_start: 139 },
  { type: 'partial', utt_id: 3, speaker: 'Citra', speaker_final: false, committed: 'Datanya aku kirim besok', tentative: 'pagi', audio_start: 145 },
]

export default function App() {
  const { connected, status, lines, send } = useSession()
  const demo = new URLSearchParams(window.location.search).has('demo')
  const shown = demo ? DEMO_LINES : lines
  const recording = ['listening', 'speech', 'processing'].includes(status.state)

  return (
    <div className="min-h-screen bg-slate-50">
      <div className="mx-auto flex max-w-4xl flex-col gap-4 p-6">
        <header className="flex items-center justify-between">
          <h1 className="text-xl font-bold text-slate-900">Notulen Live</h1>
          <span className={`flex items-center gap-2 text-sm ${recording ? 'text-red-600' : 'text-slate-400'}`}>
            <span className={`h-2.5 w-2.5 rounded-full ${recording ? 'animate-pulse bg-red-600' : 'bg-slate-300'}`} />
            {recording ? 'Recording' : connected ? 'Tidak merekam' : 'Offline'}
          </span>
        </header>

        <main className="min-h-96 rounded-lg border border-slate-200 bg-white p-5 shadow-sm">
          <DialogView lines={shown} />
        </main>

        <footer className="flex flex-wrap items-center justify-between gap-3">
          <StatusBar status={status} />
          <div className="flex gap-2">
            <button onClick={() => send('start')} disabled={!connected}
              className="rounded bg-slate-900 px-4 py-2 text-sm font-medium text-white disabled:opacity-40">Start</button>
            <button onClick={() => send('pause')} disabled={!connected}
              className="rounded border border-slate-300 px-4 py-2 text-sm font-medium disabled:opacity-40">Pause</button>
            <button onClick={() => send('stop')} disabled={!connected}
              className="rounded border border-slate-300 px-4 py-2 text-sm font-medium disabled:opacity-40">Stop</button>
          </div>
        </footer>
      </div>
    </div>
  )
}
