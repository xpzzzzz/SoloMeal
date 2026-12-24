import { useCallback, useEffect, useRef, useState } from 'react';
import { isOwnVoice, SHOWN_PHRASES, type VoiceCommand } from './commands';
import { listen, MicError, type MicProblem } from './listener';
import { createSpeaker } from './speaker';

const SETTING = 'solomeal:voice';
const micText: Record<MicProblem, string> = {
  insecure: '这个网址用不了麦克风，只能念步骤',
  denied: '没有麦克风权限，只能念步骤',
  missing: '没找到麦克风，只能念步骤',
  failed: '听不了口令，只能念步骤',
};
function remembered() {
  try {
    return localStorage.getItem(SETTING) === 'on';
  } catch {
    return false;
  }
}

/**
 * Hands-free cooking: reads lines aloud and listens for commands while `active`. The switch is
 * remembered on this device, so the next dish starts with it on.
 */
export function useVoice(active: boolean, onCommand: (command: VoiceCommand) => void) {
  const [wanted, setWanted] = useState(remembered);
  const [listening, setListening] = useState<'starting' | 'on' | MicProblem>('starting');
  const [audible, setAudible] = useState(true);
  const [speaker] = useState(createSpeaker);
  const handler = useRef(onCommand);
  handler.current = onCommand;
  const on = active && wanted;

  useEffect(() => {
    if (!on) return;
    const stop = new AbortController();
    setListening('starting');
    listen(
      (command) => {
        if (!isOwnVoice(command, speaker.reading())) handler.current(command);
      },
      () => setListening('failed'),
      stop.signal,
    ).then(
      () => {
        if (!stop.signal.aborted) setListening('on');
      },
      (error) => {
        if (!stop.signal.aborted)
          setListening(error instanceof MicError ? error.problem : 'failed');
      },
    );
    return () => {
      stop.abort();
      speaker.stop();
    };
  }, [on, speaker]);

  // A phone that locks its screen also stops listening. The lock is lost whenever the page is hidden.
  useEffect(() => {
    if (!on || !('wakeLock' in navigator)) return;
    let lock: WakeLockSentinel | undefined;
    let left = false;
    const keepAwake = () => {
      if (document.visibilityState !== 'visible') return;
      navigator.wakeLock.request('screen').then(
        (held) => {
          if (left) void held.release();
          else lock = held;
        },
        () => {
          /* Battery saver can refuse it; voice still works while the screen is on. */
        },
      );
    };
    keepAwake();
    document.addEventListener('visibilitychange', keepAwake);
    return () => {
      left = true;
      document.removeEventListener('visibilitychange', keepAwake);
      void lock?.release();
    };
  }, [on]);

  const toggle = useCallback(() => {
    setWanted((was) => {
      try {
        localStorage.setItem(SETTING, was ? 'off' : 'on');
      } catch {
        /* Not remembered next time; it still works now. */
      }
      return !was;
    });
  }, []);
  const say = useCallback((line: string) => speaker.say(line, setAudible), [speaker]);
  const microphone =
    listening === 'starting'
      ? '正在准备…'
      : listening === 'on'
        ? `在听：${SHOWN_PHRASES.join(' · ')}`
        : micText[listening];
  return {
    on,
    say,
    toggle,
    status: audible ? microphone : `${microphone}；这台设备念不出中文`,
  };
}
