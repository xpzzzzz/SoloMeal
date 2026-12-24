import { DurationEditor } from './CookingMode';
import { cookedAtText, newestFirst } from './homeText';
import type { Api, Cook, Perform } from './kitchen';
import { RecipeArt } from './ui';

// 用餐记录: completed and retracted meals, with duration edits and undo.
export default function HistoryPage({
  meals,
  busy,
  api,
  mutation,
  perform,
  refresh,
  onDurationSaved,
}: {
  meals: Cook[];
  busy: boolean;
  api: Api;
  mutation: (path: string, body?: unknown, method?: string) => Promise<any>;
  perform: Perform;
  refresh: () => Promise<void>;
  onDurationSaved: (id: string, data: Partial<Cook>) => void;
}) {
  return (
    <section className="panel">
      {meals.length === 0 ? (
        <div className="empty">
          <h2>还没有用餐记录</h2>
        </div>
      ) : (
        newestFirst(meals).map((h) => (
          <div className="history-row" id={'meal-' + h.id} tabIndex={-1} key={h.id}>
            <RecipeArt
              dish={h.recipe.name}
              names={(h.recipe.ingredients || []).map((i) => i.name).join('、')}
              compact
            />
            <div>
              <h3>{h.recipe.name}</h3>
              <small>
                {cookedAtText(h.created_at) && cookedAtText(h.created_at) + ' · '}
                {h.servings} 人份 · {h.status === 'retracted' ? '已撤销' : '已完成'}
                {h.actual_minutes !== null && ' · ' + h.actual_minutes + ' 分钟'}
              </small>
              {h.status === 'completed' && (
                <DurationEditor
                  key={h.id}
                  record={h}
                  api={api}
                  onSaved={(data) => onDurationSaved(h.id, data)}
                />
              )}
            </div>
            <button
              className="secondary"
              disabled={busy || h.status === 'retracted'}
              onClick={() => {
                if (window.confirm('撤销本次用餐，并恢复对应食材数量？'))
                  void perform(async () => {
                    await mutation('/cooking/' + h.id + '/undo');
                    await refresh();
                  });
              }}
            >
              撤销并恢复食材
            </button>
          </div>
        ))
      )}
    </section>
  );
}
