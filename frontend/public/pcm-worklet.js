// AudioWorklet: ubah audio mikrofon menjadi PCM int16 16 kHz mono, lalu kirim
// potongan 100 ms ke main thread. Jika AudioContext sudah berjalan di 16 kHz,
// sampel langsung diteruskan. Jika tidak (misalnya Firefox di 48 kHz),
// sampel dirata-rata per periode output (decimator box-filter sederhana).
class PcmWorklet extends AudioWorkletProcessor {
  constructor(options) {
    super()
    this.targetRate = options.processorOptions?.targetRate ?? 16000
    this.ratio = sampleRate / this.targetRate // sampleRate = global milik AudioWorkletGlobalScope
    this.chunk = new Int16Array(this.targetRate / 10)
    this.filled = 0
    this.acc = 0
    this.count = 0
    this.pos = 0 // posisi input relatif terhadap batas output berikutnya
  }

  push(sample) {
    const s = Math.max(-1, Math.min(1, sample))
    this.chunk[this.filled++] = s < 0 ? s * 0x8000 : s * 0x7fff
    if (this.filled === this.chunk.length) {
      this.port.postMessage(this.chunk.buffer, [this.chunk.buffer])
      this.chunk = new Int16Array(this.targetRate / 10)
      this.filled = 0
    }
  }

  process(inputs) {
    const input = inputs[0]?.[0]
    if (!input) return true
    if (this.ratio === 1) {
      for (let i = 0; i < input.length; i++) this.push(input[i])
      return true
    }
    for (let i = 0; i < input.length; i++) {
      this.acc += input[i]
      this.count++
      this.pos++
      if (this.pos >= this.ratio) {
        this.push(this.acc / this.count)
        this.acc = 0
        this.count = 0
        this.pos -= this.ratio
      }
    }
    return true
  }
}

registerProcessor('pcm-worklet', PcmWorklet)
