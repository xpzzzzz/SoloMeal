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
      <p>打开以后可以：</p>
      <ul>
        <li>记下每天吃了什么：做过的饭、库存里直接吃的、参考食物或包装食品。</li>
        <li>对照每日参考值，看蛋白质、蔬菜、膳食纤维还差多少，钠有没有超。</li>
        <li>推荐时多一个「补营养」场景，按今天还差的营养给菜加分。</li>
      </ul>
      <p className="muted">
        数值按参考数据估算，只作日常参考，不是医疗或营养建议。不打开的话，其他功能都不受影响。
      </p>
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
