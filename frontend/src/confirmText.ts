// What the confirmation card says before the assistant changes the kitchen: everything that will
// be written, in the words the other pages use, so a wrong amount, place or day is seen in time.
// The unit tests run the compiled files in Node, which needs the extension.
import { cookedAtText } from './homeText.js';
import { placeText } from './inventoryText.js';

const UNITS: Record<string, string> = { g: '克', ml: '毫升', piece: '个' };

function amount(quantity: unknown, unit: string): string {
  return `${Number(quantity)} ${UNITS[unit] || unit}`;
}

export function confirmLines(preview: Record<string, any>, now = new Date()): string[] {
  const cooked = cookedAtText(preview.cooked_at, now);
  const lines = [
    [preview.name, preview.servings && `${preview.servings} 人份`, cooked && `${cooked} 做的`]
      .filter(Boolean)
      .join(' · '),
  ];
  if (preview.quantity)
    lines.push(
      [
        `入库 ${amount(preview.quantity, preview.unit)}`,
        `放${placeText(preview.location)}`,
        preview.expires_on ? `${preview.expires_on} 到期` : '没有记到期日',
      ].join(' · '),
    );
  for (const line of preview.ingredients || [])
    lines.push(
      `${line.name} · ${amount(line.quantity, line.unit)}` +
        (line.archived ? '（恢复数量后仍保持归档）' : ''),
    );
  // Foods of the same message that this confirmation leaves out.
  if (preview.note) lines.push(preview.note);
  return lines;
}
