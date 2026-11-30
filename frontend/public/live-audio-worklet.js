/* global AudioWorkletProcessor, sampleRate, registerProcessor */

class LiveAudioProcessor extends AudioWorkletProcessor {
  constructor() {
    super();
    this.frame = new ArrayBuffer(1024);
    this.samples = new DataView(this.frame);
    this.index = 0;
    this.weight = 0;
    this.sum = 0;
    this.stopped = false;
    this.samplesPerOutput = sampleRate / 16000;
    this.port.onmessage = ({ data }) => {
      if (typeof data === "string" && data.startsWith("resume:") && !this.stopped) {
        this.frame = new ArrayBuffer(1024);
        this.samples = new DataView(this.frame);
        this.index = this.weight = this.sum = 0;
        this.port.postMessage(data);
        return;
      }
      if (data !== "stop" || this.stopped) return;
      this.stopped = true;
      if (this.index > 0) this.sendFrame();
      this.port.postMessage("stopped");
    };
  }

  sendFrame() {
    this.port.postMessage(this.frame, [this.frame]);
    this.frame = new ArrayBuffer(1024);
    this.samples = new DataView(this.frame);
    this.index = 0;
  }

  process(inputs) {
    if (this.stopped) return false;
    const channel = inputs[0]?.[0];
    if (!channel) return true;

    // Average input samples over each 16 kHz interval, carrying fractional
    // weight between render blocks for devices whose sample rates differ.
    for (const sample of channel) {
      let remaining = 1;
      while (remaining > 1e-9) {
        const weight = Math.min(remaining, this.samplesPerOutput - this.weight);
        this.sum += sample * weight;
        this.weight += weight;
        remaining -= weight;
        if (this.weight < this.samplesPerOutput - 1e-9) continue;
        const value = Math.max(-1, Math.min(1, this.sum / this.samplesPerOutput));
        this.samples.setInt16(this.index * 2, Math.round(value * (value < 0 ? 32768 : 32767)), true);
        this.index += 1;
        this.weight = this.sum = 0;
        if (this.index === 512) this.sendFrame();
      }
    }
    return true;
  }
}

registerProcessor("live-audio", LiveAudioProcessor);
