const COLORS = [
  'bg-sky-100 text-sky-800',
  'bg-amber-100 text-amber-800',
  'bg-emerald-100 text-emerald-800',
  'bg-rose-100 text-rose-800',
  'bg-violet-100 text-violet-800',
  'bg-teal-100 text-teal-800',
]

function colorFor(name) {
  if (!name || name === 'Unknown') return 'bg-slate-200 text-slate-600'
  let hash = 0
  for (const ch of name) hash = (hash * 31 + ch.charCodeAt(0)) >>> 0
  return COLORS[hash % COLORS.length]
}

// Label sementara (FR-21) ditampilkan miring dengan tanda tanya.
export default function SpeakerBadge({ name, provisional = false }) {
  return (
    <span className={`inline-block min-w-16 rounded px-2 py-0.5 text-center text-sm font-semibold ${colorFor(name)} ${provisional ? 'italic opacity-80' : ''}`}>
      {name || '...'}
      {provisional ? '?' : ''}
    </span>
  )
}
