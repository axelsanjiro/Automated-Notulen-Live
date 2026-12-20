import SpeakerBadge from './SpeakerBadge'

function formatTime(seconds) {
  if (seconds == null) return ''
  const s = Math.floor(seconds)
  const mm = String(Math.floor(s / 60)).padStart(2, '0')
  const ss = String(s % 60).padStart(2, '0')
  return `${mm}:${ss}`
}

// Satu baris per utterance (FR-30). Teks committed hitam, tentative abu-abu (FR-14).
export default function DialogView({ lines }) {
  if (lines.length === 0) {
    return <p className="py-16 text-center text-slate-400">Belum ada transkrip. Tekan Start untuk mulai.</p>
  }
  return (
    <ul className="space-y-3">
      {lines.map((line) => {
        const isFinal = line.type === 'final'
        return (
          // HP: waktu + nama di satu baris, teks di bawahnya. Layar sm ke atas: semuanya satu baris.
          <li key={line.utt_id} className="flex flex-wrap items-start gap-x-3 gap-y-1 sm:flex-nowrap">
            <span className="w-12 shrink-0 pt-0.5 font-mono text-xs text-slate-400">{formatTime(line.audio_start)}</span>
            {line.speaker && <SpeakerBadge name={line.speaker} provisional={!isFinal && !line.speaker_final} />}
            <p className="min-w-0 basis-full break-words leading-relaxed text-slate-900 sm:flex-1 sm:basis-auto">
              {isFinal ? line.text : line.committed}{' '}
              {!isFinal && <span className="text-slate-400">{line.tentative}</span>}
            </p>
          </li>
        )
      })}
    </ul>
  )
}
