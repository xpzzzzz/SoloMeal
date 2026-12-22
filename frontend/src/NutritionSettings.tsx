import { useEffect, useRef, useState } from 'react';
import type { Api, Perform } from './kitchen';
import { label, MAX_FOCUS, TARGET_KEYS, targetText, unitOf } from './nutritionText';

type Target = { kind: 'min' | 'max' | 'around'; value: string };
export type Profile = {
  enabled: boolean;
  template: 'nrv' | 'custom';
  source: string;
  targets: Record<string, Target>;
  focus: string[];
  hide_energy: boolean;
  remind_gap: boolean;
  version: number;
};

const KINDS: [Target['kind'], string][] = [
  ['min', '至少'],
  ['max', '不超过'],
  ['around', '约'],
];

// 厨房偏好 → 营养目标. Off by default; turning it on adds the 营养 page and the home block.
export default function NutritionSettings({
  api,
  mutation,
  perform,
  busy,
  onSaved,
}: {
  api: Api;
  mutation: (path: string, body?: unknown, method?: string) => Promise<any>;
  perform: Perform;
  busy: boolean;
  onSaved: (profile: Profile) => void;
}) {
  const [profile, setProfile] = useState<Profile | null>(null);
  const [draft, setDraft] = useState<Profile | null>(null);
  const [notice, setNotice] = useState('');
  const edited = useRef(false);
  const edit = (next: Profile) => {
    edited.current = true;
    setDraft(next);
  };
  useEffect(() => {
    void perform(async () => {
      const stored: Profile = await api('/nutrition/profile');
      setProfile(stored);
      if (!edited.current) setDraft(stored);
    });
  }, []);
  if (!draft || !profile) return null;
  const custom = draft.template === 'custom';
  function toggleFocus(key: string) {
    if (!draft) return;
    const focus = draft.focus.includes(key)
      ? draft.focus.filter((k) => k !== key)
      : [...draft.focus, key];
    if (focus.length && focus.length <= MAX_FOCUS) edit({ ...draft, focus });
  }
  function setTarget(key: string, next: Target | null) {
    if (!draft) return;
    const targets = { ...draft.targets };
    if (next) targets[key] = next;
    else delete targets[key];
    edit({ ...draft, targets });
  }
  return (
    <section className="panel nutrition-settings">
      <h2>营养目标</h2>
      <p className="muted">
        按食材的参考数据估算每天吃了多少营养，只作日常参考，不是医疗或营养建议。打开后「营养」页会显示每天的记录和进度。
      </p>
      <form
        onSubmit={(e) => {
          e.preventDefault();
          void perform(async () => {
            const saved: Profile = await mutation(
              '/nutrition/profile',
              {
                enabled: draft.enabled,
                template: draft.template,
                targets: custom ? draft.targets : null,
                focus: draft.focus,
                hide_energy: draft.hide_energy,
                remind_gap: draft.remind_gap,
                expected_version: profile.version,
              },
              'PUT',
            );
            edited.current = false;
            setProfile(saved);
            setDraft(saved);
            setNotice('营养目标已保存');
            onSaved(saved);
          });
        }}
      >
        <label className="check-label">
          <input
            type="checkbox"
            checked={draft.enabled}
            onChange={(e) => edit({ ...draft, enabled: e.target.checked })}
          />
          打开营养助手
        </label>
        <fieldset>
          <legend>目标来源</legend>
          <label className="check-label">
            <input
              type="radio"
              name="nutrition-template"
              checked={!custom}
              onChange={() => edit({ ...draft, template: 'nrv' })}
            />
            通用成人参考值（不需要填个人信息）
          </label>
          <label className="check-label">
            <input
              type="radio"
              name="nutrition-template"
              checked={custom}
              onChange={() =>
                edit({
                  ...draft,
                  template: 'custom',
                  targets: Object.keys(draft.targets).length ? draft.targets : profile.targets,
                })
              }
            />
            自定义每一项
          </label>
          {!custom && <p className="footnote">{profile.template === 'nrv' && profile.source}</p>}
        </fieldset>
        <fieldset>
          <legend>
            首页关注项（最多 {MAX_FOCUS} 项，已选 {draft.focus.length} 项）
          </legend>
          <div className="nutrition-target-grid">
            {TARGET_KEYS.map((key) => {
              const target = draft.targets[key];
              return (
                <div className="nutrition-target-row" key={key}>
                  <label className="check-label">
                    <input
                      type="checkbox"
                      aria-label={'关注' + label(key)}
                      checked={draft.focus.includes(key)}
                      disabled={!draft.focus.includes(key) && draft.focus.length >= MAX_FOCUS}
                      onChange={() => toggleFocus(key)}
                    />
                    {label(key)}
                  </label>
                  {custom ? (
                    <span className="row">
                      <select
                        aria-label={label(key) + '目标类型'}
                        value={target?.kind || ''}
                        onChange={(e) =>
                          setTarget(
                            key,
                            e.target.value
                              ? {
                                  kind: e.target.value as Target['kind'],
                                  value: target?.value || '',
                                }
                              : null,
                          )
                        }
                      >
                        <option value="">不设目标</option>
                        {KINDS.map(([kind, text]) => (
                          <option key={kind} value={kind}>
                            {text}
                          </option>
                        ))}
                      </select>
                      {target && (
                        <input
                          aria-label={label(key) + '目标数值'}
                          inputMode="decimal"
                          value={target.value}
                          onChange={(e) => setTarget(key, { ...target, value: e.target.value })}
                        />
                      )}
                      <span className="muted">{target ? unitOf(key) : ''}</span>
                    </span>
                  ) : (
                    <span className="muted">
                      {target
                        ? targetText({ key, kind: target.kind, target: target.value })
                        : '不设目标'}
                    </span>
                  )}
                </div>
              );
            })}
          </div>
          {custom && <p className="footnote">能量目标需在 1200–4000 千卡之间。</p>}
        </fieldset>
        <label className="check-label">
          <input
            type="checkbox"
            checked={draft.hide_energy}
            onChange={(e) => edit({ ...draft, hide_energy: e.target.checked })}
          />
          不看热量（隐藏所有能量数字）
        </label>
        <label className="check-label">
          <input
            type="checkbox"
            checked={draft.remind_gap}
            onChange={(e) => edit({ ...draft, remind_gap: e.target.checked })}
          />
          下午提醒我今天还差多少
        </label>
        <p className="footnote">
          下午 4 点后，如果今天记了饭、数据够完整，某个「至少」型关注项还不到目标的
          40%，首页会提醒一次。它和其他主动提醒共用每天的条数上限和免打扰时间。
        </p>
        <div className="row">
          <button disabled={busy}>保存营养目标</button>
        </div>
        {notice && <p role="status">{notice}</p>}
      </form>
    </section>
  );
}
