import type { Api, Perform } from './kitchen';

// 营养 while the assistant is off: what it does, and one press to turn it on with the targets
// already stored (the general adult reference values unless the person chose their own).
export default function NutritionIntro({
  api,
  mutation,
  perform,
  busy,
  onEnabled,
  onSettings,
}: {
  api: Api;
  mutation: (path: string, body?: unknown, method?: string) => Promise<any>;
  perform: Perform;
  busy: boolean;
  onEnabled: (profile: { enabled: boolean; hide_energy: boolean }) => void;
  onSettings: () => void;
}) {
  return (
    <section className="panel nutrition-intro">
      <h2>营养助手还没打开</h2>
      <p>记下每天吃了什么，看还差哪些营养，推荐时帮你补上。</p>
      <p className="muted">数值是估算，不是医疗建议。</p>
      <div className="row">
        <button
          disabled={busy}
          onClick={() =>
            void perform(async () => {
              const stored = await api('/nutrition/profile');
              const saved = await mutation(
                '/nutrition/profile',
                {
                  enabled: true,
                  template: stored.template,
                  targets: stored.template === 'custom' ? stored.targets : null,
                  focus: stored.focus,
                  hide_energy: stored.hide_energy,
                  remind_gap: stored.remind_gap,
                  expected_version: stored.version,
                },
                'PUT',
              );
              onEnabled(saved);
            })
          }
        >
          打开营养助手
        </button>
        <button className="secondary" onClick={onSettings}>
          先看看目标设置
        </button>
      </div>
    </section>
  );
}
