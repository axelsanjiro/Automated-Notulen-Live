import { useState } from 'react'
import SpeakerBadge from './SpeakerBadge'

const READING_TEXT =
  'Halo, suara saya dipakai untuk kalibrasi. Hari ini kita rapat untuk membahas rencana kegiatan bulan depan, ' +
  'pembagian tugas setiap divisi, dan anggaran yang dibutuhkan. Saya akan bicara dengan suara biasa, ' +
  'seperti saat sedang rapat bersama teman-teman.'

// Kalibrasi suara peserta (FR-02, FR-03, FR-04) dan pilihan peserta rapat.
export default function EnrollPanel({ profiles, enroll, disabled, selected, onToggle, send, onEnroll }) {
  const [name, setName] = useState('')
  const [seconds, setSeconds] = useState(15)
  const recording = enroll !== null
  const progress = recording ? Math.min(100, (enroll.elapsed / enroll.target) * 100) : 0
  // Level -60 dBFS (hening) s.d. -10 dBFS (keras) dipetakan ke 0-100%.
  const level = recording ? Math.max(0, Math.min(100, ((enroll.level_db + 60) / 50) * 100)) : 0

  const startEnroll = (e) => {
    e.preventDefault()
    if (name.trim()) onEnroll(name.trim(), seconds)
  }

  return (
    <aside className="flex flex-col gap-4 rounded-lg border border-slate-200 bg-white p-4 shadow-sm">
      <h2 className="font-semibold text-slate-900">Peserta rapat</h2>

      {profiles.profiles.length === 0 && (
        <p className="text-sm text-slate-500">Belum ada peserta. Kalibrasi suara setiap peserta sebelum rapat dimulai.</p>
      )}
      <ul className="space-y-2">
        {profiles.profiles.map((p) => (
          <li key={p.name} className="flex items-center justify-between gap-2">
            <label className="flex items-center gap-2">
              <input type="checkbox" checked={selected.includes(p.name)} disabled={disabled}
                onChange={() => onToggle(p.name)} />
              <SpeakerBadge name={p.name} />
            </label>
            <span className="flex items-center gap-2 text-xs text-slate-500">
              <span className={p.quality < 0.75 ? 'text-amber-600' : ''} title="Kemiripan rata-rata window kalibrasi ke profil">
                kualitas {p.quality.toFixed(2)}
              </span>
              <button onClick={() => send('delete_profile', { name: p.name })} disabled={disabled}
                className="px-1 text-slate-400 hover:text-red-600 disabled:opacity-40" title="Hapus profil">✕</button>
            </span>
          </li>
        ))}
      </ul>
      {profiles.similar.map((s) => (
        <p key={`${s.a}-${s.b}`} className="rounded bg-amber-50 px-2 py-1 text-xs text-amber-800">
          Suara {s.a} dan {s.b} mirip ({s.similarity.toFixed(2)}). Label keduanya bisa tertukar.
        </p>
      ))}

      <form onSubmit={startEnroll} className="flex flex-col gap-2 border-t border-slate-100 pt-4">
        <h3 className="text-sm font-medium text-slate-700">Kalibrasi peserta baru</h3>
        <input value={name} onChange={(e) => setName(e.target.value)} placeholder="Nama peserta" maxLength={30}
          disabled={disabled || recording} className="rounded border border-slate-300 px-3 py-1.5 text-base md:text-sm" />
        {/* text-base di HP: Safari iOS otomatis zoom kalau ukuran font input < 16 px */}
        <div className="flex items-center gap-2">
          <select value={seconds} onChange={(e) => setSeconds(Number(e.target.value))} disabled={disabled || recording}
            className="rounded border border-slate-300 px-2 py-1.5 text-base md:text-sm">
            {[5, 10, 15, 20, 30].map((s) => <option key={s} value={s}>{s} detik</option>)}
          </select>
          <button type="submit" disabled={disabled || recording || !name.trim()}
            className="flex-1 rounded bg-slate-900 px-3 py-1.5 text-sm font-medium text-white disabled:opacity-40">
            Rekam suara
          </button>
        </div>
      </form>

      {recording && (
        <div className="flex flex-col gap-2 rounded bg-slate-50 p-3">
          <p className="text-sm font-medium text-slate-900">{enroll.name}, bacakan teks ini:</p>
          <p className="text-sm leading-relaxed text-slate-700">{READING_TEXT}</p>
          <div className="h-2 overflow-hidden rounded bg-slate-200">
            <div className="h-full bg-slate-900 transition-all" style={{ width: `${progress}%` }} />
          </div>
          <div className="flex items-center gap-2 text-xs text-slate-500">
            <span className="w-12">Level</span>
            <div className="h-1.5 flex-1 overflow-hidden rounded bg-slate-200">
              <div className={`h-full transition-all ${level > 20 ? 'bg-emerald-500' : 'bg-amber-500'}`} style={{ width: `${level}%` }} />
            </div>
            <span>{Math.max(0, enroll.target - enroll.elapsed).toFixed(0)} s</span>
          </div>
        </div>
      )}
    </aside>
  )
}
