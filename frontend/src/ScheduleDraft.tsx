import { useEffect, useState } from 'react';
import ArrangedMeals from './ArrangedMeals';
import type { Api } from './kitchen';
import { billText, draftBody, keptAs, type Draft } from './scheduleText';

// What the assistant worked out for the coming meals. It counts once the person agrees; until then
// it can be talked about and changed in the conversation.
export default function ScheduleDraft({
  draft,
  busy,
  latest,
  api,
  onSave,
  onOpen,
}: {
  draft: Draft;
  busy: boolean;
  // Whether this is the end of the conversation; an earlier draft was replaced by a later one.
  latest: boolean;
  api: Api;
  onSave: (body: unknown) => Promise<void>;
  onOpen: () => void;
}) {
  const [state, setState] = useState<'unknown' | 'open' | 'saved' | 'past'>('unknown');
  useEffect(() => {
    let active = true;
    // Opened again later, the arrangement may have been saved or changed on the home page since.
    void api('/schedule').then(
      (now) =>
        active &&
        setState(
          now.version === draft.base_version ? 'open' : keptAs(draft, now) ? 'saved' : 'past',
        ),
      () => active && setState('open'),
    );
    return () => {
      active = false;
    };
  }, [draft]);
  return (
    <section className="schedule-draft" aria-label="排好的饭">
      <ArrangedMeals meals={draft.meals} today={draft.as_of} />
      <p className="schedule-bill">{billText(draft.shopping, draft.budget)}</p>
      {state === 'open' && latest && (
        <button
          disabled={busy}
          onClick={() =>
            void onSave(draftBody(draft)).then(
              () => setState('saved'),
              () => undefined,
            )
          }
        >
          就这么安排
        </button>
      )}
      {(state === 'saved' || state === 'past') && (
        <p role="status">
          {state === 'saved' ? '安排好了。' : '后来又改过安排。'}
          <button className="text-button" onClick={onOpen}>
            去「今天」看
          </button>
        </p>
      )}
    </section>
  );
}
