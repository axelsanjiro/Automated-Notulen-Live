import { useCallback, useEffect, useRef, useState } from 'react'

// Koneksi WebSocket ke backend dan state transkrip (format event: Bagian 7.3 requirements).
// utterances disimpan per utt_id: event partial menimpa partial sebelumnya,
// lalu digantikan event final untuk utterance yang sama.
export function useSession() {
  const wsRef = useRef(null)
  const [connected, setConnected] = useState(false)
  const [status, setStatus] = useState({ state: 'disconnected', last_latency_s: null, rtf: null })
  const [utterances, setUtterances] = useState({})
  const [sessionId, setSessionId] = useState(null)
  const [error, setError] = useState(null)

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
            if (event.state === 'error') setError(event.message)
            break
          case 'session':
            setSessionId(event.session_id)
            setUtterances({})
            break
          case 'partial':
            setUtterances((prev) => ({ ...prev, [event.utt_id]: event }))
            break
          case 'final':
            setUtterances((prev) => {
              const next = { ...prev }
              if (event.dropped_reason || !event.text) delete next[event.utt_id] // halusinasi dibuang
              else next[event.utt_id] = event
              return next
            })
            break
          case 'ack':
            setError(event.ok ? null : event.error)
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
      wsRef.current.send(JSON.stringify({ command, ...payload }))
    }
  }, [])

  const lines = Object.values(utterances).sort((a, b) => a.audio_start - b.audio_start)
  return { connected, status, lines, sessionId, error, send }
}
