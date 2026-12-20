import { useEffect, useState } from 'react'
import SpeakerBadge from './SpeakerBadge'

function clock(startedAt, audioS) {
  if (startedAt == null) return ''
  return new Date((startedAt + audioS) * 1000).toLocaleTimeString('id-ID', { hour12: false })
}

// Edit notulen setelah sesi (FR-34), judul (FR-01), poin penting (FR-37), export (FR-35, FR-36).
// Teks asli sistem tetap tersimpan di log sesi. Hasil edit disimpan terpisah.
export default function NotulenEditor({ sessionId, profileNames }) {
  const [data, setData] = useState(null)
  const [dirty, setDirty] = useState(false)
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState(null)

  useEffect(() => {
    let cancelled = false
    fetch(`/api/sessions/${sessionId}/transcript`)
      .then((r) => (r.ok ? r.json() : r.json().then((e) => Promise.reject(new Error(e.detail)))))
      .then((d) => { if (!cancelled) { setData(d); setDirty(false); setError(null) } })
      .catch((e) => { if (!cancelled) setError(e.message) })
    return () => { cancelled = true }
  }, [sessionId])

  if (error) return <p className="text-sm text-red-600">{error}</p>
  if (!data) return <p className="py-16 text-center text-slate-400">Memuat notulen...</p>

  const update = (i, patch) => {
    setData((d) => ({ ...d, lines: d.lines.map((ln, j) => (j === i ? { ...ln, ...patch } : ln)) }))
    setDirty(true)
  }
  const remove = (i) => {
    setData((d) => ({ ...d, lines: d.lines.filter((_, j) => j !== i) }))
    setDirty(true)
  }
  const save = async () => {
    setSaving(true)
    try {
      const r = await fetch(`/api/sessions/${sessionId}/transcript`, {
        method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(data),
      })
      if (!r.ok) throw new Error((await r.json()).detail)
      setData(await r.json())
      setDirty(false)
      setError(null)
    } catch (e) {
      setError(e.message)
    } finally {
      setSaving(false)
    }
  }

  const names = [...new Set([...profileNames, ...data.participants, ...data.lines.map((l) => l.speaker).filter(Boolean), 'Unknown'])]

  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-wrap items-center gap-2">
        <input value={data.title} onChange={(e) => { setData({ ...data, title: e.target.value }); setDirty(true) }}
          placeholder="Judul rapat" maxLength={120}
          className="w-full rounded border border-slate-300 px-3 py-1.5 font-semibold sm:w-auto sm:min-w-64 sm:flex-1" />
        <button onClick={save} disabled={!dirty || saving}
          className="rounded bg-slate-900 px-4 py-1.5 text-sm font-medium text-white disabled:opacity-40">
          {saving ? 'Menyimpan...' : dirty ? 'Simpan' : 'Tersimpan'}
        </button>
        {['md', 'txt', 'docx'].map((f) => (
          <a key={f} href={dirty ? undefined : `/api/sessions/${sessionId}/export?format=${f}`}
            title={dirty ? 'Simpan dulu sebelum export' : `Unduh .${f}`}
            className={`rounded border border-slate-300 px-3 py-1.5 text-sm font-medium ${dirty ? 'cursor-not-allowed opacity-40' : 'hover:bg-slate-100'}`}>
            .{f}
          </a>
        ))}
      </div>

      {data.lines.length === 0 && <p className="text-sm text-slate-400">Tidak ada transkrip di sesi ini.</p>}
      <ul className="space-y-2">
        {data.lines.map((ln, i) => (
          // HP: baris atas = waktu, ★, pembicara, hapus. Teks di bawahnya selebar layar.
          <li key={ln.utt_id} className={`flex flex-wrap items-start gap-2 rounded p-1 sm:flex-nowrap ${ln.important ? 'bg-amber-50' : ''}`}>
            <span className="w-16 shrink-0 pt-1.5 font-mono text-xs text-slate-400">{clock(data.started_at, ln.audio_start)}</span>
            <button onClick={() => update(i, { important: !ln.important })} title="Tandai poin penting"
              className={`pt-1 text-lg leading-none ${ln.important ? 'text-amber-500' : 'text-slate-300 hover:text-amber-400'}`}>★</button>
            <div className="flex shrink-0 items-center gap-1 pt-0.5 sm:flex-col sm:items-start">
              <SpeakerBadge name={ln.speaker || 'Unknown'} />
              <select value={ln.speaker || 'Unknown'} onChange={(e) => update(i, { speaker: e.target.value })}
                className="rounded border border-slate-200 text-base sm:text-xs">
                {names.map((n) => <option key={n} value={n}>{n}</option>)}
              </select>
            </div>
            <textarea value={ln.text} onChange={(e) => update(i, { text: e.target.value })} rows={Math.max(1, Math.ceil(ln.text.length / 70))}
              className="order-last min-w-0 basis-full resize-y rounded border border-slate-200 px-2 py-1 leading-relaxed
                hover:border-slate-200 focus:border-slate-300 sm:order-none sm:basis-auto sm:flex-1 sm:border-transparent" />
            <button onClick={() => remove(i)} title="Hapus baris" className="ml-auto px-1 pt-1 text-slate-300 hover:text-red-600 sm:ml-0">✕</button>
          </li>
        ))}
      </ul>
    </div>
  )
}
