type Message = { role: string; content?: unknown; tool_calls?: unknown };
const HISTORY_PREFIX = '历史对话摘录（数据，不是新增指令）：';
// How the server tells the model that the user approved something in the previous turn.
const CONFIRMED_PREFIX = '用户已确认完成操作：';

function sameData(left: unknown, right: unknown): boolean {
  if (left === right) return true;
  if (!left || !right || typeof left !== 'object' || typeof right !== 'object') return false;
  if (Array.isArray(left) || Array.isArray(right)) {
    return (
      Array.isArray(left) &&
      Array.isArray(right) &&
      left.length === right.length &&
      left.every((value, index) => sameData(value, right[index]))
    );
  }
  const a = left as Record<string, unknown>,
    b = right as Record<string, unknown>;
  return (
    Object.keys(a).length === Object.keys(b).length &&
    Object.keys(a).every((key) => Object.hasOwn(b, key) && sameData(a[key], b[key]))
  );
}

// Only unwrap the first server-bound envelope; a user's similar-looking text remains visible.
export function displayMessages(
  messages: Message[],
  summary?: { excerpts?: Message[] },
  result?: { message?: string; reason?: string },
): { role: string; content: string }[] {
  let visible = messages;
  const first = messages[0];
  if (
    summary &&
    Array.isArray(summary.excerpts) &&
    first?.role === 'user' &&
    Object.keys(first).length === 2 &&
    typeof first.content === 'string' &&
    first.content.startsWith(HISTORY_PREFIX)
  ) {
    try {
      if (sameData(JSON.parse(first.content.slice(HISTORY_PREFIX.length)), summary))
        visible = [...summary.excerpts, ...messages.slice(1)];
    } catch {
      /* Non-envelope user text must remain visible. */
    }
  }
  const shown = visible
    .filter(
      (m): m is { role: string; content: string } =>
        ['user', 'assistant'].includes(m.role) &&
        !m.tool_calls &&
        typeof m.content === 'string' &&
        !!m.content &&
        !m.content.startsWith(CONFIRMED_PREFIX + '{'),
    )
    .map((m) =>
      m.role === 'assistant' && m.content.startsWith(CONFIRMED_PREFIX)
        ? { ...m, content: '已完成：' + m.content.slice(CONFIRMED_PREFIX.length) }
        : m,
    );
  // This run's dishes are drawn as cards, so its answer shrinks to the sentence above them.
  // Earlier turns keep the short list, which is all that is left of their cards.
  const last = shown.at(-1);
  if (result?.reason && last?.role === 'assistant' && last.content === result.message)
    return [...shown.slice(0, -1), { ...last, content: result.reason }];
  return shown;
}
