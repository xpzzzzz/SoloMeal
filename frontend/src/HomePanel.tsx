import React, { useEffect, useRef, useState } from 'react';
import { SessionChangedError } from './session';
import { errorText } from './errorText';
import RecommendationPanel from './RecommendationPanel';
import ProactiveInbox from './features/proactivity/ProactiveInbox';
import type { Action as ProactiveAction } from './features/proactivity/api';
import {
  enoughData,
  label,
  progress,
  remainingText,
  type TargetRow,
  visibleTargets,
} from './nutritionText';
import {
  attentionText,
  dayText,
  READ_ONLY_SECTIONS,
  sectionTitle,
  shoppingText,
  TODO_EMPTY,
  todoMore,
} from './homeText';
import type { Page } from './route';

type Api = (path: string, method?: string, body?: unknown, key?: string) => Promise<any>;
type Section = { status: string; data?: any; error?: { code?: string; message?: string } };
type Home = {
  as_of: string;
  display_date: string;
  timezone: string;
  sections: Record<string, Section>;
};
type Rating = 'neutral' | 'like' | 'dislike';
type Saved = { favorite: boolean; rating: Rating; version: number };

const ORDER = ['attention', 'recommendations', 'shopping', 'nutrition'];
const text = (e: unknown) =>
  e instanceof Error && e.message ? e.message : '这一栏暂时读不到，请稍后重试';

export default function HomePanel({
  api,
  schedule,
  refreshSignal,
  noStock,
  noRecipes,
  onImport,
  goTo,
  preferenceText,
  onCook,
  onAdd,
  onSave,
  onSettings,
  onDiscover,
  favorite,
  onProactiveAction,
  proactiveKeys,
}: {
  api: Api;
  // The arranged meals of the coming days, which load by themselves.
  schedule: React.ReactNode;
  noStock: boolean;
  noRecipes: boolean;
  // Goes up when the page's refresh button is pressed.
  refreshSignal: number;
  // Adds the built-in dishes and says how that went.
  onImport: () => Promise<string>;
  goTo: (target: Page | 'inventory-add' | 'recipes-add') => void;
  preferenceText: (candidate: any) => string;
  onCook: (candidate: any) => void;
  onAdd: (candidate: any) => void;
  onSave: (candidate: any, request: any) => Promise<void>;
  onSettings: () => void;
  onDiscover: (constraints: any) => void;
  favorite: (candidate: any, next: { favorite: boolean; rating: Rating }) => Promise<Saved>;
  onProactiveAction: (action: ProactiveAction, itemId: string) => Promise<void>;
  proactiveKeys: Map<string, string>;
}) {
  const [home, setHome] = useState<Home | null>(null);
  const [recos, setRecos] = useState<any>(null);
  const [favorites, setFavorites] = useState<Record<string, Saved>>({});
  const [busy, setBusy] = useState(false),
    [retrying, setRetrying] = useState(''),
    [notice, setNotice] = useState('');
  const [loadError, setLoadError] = useState('');
  const alive = useRef(true),
    edited = useRef(false),
    loadSeq = useRef(0);
  const say = (message: string) => {
    if (alive.current) setNotice(message);
  };
  function apply(name: string, section: Section) {
    if (!alive.current) return;
    setHome((old) => (old ? { ...old, sections: { ...old.sections, [name]: section } } : old));
    // A block that arrives late must not replace conditions the user has already changed.
    if (name === 'recommendations' && section.status === 'ok' && !edited.current) {
      setRecos({ ...section.data, manualMinutes: null });
      setFavorites(section.data.favorites || {});
    }
  }
  async function retry(name: string) {
    setRetrying(name);
    setNotice('');
    try {
      const one = await api('/home/' + name);
      apply(name, { status: one.status, data: one.data, error: one.error });
    } catch (e) {
      if (!(e instanceof SessionChangedError)) say(text(e));
    } finally {
      if (alive.current) setRetrying('');
    }
  }
  async function loadHome(retryingLoad = false) {
    const sequence = ++loadSeq.current;
    if (retryingLoad) setBusy(true);
    setLoadError('');
    setNotice('');
    try {
      const data: Home = await api('/home');
      if (!alive.current || sequence !== loadSeq.current) return;
      setHome(data);
      const section = data.sections.recommendations;
      if (section?.status === 'ok') apply('recommendations', section);
      if (retryingLoad) say('今天的数据已更新。');
    } catch (e) {
      if (alive.current && sequence === loadSeq.current && !(e instanceof SessionChangedError))
        setLoadError(text(e));
    } finally {
      if (retryingLoad && alive.current && sequence === loadSeq.current) setBusy(false);
    }
  }
  async function refresh() {
    if (!home) {
      await loadHome(true);
      return;
    }
    setBusy(true);
    setNotice('');
    try {
      // The nutrition block only exists while nutrition is on; keep refreshing it if shown.
      const names = [...READ_ONLY_SECTIONS, ...(home.sections.nutrition ? ['nutrition'] : [])];
      const data: Home = await api('/home?sections=' + names.join(','));
      ORDER.filter((n) => n !== 'recommendations' && data.sections[n]).forEach((n) =>
        apply(n, data.sections[n]),
      );
      say('今天的数据已更新，推荐条件保持不变。');
    } catch (e) {
      if (!(e instanceof SessionChangedError)) say(text(e));
    } finally {
      if (alive.current) setBusy(false);
    }
  }
  async function mark(candidate: any, next: { favorite: boolean; rating: Rating }) {
    const saved = await favorite(candidate, next);
    if (!alive.current) return saved;
    setFavorites((old) => ({ ...old, [candidate.recipe.id]: saved }));
    say(
      next.favorite
        ? '已收藏「' + candidate.recipe.name + '」，可在我的菜谱里只看收藏。'
        : '已取消收藏「' + candidate.recipe.name + '」。',
    );
    return saved;
  }
  useEffect(() => {
    alive.current = true;
    edited.current = false;
    void loadHome();
    return () => {
      alive.current = false;
      loadSeq.current++;
    };
  }, []);
  const refreshed = useRef(refreshSignal);
  useEffect(() => {
    if (refreshed.current === refreshSignal) return;
    refreshed.current = refreshSignal;
    void refresh();
  }, [refreshSignal]);
  const sections = home?.sections;
  const waiting = (
    <p role={loadError ? 'alert' : 'status'} className="muted">
      {loadError ? '首页读取失败，请重试首页。' : '正在读取…'}
    </p>
  );
  const failed = (name: string, section: Section) => (
    <div key={name}>
      <p role="alert">{errorText(section.error)}</p>
      <button className="secondary" disabled={!!retrying} onClick={() => void retry(name)}>
        重试这一栏
      </button>
    </div>
  );
  const block = (name: string, children: React.ReactNode, footer?: React.ReactNode) => {
    const section = sections?.[name];
    return (
      <section className={'panel home-section home-' + name}>
        <div className="panel-heading">
          <h2>{sectionTitle(name)}</h2>
        </div>
        {!section ? waiting : section.status !== 'ok' ? failed(name, section) : children}
        {section?.status === 'ok' && footer}
      </section>
    );
  };
  const attention = sections?.attention?.data,
    shopping = sections?.shopping?.data,
    nutrition = sections?.nutrition;
  const todo = (['attention', 'shopping'] as const).map(
    (name) => [name, sections?.[name]] as const,
  );
  const todoLoaded = todo.every(([, section]) => section);
  const todoEmpty =
    todo.every(([, section]) => section?.status === 'ok') &&
    !attention?.items?.length &&
    !shopping?.items?.length;
  const more = todoMore(attention, shopping);
  const targets: TargetRow[] = visibleTargets(
    nutrition?.data?.targets || [],
    !!nutrition?.data?.hide_energy,
  );
  const showNutrition = !!nutrition && (nutrition.status !== 'ok' || nutrition.data?.enabled);
  // Eating from inventory changes what is about to expire and what is left of today's targets.
  async function afterMeal() {
    for (const name of ['attention', 'nutrition']) if (sections?.[name]) await retry(name);
  }
  async function eatLeftover(row: any) {
    const portion = Math.min(1, Number(row.remaining));
    setBusy(true);
    setNotice('');
    try {
      // One key per cooking and amount already eaten: a retry cannot log the same serving twice.
      const key = 'leftover-' + row.cooking_id + '-' + String(row.eaten).replace('.', '_');
      await api(
        '/meals',
        'POST',
        { source: { type: 'cooking', cooking_id: row.cooking_id, portion: String(portion) } },
        key,
      );
      say('已记下吃了 ' + portion + ' 份「' + row.title + '」');
      await retry('nutrition');
    } catch (e) {
      if (!(e instanceof SessionChangedError)) say(text(e));
    } finally {
      if (alive.current) setBusy(false);
    }
  }
  return (
    <div className="home">
      <div className="home-head">
        <span className="muted">今天 · {home?.display_date || '…'}</span>
        {loadError && (
          <button className="text-button" disabled={busy} onClick={() => void refresh()}>
            重试首页
          </button>
        )}
        {loadError && <p role="alert">{loadError}</p>}
        {notice && <p role="status">{notice}</p>}
      </div>
      <ProactiveInbox api={api} onAction={onProactiveAction} keys={proactiveKeys} />
      {noStock && (
        <section className="panel home-start">
          <h2>先记下冰箱里有什么</h2>
          <div className="row">
            <button onClick={() => goTo('inventory-add')}>添加库存</button>
            <button className="secondary" onClick={() => goTo('receipts')}>
              小票录入
            </button>
            {noRecipes && (
              <button
                className="secondary"
                disabled={busy}
                onClick={() =>
                  void (async () => {
                    setBusy(true);
                    setNotice('');
                    try {
                      const done = await onImport();
                      // The block was worked out before there were any recipes; ask again, unless
                      // the person already changed its conditions.
                      if (!edited.current) await retry('recommendations');
                      say(done);
                    } catch (e) {
                      if (!(e instanceof SessionChangedError)) say(text(e));
                    } finally {
                      if (alive.current) setBusy(false);
                    }
                  })()
                }
              >
                加入常见家常菜
              </button>
            )}
          </div>
        </section>
      )}
      {schedule}
      {block(
        'recommendations',
        <RecommendationPanel
          api={api}
          result={recos}
          onResult={(value) => {
            edited.current = true;
            setRecos(value);
          }}
          preferenceText={preferenceText}
          onCook={onCook}
          onAdd={onAdd}
          onSave={onSave}
          onSettings={onSettings}
          onDiscover={onDiscover}
          favorites={favorites}
          onFavorite={mark}
          nutritionEnabled={showNutrition}
          hideEnergy={!!nutrition?.data?.hide_energy}
          onMealLogged={afterMeal}
        />,
      )}
      <div className="home-aside">
        {showNutrition &&
          block(
            'nutrition',
            nutrition?.data?.meals ? (
              <>
                <ul className="nutrition-brief">
                  {targets.map((row) => (
                    <li key={row.key} className={'status-' + row.status}>
                      <span>{label(row.key)}</span>
                      <meter
                        aria-label={label(row.key) + '进度'}
                        min={0}
                        max={1}
                        value={progress(row.ratio)}
                      />
                      <span className="muted">
                        {row.status === 'insufficient_data' ? '数据不足' : remainingText(row)}
                      </span>
                    </li>
                  ))}
                </ul>
                {!enoughData(nutrition.data.coverage) && (
                  <p className="muted">有些吃的没有营养数据，实际可能更多。</p>
                )}
              </>
            ) : (
              <p className="muted">今天还没记吃了什么。</p>
            ),
            <>
              {nutrition?.data?.leftovers?.length > 0 && (
                <ul className="home-leftovers">
                  {nutrition?.data.leftovers.map((row: any) => (
                    <li key={row.cooking_id} className="row">
                      <span>
                        {row.title} · 还剩 {Number(row.remaining)} 份
                      </span>
                      <button
                        className="secondary"
                        disabled={busy}
                        onClick={() => void eatLeftover(row)}
                      >
                        吃了 {Math.min(1, Number(row.remaining))} 份
                      </button>
                    </li>
                  ))}
                </ul>
              )}
              <div className="row">
                <button className="secondary" onClick={() => goTo('nutrition')}>
                  记一餐
                </button>
              </div>
            </>,
          )}
        <section className="panel home-section home-todo">
          <div className="panel-heading">
            <h2>{sectionTitle('todo')}</h2>
          </div>
          {!todoLoaded ? (
            waiting
          ) : (
            <>
              {todo.map(([name, section]) =>
                section && section.status !== 'ok' ? failed(name, section) : null,
              )}
              {attention?.items?.length > 0 && (
                <ul className="home-attention">
                  {attention.items.map((row: any) => (
                    <li key={row.batch_id}>
                      <button className="text-button" onClick={() => goTo('inventory')}>
                        {attentionText(row)}
                      </button>
                      <span
                        className={'tag ' + (row.state === 'expired' ? 'expired' : 'expiring_soon')}
                      >
                        {dayText(row.days_left)}
                      </span>
                    </li>
                  ))}
                </ul>
              )}
              {shopping?.items?.length > 0 && (
                <ul className="home-shopping">
                  {shopping.items.map((list: any) => (
                    <li key={list.id}>
                      <button className="text-button" onClick={() => goTo('shopping')}>
                        {shoppingText(list)}
                      </button>
                    </li>
                  ))}
                </ul>
              )}
              {todoEmpty && <p className="muted">{TODO_EMPTY}</p>}
              {more > 0 && (
                <p className="muted">还有 {more} 项没列出，点上面的条目去对应页面看。</p>
              )}
            </>
          )}
        </section>
      </div>
    </div>
  );
}
