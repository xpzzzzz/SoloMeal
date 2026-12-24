// What the cook can say while cooking, and what the app reads aloud. No browser APIs in here, so
// all of it is unit-tested.
export type VoiceCommand = 'next' | 'previous' | 'repeat' | 'ingredients';

// Tokens are the recognizer's own units: pinyin split into initial and toned final. 一 is listed
// both as written (yī) and as spoken before a falling tone (yí).
const spellings = (before: string, after: string) => [
  `${before} y í ${after}`,
  `${before} y ī ${after}`,
];
export const PHRASES: { command: VoiceCommand; text: string; tokens: string[] }[] = [
  { command: 'next', text: '下一步', tokens: spellings('x ià', 'b ù') },
  { command: 'previous', text: '上一步', tokens: spellings('sh àng', 'b ù') },
  { command: 'repeat', text: '再说一遍', tokens: spellings('z ài sh uō', 'b iàn') },
  { command: 'repeat', text: '再念一遍', tokens: spellings('z ài n iàn', 'b iàn') },
  { command: 'repeat', text: '重复一遍', tokens: spellings('ch óng f ù', 'b iàn') },
  { command: 'ingredients', text: '用料', tokens: ['y òng l iào'] },
  { command: 'ingredients', text: '要放什么', tokens: ['y ào f àng sh én m e'] },
];
// The page names one way to say each command; the others work as well.
export const SHOWN_PHRASES = ['下一步', '上一步', '再说一遍', '用料'];

// Text that sounds enough like a command to set it off: "下一锅" is taken for "下一步".
const ECHOES: Record<VoiceCommand, string[]> = {
  next: ['下一'],
  previous: ['上一'],
  repeat: ['再说', '再念', '重复'],
  ingredients: ['用料', '用量', '要放'],
};
/** The microphone also hears the app reading. A command inside that text is not the cook's. */
export function isOwnVoice(command: VoiceCommand, reading: string) {
  return ECHOES[command].some((echo) => reading.includes(echo));
}

/** Rewrites what a speech voice gets wrong: "5-8 分钟" is a range, not "5 minus 8". */
export function speakable(text: string) {
  return text
    .replace(/(\d)\s*[-–—~～]\s*(?=\d)/g, '$1到')
    .replace(/\s*(?:℃|°C)/gi, '度')
    .replace(/(\d)\s*(kg|ml|g|l)(?![a-z])/gi, (_, digit: string, unit: string) => {
      const names: Record<string, string> = { kg: '千克', ml: '毫升', g: '克', l: '升' };
      return digit + names[unit.toLowerCase()];
    });
}

export function stepLine(steps: string[], index: number) {
  return `第${index + 1}步。${speakable(steps[index] ?? '')}`;
}

export const LAST_STEP_LINE = '步骤都念完了。做好以后，在屏幕上点做完了。';

export function ingredientLine(items: { name: string; amount: string }[]) {
  return `要准备：${items.map((i) => speakable(`${i.name}${i.amount}`)).join('，')}。`;
}

type VoiceLike = { lang: string; name: string; localService: boolean };
/**
 * The best Mandarin voice of this device. One that runs on the device comes first; Chrome's own
 * "Google" voices come last, because they need Google's servers.
 */
export function mandarinVoice<T extends VoiceLike>(voices: T[]): T | undefined {
  const rank = (v: T) => (v.localService ? 0 : /google/i.test(v.name) ? 2 : 1);
  return voices
    .filter((v) => /^(zh|cmn)\b/i.test(v.lang.replace('_', '-')) && !/HK|TW|yue/i.test(v.lang))
    .sort((a, b) => rank(a) - rank(b))[0];
}
