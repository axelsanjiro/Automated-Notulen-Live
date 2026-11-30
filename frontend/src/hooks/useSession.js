import { useCallback, useEffect, useRef, useState } from 'react'

// Koneksi WebSocket ke backend dan state aplikasi (format event: Bagian 7.3 requirements).
// - utterances: teks per utt_id. Partial menimpa partial sebelumnya, lalu diganti final.
// - speakers  : label pembicara per utt_id (event "speaker" datang terpisah dari teks).
export function useSession() {
  const wsRef = useRef(null)
  const [connected, setConnected] = useState(false)
  const [status, setStatus] = useState({ state: 'disconnected', last_latency_s: null, rtf: null })
  const [utterances, setUtterances] = useState({})
  const [speakers, setSpeakers] = useState({})
  const [sessionId, setSessionId] = useState(null)
  const [profiles, setProfiles] = useState({ profiles: [], similar: [] })
  const [enroll, setEnroll] = useState(null) // {name, elapsed, target, level_db} saat kalibrasi
  const [notice, setNotice] = useState(null) // {kind: 'error'|'success', text}

  useEffect(() => {
    let ws
    let retry
    let closed = false

    const connect = () => {
      const protocol = window.location.protocol === 'https:' ? 'wss' : 'ws'
      ws = new WebSocket(`${protocol}://${window.location.host}/ws`)
      wsRef.current = ws

      ws.onopen = () => setConnected(true)
      ws.onclose = () => {
        setConnected(false)
        setStatus((s) => ({ ...s, state: 'disconnected' }))
        if (!closed) retry = setTimeout(connect, 2000) // backend restart: sambung ulang otomatis
      }
      ws.onmessage = (msg) => {
        const event = JSON.parse(msg.data)
        switch (event.type) {
          case 'status':
            setStatus(event)
            if (event.state === 'error') setNotice({ kind: 'error', text: event.message })
            break
          case 'session':
            setSessionId(event.session_id)
            setUtterances({})
            setSpeakers({})
            break
          case 'partial':
            // Partial yang datang terlambat tidak boleh menimpa final.
            setUtterances((prev) => (prev[event.utt_id]?.type === 'final' ? prev : { ...prev, [event.utt_id]: event }))
            break
          case 'final':
            setUtterances((prev) => {
              const next = { ...prev }
              if (event.dropped_reason || !event.text) delete next[event.utt_id] // halusinasi dibuang
              else next[event.utt_id] = event
              return next
            })
            break
          case 'speaker':
            setSpeakers((prev) => {
              const old = prev[event.utt_id]
              if (old?.speaker_final && !event.speaker_final) return prev // label sementara terlambat
              return { ...prev, [event.utt_id]: event }
            })
            break
          case 'profiles':
            setProfiles(event)
            break
          case 'enroll_progress':
            setEnroll(event)
            break
          case 'enroll_done':
            setEnroll(null)
            setNotice({ kind: 'success', text: `Kalibrasi ${event.name} selesai (kualitas ${event.quality.toFixed(2)}).` })
            break
          case 'enroll_error':
            setEnroll(null)
            setNotice({ kind: 'error', text: event.message })
            break
          case 'ack':
            if (!event.ok) setNotice({ kind: 'error', text: event.error })
            break
          default:
            break
        }
      }
    }

    connect()
    return () => {
      closed = true
      clearTimeout(retry)
      ws?.close()
    }
  }, [])

  const send = useCallback((command, payload = {}) => {
    if (wsRef.current?.readyState === WebSocket.OPEN) {
      setNotice(null)
      wsRef.current.send(JSON.stringify({ command, ...payload }))
    }
  }, [])

  const lines = Object.values(utterances)
    .sort((a, b) => a.audio_start - b.audio_start)
    .map((u) => {
      const s = speakers[u.utt_id]
      return { ...u, speaker: s?.speaker ?? null, speaker_final: s?.speaker_final ?? false, speaker_reason: s?.reason }
    })

  return { connected, status, lines, sessionId, profiles, enroll, notice, send }
}
