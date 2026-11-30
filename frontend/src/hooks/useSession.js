import { useCallback, useEffect, useRef, useState } from 'react'

// Koneksi WebSocket ke backend dan state transkrip (format event: Bagian 7.3 requirements).
// utterances disimpan per utt_id supaya event partial menimpa partial sebelumnya,
// lalu digantikan event final untuk utterance yang sama.
export function useSession() {
  const wsRef = useRef(null)
  const [connected, setConnected] = useState(false)
  const [status, setStatus] = useState({ state: 'disconnected', last_latency_s: null, rtf: null })
  const [utterances, setUtterances] = useState({})

  useEffect(() => {
    const protocol = window.location.protocol === 'https:' ? 'wss' : 'ws'
    const ws = new WebSocket(`${protocol}://${window.location.host}/ws`)
    wsRef.current = ws

    ws.onopen = () => setConnected(true)
    ws.onclose = () => {
      setConnected(false)
      setStatus((s) => ({ ...s, state: 'disconnected' }))
    }
    ws.onmessage = (msg) => {
      const event = JSON.parse(msg.data)
      if (event.type === 'status') {
        setStatus(event)
      } else if (event.type === 'partial' || event.type === 'final') {
        setUtterances((prev) => ({ ...prev, [event.utt_id]: event }))
      }
    }
    return () => ws.close()
  }, [])

  const send = useCallback((command, payload = {}) => {
    if (wsRef.current?.readyState === WebSocket.OPEN) {
      wsRef.current.send(JSON.stringify({ command, ...payload }))
    }
  }, [])

  const lines = Object.values(utterances).sort((a, b) => a.audio_start - b.audio_start)
  return { connected, status, lines, send }
}
