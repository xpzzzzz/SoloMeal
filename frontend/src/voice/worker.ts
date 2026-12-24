// Listens for the fixed phrases on this device. Sound never leaves the browser.
import { createKeywordSpotter, initKWSModule } from '@sherpaw/kws/core';
import { PHRASES } from './commands';
import encoder from './model/encoder.onnx?url';
import decoder from './model/decoder.onnx?url';
import joiner from './model/joiner.onnx?url';
import tokens from './model/tokens.txt?url';

export type WorkerMessage = { ready: true } | { heard: string } | { failed: string };
const send = (message: WorkerMessage) => self.postMessage(message);

async function start(sampleRate: number) {
  const files = { encoder, decoder, joiner, tokens };
  const module = await initKWSModule();
  await Promise.all(
    Object.entries(files).map(async ([name, url]) => {
      const response = await fetch(url);
      if (!response.ok) throw new Error(`${name}: HTTP ${response.status}`);
      module.FS.writeFile('/' + name, new Uint8Array(await response.arrayBuffer()));
    }),
  );
  const spotter = createKeywordSpotter(module, {
    model: { encoder: '/encoder', decoder: '/decoder', joiner: '/joiner', tokens: '/tokens' },
    keywords: PHRASES.map((p) => ({
      label: p.command,
      matches: p.tokens.map((t) => ({ tokens: t.split(' ') })),
      // Chosen in docs/validation/voice-cooking-1224.md: a higher score hears a little more in
      // noise, but takes "下一个" for "下一步" far more often.
      score: 1,
      threshold: 0.15,
    })),
  });
  self.onmessage = ({ data }: MessageEvent<Float32Array>) => {
    // The recognizer refuses samples outside [-1, 1], which a loud kitchen can produce.
    const samples = data.map((s) => Math.max(-1, Math.min(1, s || 0)));
    for (const hit of spotter.processAudio(samples, sampleRate)) send({ heard: hit.label });
  };
  send({ ready: true });
}

self.onmessage = ({ data }: MessageEvent<{ sampleRate: number }>) => {
  start(data.sampleRate).catch((error) => send({ failed: String(error) }));
};
