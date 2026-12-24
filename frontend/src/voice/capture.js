// Runs on the browser's audio thread: gathers its tiny blocks into about 0.1 s of sound.
class Capture extends AudioWorkletProcessor {
  constructor() {
    super();
    this.block = new Float32Array(Math.round(sampleRate / 10));
    this.filled = 0;
  }
  process([input]) {
    const samples = input[0];
    if (!samples) return true;
    let read = 0;
    while (read < samples.length) {
      const part = samples.subarray(read, read + this.block.length - this.filled);
      this.block.set(part, this.filled);
      this.filled += part.length;
      read += part.length;
      if (this.filled === this.block.length) {
        this.port.postMessage(this.block);
        this.filled = 0;
      }
    }
    return true;
  }
}
registerProcessor('capture', Capture);
