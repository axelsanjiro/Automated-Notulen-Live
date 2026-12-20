import { useCallback, useEffect, useRef, useState } from 'react'
import { startMic } from './micCapture'

// Kode close WebSocket dari backend (app/server.py).
const WS_UNAUTHORIZED = 4401
const WS_BUSY = 4409

// Koneksi WebSocket ke backend dan state aplikasi (format event: Bagian 7.3 requirements).
// - utterances: teks per utt_id. Partial menimpa partial sebelumnya, lalu diganti final.
// - speakers  : label pembicara per utt_id (event "speaker" datang terpisah dari teks).
// - Audio direkam di browser dan dikirim sebagai frame biner selama sesi atau kalibrasi berjalan.
export function useSession() {
  const wsRef = useRef(null)
  const micStopRef = useRef(null)
  const [ready, setReady] = useState(false) // id browser (cookie) sudah ada
  const [busy, setBusy] = useState(false)
  const [connected, setConnected] = useState(false)
  const [status, setStatus] = useState({ state: 'disconnected', last_latency_s: null, rtf: null })
  const [utterances, setUtterances] = useState({})
  const [speakers, setSpeakers] = useState({})
  const [sessionId, setSessionId] = useState(null)
  const [profiles, setProfiles] = useState({ profiles: [], similar: [] })
  const [enroll, setEnroll] = useState(null) // {name, elapsed, target, level_db} saat kalibrasi
  const [notice, setNotice] = useState(null) // {kind: 'error'|'success', text}

  const stopMic = useCallback(() => {
    micStopRef.current?.()
    micStopRef.current = null
  }, [])

  // Mode publik: server memberi browser ini id acak lewat cookie, dipakai untuk memisahkan data per pengunjung.
  useEffect(() => {
    if (ready) return
    fetch('/api/client', { method: 'POST' })
      .catch(() => null) // backend mati: biarkan WebSocket yang melaporkan
      .finally(() => setReady(true))
  }, [ready])

  useEffect(() => {
    if (!ready) return undefined
    let ws
    let retry
    let closed = false

    const connect = () => {
      const protocol = window.location.protocol === 'https:' ? 'wss' : 'ws'
      ws = new WebSocket(`${protocol}://${window.location.host}/ws`)
      wsRef.current = ws

      ws.onopen = () => {
        setConnected(true)
        setBusy(false)
      }
      ws.onclose = (e) => {
        setConnected(false)
        stopMic()
        setEnroll(null)
        setStatus((s) => ({ ...s, state: 'disconnected' }))
        if (e.code === WS_UNAUTHORIZED) {
          // Cookie hilang atau kedaluwarsa: minta id baru lalu sambung ulang.
          if (!closed) retry = setTimeout(() => setReady(false), 2000)
          return
        }
        setBusy(e.code === WS_BUSY)
        if (!closed) retry = setTimeout(connect, e.code === WS_BUSY ? 5000 : 2000)
      }
      ws.onmessage = (msg) => {
        const event = JSON.parse(msg.data)
        switch (event.type) {
          case 'status':
            setStatus(event)
            if (['stopped', 'idle', 'error'].includes(event.state)) stopMic()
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
            stopMic()
            setEnroll(null)
            setNotice({ kind: 'success', text: `Kalibrasi ${event.name} selesai (kualitas ${event.quality.toFixed(2)}).` })
            break
          case 'enroll_error':
            stopMic()
            setEnroll(null)
            setNotice({ kind: 'error', text: event.message })
            break
          case 'ack':
            if (!event.ok) {
              if (event.command === 'start' || event.command === 'enroll') stopMic()
              setNotice({ kind: 'error', text: event.error })
            }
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
      stopMic()
      ws?.close()
    }
  }, [ready, stopMic])

  const send = useCallback((command, payload = {}) => {
    if (wsRef.current?.readyState === WebSocket.OPEN) {
      setNotice(null)
      wsRef.current.send(JSON.stringify({ command, ...payload }))
      return true
    }
    return false
  }, [])

  // Nyalakan mikrofon browser, kirim perintah, lalu alirkan audio ke server.
  const sendWithMic = useCallback(async (command, payload) => {
    setNotice(null)
    stopMic()
    let sending = false
    try {
      micStopRef.current = await startMic((chunk) => {
        const ws = wsRef.current
        if (sending && ws?.readyState === WebSocket.OPEN) ws.send(chunk)
      })
    } catch (err) {
      setNotice({ kind: 'error', text: err.message })
      return
    }
    if (send(command, { ...payload, source: 'browser' })) sending = true
    else stopMic()
  }, [send, stopMic])

  const startSession = useCallback((participants) => sendWithMic('start', { participants }), [sendWithMic])
  const startEnroll = useCallback((name, seconds) => sendWithMic('enroll', { name, seconds }), [sendWithMic])

  const lines = Object.values(utterances)
    .sort((a, b) => a.audio_start - b.audio_start)
    .map((u) => {
      const s = speakers[u.utt_id]
      return { ...u, speaker: s?.speaker ?? null, speaker_final: s?.speaker_final ?? false, speaker_reason: s?.reason }
    })

  return {
    ready, busy, connected, status, lines, sessionId, profiles, enroll, notice,
    send, startSession, startEnroll,
  }
}
