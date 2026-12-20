// Rekam mikrofon di browser dan panggil onChunk(ArrayBuffer) setiap 100 ms
// dengan PCM int16 16 kHz mono. Dipakai untuk sesi rapat dan kalibrasi.
const TARGET_RATE = 16000

// Pemrosesan suara bawaan browser dimatikan supaya audio sama dengan yang dipakai saat uji
// (mikrofon langsung tanpa noise suppression).
const CONSTRAINTS = {
  audio: { channelCount: 1, echoCancellation: false, noiseSuppression: false, autoGainControl: false },
}

async function createGraph(stream, sampleRate) {
  const ctx = sampleRate ? new AudioContext({ sampleRate }) : new AudioContext()
  try {
    await ctx.audioWorklet.addModule('/pcm-worklet.js')
    // Firefox menolak sumber mikrofon jika sample rate AudioContext berbeda dari mikrofon.
    const source = ctx.createMediaStreamSource(stream)
    return { ctx, source }
  } catch (err) {
    ctx.close()
    throw err
  }
}

export async function startMic(onChunk) {
  if (!window.isSecureContext || !navigator.mediaDevices?.getUserMedia) {
    throw new Error('Browser hanya mengizinkan mikrofon di halaman HTTPS atau localhost.')
  }
  let stream
  try {
    stream = await navigator.mediaDevices.getUserMedia(CONSTRAINTS)
  } catch (err) {
    if (err.name === 'NotAllowedError') throw new Error('Izin mikrofon ditolak. Izinkan mikrofon di pengaturan browser.')
    if (err.name === 'NotFoundError') throw new Error('Mikrofon tidak ditemukan.')
    throw err
  }

  let graph
  try {
    graph = await createGraph(stream, TARGET_RATE) // Chrome/Edge: browser yang melakukan resample
  } catch {
    try {
      graph = await createGraph(stream, null) // fallback: resample di worklet
    } catch (err) {
      stream.getTracks().forEach((t) => t.stop())
      throw err
    }
  }

  const { ctx, source } = graph
  const node = new AudioWorkletNode(ctx, 'pcm-worklet', { processorOptions: { targetRate: TARGET_RATE } })
  node.port.onmessage = (e) => onChunk(e.data)
  source.connect(node)
  // Worklet harus tersambung ke destination supaya process() dipanggil. Output-nya hening.
  const mute = ctx.createGain()
  mute.gain.value = 0
  node.connect(mute).connect(ctx.destination)
  if (ctx.state === 'suspended') await ctx.resume()

  return () => {
    node.port.onmessage = null
    source.disconnect()
    node.disconnect()
    stream.getTracks().forEach((t) => t.stop())
    ctx.close()
  }
}
