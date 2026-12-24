import type { Starter } from './kitchen';

// The home dishes that come with the app. A kitchen from before them is offered the whole set
// above its own recipes; one that has them can get back, from a fold below, what it deleted.
export default function StarterRecipes({
  starter,
  place,
  busy,
  onAdd,
}: {
  starter: Starter | null;
  place: 'above' | 'below';
  busy: boolean;
  onAdd: () => void;
}) {
  if (!starter?.missing || (place === 'above') === starter.installed) return null;
  if (place === 'above')
    return (
      <section className="panel starter-panel">
        <h2>{starter.missing} 道常见家常菜</h2>
        <p className="muted">都是一人份，你自己的菜谱不会变。</p>
        <button disabled={busy} onClick={onAdd}>
          加入我的菜谱
        </button>
      </section>
    );
  return (
    <details className="panel starter-panel">
      <summary>找回自带菜谱</summary>
      <p className="muted">有 {starter.missing} 道已经不在菜谱里。</p>
      <button className="secondary" disabled={busy} onClick={onAdd}>
        加回来
      </button>
    </details>
  );
}
