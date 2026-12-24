import { mandarinVoice } from './commands';

// The recognizer answers up to about a second late, so words count as "being read" a bit longer.
const TAIL_MS = 1200;
// A voice that has not made a sound by now is not going to (none installed, or its server is out
// of reach).
const START_MS = 4000;

/** Reads lines aloud with the device's own voice, one at a time. */
export function createSpeaker() {
  const synth = typeof speechSynthesis === 'undefined' ? null : speechSynthesis;
  // Chrome loads its voices only after the first ask, so ask before the first line.
  synth?.getVoices();
  // Kept until it ends: Chrome drops the end event of an utterance nothing refers to.
  let current: SpeechSynthesisUtterance | null = null;
  let text = '';
  let endedAt = 0;
  function stop() {
    if (current) endedAt = Date.now();
    current = null;
    synth?.cancel();
  }
  return {
    /** `onSound` reports whether this line could be heard, unless another line replaces it. */
    say(line: string, onSound: (audible: boolean) => void) {
      stop();
      if (!synth) return onSound(false);
      const next = new SpeechSynthesisUtterance(line);
      const voice = mandarinVoice(synth.getVoices());
      if (voice) next.voice = voice;
      next.lang = 'zh-CN';
      const silent = setTimeout(() => {
        if (current === next) onSound(false);
      }, START_MS);
      next.onstart = () => {
        clearTimeout(silent);
        if (current === next) onSound(true);
      };
      next.onend = next.onerror = (event: Event) => {
        clearTimeout(silent);
        if (current !== next) return;
        current = null;
        endedAt = Date.now();
        if (event.type === 'error') onSound(false);
      };
      current = next;
      text = line;
      synth.speak(next);
    },
    stop,
    /** What the loudspeaker is saying, or was a moment ago; empty when it is quiet. */
    reading: () => (current || Date.now() - endedAt < TAIL_MS ? text : ''),
  };
}
