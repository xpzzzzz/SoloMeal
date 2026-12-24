import captureUrl from './capture.js?url&no-inline';
import type { VoiceCommand } from './commands';
import type { WorkerMessage } from './worker';

export type MicProblem = 'insecure' | 'denied' | 'missing' | 'failed';
export class MicError extends Error {
  constructor(public problem: MicProblem) {
    super(problem);
  }
}

async function openMicrophone() {
  // Browsers hide the microphone from pages that are neither HTTPS nor on this computer.
  if (!navigator.mediaDevices?.getUserMedia)
    throw new MicError(window.isSecureContext ? 'missing' : 'insecure');
  try {
    return await navigator.mediaDevices.getUserMedia({
      audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true },
    });
  } catch (error) {
    const name = (error as DOMException).name;
    if (name === 'NotAllowedError' || name === 'SecurityError') throw new MicError('denied');
    throw new MicError(name === 'NotFoundError' ? 'missing' : 'failed');
  }
}

/**
 * Opens the microphone and reports each command heard until `signal` aborts. Resolves once it is
 * listening; `onLost` tells that the microphone or the recognizer stopped later on.
 */
export async function listen(
  onHeard: (command: VoiceCommand) => void,
  onLost: () => void,
  signal: AbortSignal,
) {
  const stream = await openMicrophone();
  const context = new AudioContext();
  const worker = new Worker(new URL('./worker.ts', import.meta.url), { type: 'module' });
  const close = () => {
    stream.getTracks().forEach((track) => track.stop());
    worker.terminate();
    void context.close().catch(() => {});
  };
  if (signal.aborted) return close();
  signal.addEventListener('abort', close, { once: true });
  try {
    await context.audioWorklet.addModule(captureUrl);
    await new Promise<void>((resolve, reject) => {
      worker.onerror = () => reject(new MicError('failed'));
      worker.onmessage = ({ data }: MessageEvent<WorkerMessage>) =>
        'ready' in data ? resolve() : reject(new MicError('failed'));
      signal.addEventListener('abort', () => resolve(), { once: true });
      worker.postMessage({ sampleRate: context.sampleRate });
    });
    if (signal.aborted) return;
    const lost = () => {
      if (signal.aborted) return;
      close();
      onLost();
    };
    worker.onerror = lost;
    stream.getAudioTracks()[0].addEventListener('ended', lost);
    worker.onmessage = ({ data }: MessageEvent<WorkerMessage>) => {
      if ('heard' in data && !signal.aborted) onHeard(data.heard as VoiceCommand);
    };
    const capture = new AudioWorkletNode(context, 'capture', {
      numberOfOutputs: 0,
      channelCount: 1,
      channelCountMode: 'explicit',
    });
    capture.port.onmessage = ({ data }) => worker.postMessage(data);
    context.createMediaStreamSource(stream).connect(capture);
    await context.resume();
  } catch (error) {
    close();
    // Leaving cooking mode closes everything under a start that is still running: not a problem.
    if (!signal.aborted) throw error instanceof MicError ? error : new MicError('failed');
  }
}
