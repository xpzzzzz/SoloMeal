import React, { useEffect, useRef, useState } from 'react';
import { Icon, RecipeArt, MoreActions, openSection } from './ui';
import AgentPanel from './AgentPanel';
import HistoryPage from './HistoryPage';
import InventoryPage from './InventoryPage';
import ShoppingPanel from './ShoppingPanel';
import CombinedShoppingPanel from './CombinedShoppingPanel';
import ReceiptPanel from './ReceiptPanel';
import DiscoveryPanel from './DiscoveryPanel';
import RecommendationPanel from './RecommendationPanel';
import HomePanel from './HomePanel';
import SchedulePanel from './SchedulePanel';
import { useScrollingDown } from './useScrollingDown';
import type { Action as ProactiveAction } from './features/proactivity/api';
import CookingMode, { CookingStart } from './CookingMode';
import CookedDialog, { type CookedBody, type CookedMeal } from './CookedDialog';
import { clearTimers } from './cookingTimer';
import {
  sessionJson,
  SessionChangedError,
  browserOnline,
  watchBrowserOnline,
  pagedList,
} from './session';
import { errorText } from './errorText';
import {
  fbOf,
  preferenceText,
  units,
  type Batch,
  type Cook,
  type Ingredient,
  type Rating,
  type Recipe,
  type Starter,
} from './kitchen';
import { inPickingOrder } from './inventoryText';
import { inLibraryOrder, matchesRecipe } from './recipeLibrary';
import LoginScreen from './LoginScreen';
import { hashFor, pageFromHash, type Page } from './route';
import PreferencesPanel from './PreferencesPanel';
import NutritionIntro from './NutritionIntro';
import NutritionPage from './NutritionPage';
import NutritionSettings from './NutritionSettings';
import RecipeNutrition from './RecipeNutrition';
import RecipeEditor from './RecipeEditor';
import StarterRecipes from './StarterRecipes';
import { COOKING_METHODS, methodName } from './cookingMethods';
// `loaded` stays false until the profile is read, so the 营养 page does not flash its intro.
const NUTRITION_OFF = { enabled: false, hide_energy: false, loaded: false };

export default function App() {
  const refreshSequence = useRef(0);
  const sessionToken = useRef(''),
    sessionEpoch = useRef(0);
  function changeSession(next: string) {
    if (userId) clearTimers(userId);
    setUserId('');
    setCookingStart(null);
    sessionToken.current = next;
    sessionEpoch.current++;
    refreshSequence.current++;
    retryKeys.current.clear();
    proactiveKeys.current.clear();
    setToken(next);
    setRegister(false);
    setNotice('');
    setItems([]);
    setBatches([]);
    setRecipes([]);
    setHistory([]);
    setPlans([]);
    setNutrition(NUTRITION_OFF);
    setCooked(null);
    setPlanHistory({});
    setRecommendations(null);
    setEditingRecipe(null);
    setPending(null);
    setDiscoverySeed(null);
    setSavedFeedback(null);
    setStarter(null);
    setOnlyFavorites(false);
    setRecipeQuery('');
    setRecipeRating('all');
    setRecipeMethod('all');
    setInventoryQuery('');
    if (!next) setTab('today', true);
    setBasket([]);
    setCombinationOperation(null);
    combinationPending.current = null;
    combinationInFlight.current = false;
    setCombinationSaving(false);
    setCombinationBudget('');
    setShoppingFocus('');
  }
  const retryKeys = useRef(new Map<string, string>());
  const proactiveKeys = useRef(new Map<string, string>());
  async function mutation(path: string, body?: unknown, method = 'POST') {
    const signature = JSON.stringify([token, path, method, body]);
    let key = retryKeys.current.get(signature);
    if (!key) {
      key = crypto.randomUUID();
      retryKeys.current.set(signature, key);
    }
    const result = await api(path, method, body, key);
    retryKeys.current.delete(signature);
    return result;
  }
  const [token, setToken] = useState('');
  const [userId, setUserId] = useState('');
  const [cookingStart, setCookingStart] = useState<CookingStart | null>(null);
  const [tab, setPage] = useState<Page>(() => pageFromHash(window.location.hash));
  // Opening a page records it in the URL hash; `replace` avoids a history entry for resets.
  function setTab(next: Page, replace = false) {
    setPage(next);
    const hash = hashFor(next);
    if (window.location.hash !== hash)
      window.history[replace ? 'replaceState' : 'pushState'](null, '', hash);
  }
  // A page the person opens from the navigation starts without the last page's message.
  function openPage(next: Page) {
    setNotice('');
    setTab(next);
  }
  useEffect(() => {
    const follow = () => setPage(pageFromHash(window.location.hash));
    window.addEventListener('popstate', follow);
    window.addEventListener('hashchange', follow);
    return () => {
      window.removeEventListener('popstate', follow);
      window.removeEventListener('hashchange', follow);
    };
  }, []);
  const [notice, setNotice] = useState('');
  const [busy, setBusy] = useState(false);
  const [items, setItems] = useState<Ingredient[]>([]);
  const [batches, setBatches] = useState<Batch[]>([]);
  const [recipes, setRecipes] = useState<Recipe[]>([]);
  const [history, setHistory] = useState<Cook[]>([]);
  const [nutrition, setNutrition] = useState(NUTRITION_OFF);
  const [cooked, setCooked] = useState<{ id: string; name: string; servings: number } | null>(null);
  const [plans, setPlans] = useState<any[]>([]);
  const [editingRecipe, setEditingRecipe] = useState<Recipe | null>(null);
  const [planHistory, setPlanHistory] = useState<Record<string, any[]>>({});
  const [recommendations, setRecommendations] = useState<any>(null);
  const [discoverySeed, setDiscoverySeed] = useState<Record<string, unknown> | null>(null);
  const [pending, setPending] = useState<CookedMeal | null>(null);
  const [savedFeedback, setSavedFeedback] = useState<{ id: string; text: string } | null>(null);
  const [shoppingRefresh, setShoppingRefresh] = useState(0);
  const [homeRefresh, setHomeRefresh] = useState(0);
  const scrollingDown = useScrollingDown();
  const [shoppingFocus, setShoppingFocus] = useState('');
  const [combinationBudget, setCombinationBudget] = useState('');
  const [combinationOperation, setCombinationOperation] = useState<any>(null);
  const combinationPending = useRef<any>(null),
    combinationInFlight = useRef(false);
  const [combinationSaving, setCombinationSaving] = useState(false);
  async function saveCombination(body?: unknown) {
    if (combinationInFlight.current) return;
    const epoch = sessionEpoch.current;
    const operation = combinationPending.current || { body, key: crypto.randomUUID() };
    if (!operation.body) return;
    combinationPending.current = operation;
    setCombinationOperation(operation);
    combinationInFlight.current = true;
    setCombinationSaving(true);
    try {
      await api('/shopping/combined', 'POST', operation.body, operation.key);
      combinationPending.current = null;
      setCombinationOperation(null);
      setBasket([]);
      setCombinationBudget('');
      setShoppingRefresh((v) => v + 1);
      setNotice('采购清单已保存，尚未入库。请勾选已买并核对。');
      setTab('shopping');
    } catch (e) {
      // A definitive rejected request can be edited; an unknown result must retain its exact body and key.
      if (
        epoch === sessionEpoch.current &&
        e instanceof Error &&
        'status' in e &&
        [400, 404, 409, 422].includes(Number(e.status))
      ) {
        combinationPending.current = null;
        setCombinationOperation(null);
      }
      throw e;
    } finally {
      if (epoch === sessionEpoch.current) {
        combinationInFlight.current = false;
        setCombinationSaving(false);
      }
    }
  }
  const [basket, setBasket] = useState<any[]>([]);
  function addToBasket(
    recipe: Pick<Recipe, 'id' | 'version' | 'name' | 'servings'>,
    servings = recipe.servings,
    include_optional = false,
  ) {
    if (combinationPending.current) {
      setNotice('上次采购保存结果待确认，请先返回采购组合重试保存');
      return;
    }
    if (basket.some((r) => r.recipe_id === recipe.id)) {
      document.getElementById('combination-' + recipe.id)?.focus();
      setNotice('这道菜已在采购组合中，可修改人数');
      return;
    }
    if (basket.length >= 10) {
      setNotice('采购组合最多10道菜');
      return;
    }
    setBasket([
      ...basket,
      {
        recipe_id: recipe.id,
        version: recipe.version,
        name: recipe.name,
        servings,
        include_optional,
      },
    ]);
    setNotice('已加入采购组合，可继续选菜');
  }
  const [starter, setStarter] = useState<Starter | null>(null);
  useEffect(() => {
    if (!token || tab !== 'recipes' || !nutrition.loaded) return;
    // Only an offer: without an answer the page simply does not make it.
    void api('/recipes/starter').then(setStarter, () => setStarter(null));
  }, [token, tab, nutrition.loaded, recipes.length]);
  // Says what happened; a dish is left out only when an amount has no counterpart in the unit the
  // kitchen counts that food in.
  async function installStarter() {
    const done = await mutation('/recipes/starter');
    await refresh();
    const left = done.skipped.length
      ? `；${done.skipped.join('、')}没有加，里面有食材的单位和你记的换算不了`
      : '';
    return `已加入 ${done.added} 道家常菜${left}`;
  }
  const addStarterRecipes = () => void perform(async () => setNotice(await installStarter()));
  const [onlyFavorites, setOnlyFavorites] = useState(false);
  const [recipeQuery, setRecipeQuery] = useState(''),
    [recipeRating, setRecipeRating] = useState('all'),
    [recipeMethod, setRecipeMethod] = useState('all');
  const [inventoryQuery, setInventoryQuery] = useState('');
  const [register, setRegister] = useState(false);
  const [online, setOnline] = useState(browserOnline);
  useEffect(() => watchBrowserOnline(setOnline), []);
  const offlineBar = !online && (
    <p role="alert" className="offline-bar">
      浏览器已离线，恢复网络后页面会自动同步
    </p>
  );
  async function api(path: string, method = 'GET', body?: unknown, key?: string, session = token) {
    const epoch = sessionEpoch.current;
    const read = async (path: string) => {
      const { response, data } = await sessionJson(
        '/api/v1' + path,
        {
          method,
          headers: {
            'Content-Type': body instanceof Blob ? body.type : 'application/json',
            // Lets the login and refresh endpoints use the HttpOnly session cookie.
            'X-SoloMeal-Client': 'web',
            ...(session ? { Authorization: 'Bearer ' + session } : {}),
            ...(key ? { 'Idempotency-Key': key } : {}),
          },
          body: body === undefined ? undefined : body instanceof Blob ? body : JSON.stringify(body),
        },
        () => epoch === sessionEpoch.current && session === sessionToken.current,
        browserOnline,
        path.endsWith('/file')
          ? (response) => (response.ok ? response.blob() : response.json())
          : undefined,
      );
      if (!response.ok) {
        if (response.status === 401 && session) changeSession('');
        throw Object.assign(
          new Error(
            response.status === 429
              ? '请求较频繁，请稍后重试（约 ' +
                  (response.headers.get('Retry-After') || '60') +
                  ' 秒）'
              : errorText(data?.error),
          ),
          { status: response.status, code: data?.error?.code },
        );
      }
      return data;
    };
    return method === 'GET' ? pagedList(path, read) : read(path);
  }
  async function refresh() {
    const sequence = ++refreshSequence.current;
    const [i, b, r, h, p, n] = await Promise.all([
      api('/ingredients'),
      api('/inventory'),
      api('/recipes'),
      api('/cooking'),
      api('/plans'),
      api('/nutrition/profile'),
    ]);
    if (sequence !== refreshSequence.current) return;
    setItems(inPickingOrder(i));
    setBatches(b);
    setRecipes(inLibraryOrder(r));
    setHistory(h);
    setPlans(p);
    setNutrition({ enabled: n.enabled, hide_energy: n.hide_energy, loaded: true });
  }
  // The home and shopping pages also read lists of their own.
  async function refreshPage() {
    setHomeRefresh((n) => n + 1);
    setShoppingRefresh((n) => n + 1);
    await refresh();
  }
  async function openProactiveAction(action: ProactiveAction, itemId: string) {
    if (action.type === 'open_plan_flow') {
      const key = 'proactive-plan-' + itemId;
      await api(
        '/plans',
        'POST',
        { recipe_id: action.recipe_id, constraints: { servings: action.prefill.servings } },
        key,
      );
      await refresh();
      setNotice('方案已保存，做完后可确认并更新库存。');
      setTab('recipes');
    } else if (action.type === 'open_shopping') {
      setShoppingFocus(action.shopping_id);
      setTab('shopping');
    } else if (action.type === 'recommend_nutrition') {
      // The 补营养 scene with its own preset weights; the server applies them for the scene.
      const body = {
        scenario: 'nutrition',
        include_optional: false,
        use_saved_quotes: true,
        score_weights: {
          inventory: 40,
          expiry: 30,
          repetition: 10,
          purchase_cost: 0,
          nutrition: 60,
        },
      };
      setRecommendations({ ...(await api('/recommendations', 'POST', body)), request: body });
      setTab('recipes');
      openSection('recipe-recommendations');
    } else setTab('inventory');
  }
  async function perform(action: () => Promise<void>) {
    setBusy(true);
    setNotice('');
    try {
      await action();
    } catch (e) {
      if (!(e instanceof SessionChangedError))
        setNotice(e instanceof Error ? e.message : '请求失败');
    } finally {
      setBusy(false);
    }
  }
  async function recordCooked(meal: CookedMeal, body: CookedBody) {
    if (meal.planId)
      await api(
        '/plans/' + meal.planId + '/confirm',
        'POST',
        { expected_version: meal.version, ...body },
        meal.key,
      );
    else
      await api(
        '/cooking',
        'POST',
        {
          recipe_id: meal.recipe.id,
          expected_recipe_version: meal.recipe.version,
          servings: meal.servings,
          include_optional: meal.includeOptional,
          ...body,
        },
        meal.key,
      );
    setPending(null);
    await refresh();
    setNotice('已记录，库存同步更新');
  }
  // Discovery keeps its own stored conditions; re-recommending replays them without relaxing anything.
  async function recommendWith(constraints: Record<string, any> | null) {
    const stored = constraints || {};
    const body = {
      include_optional: false,
      score_weights: { inventory: 60, expiry: 40, repetition: 10, purchase_cost: 0 },
      use_saved_quotes: true,
      ...(typeof stored.servings === 'number' ? { servings: stored.servings } : {}),
      ...(typeof stored.max_minutes === 'number' ? { max_minutes: stored.max_minutes } : {}),
      ...(Array.isArray(stored.equipment) ? { equipment: stored.equipment } : {}),
      ...(Array.isArray(stored.excluded_ingredients)
        ? { excluded_ingredients: stored.excluded_ingredients }
        : {}),
    };
    setRecommendations({ ...(await api('/recommendations', 'POST', body)), request: body });
    setTab('recipes');
    openSection('recipe-recommendations');
  }
  useEffect(() => {
    if (token) void perform(refresh);
  }, [token]);
  // Without a model nothing can answer, so the assistant is offered only once the server has one.
  const [assistant, setAssistant] = useState<'unknown' | 'on' | 'off'>('unknown');
  const [assistantMemory, setAssistantMemory] = useState(false);
  useEffect(() => {
    if (!token) return;
    void api('/agent/capabilities').then(
      (c) => {
        setAssistant(c.model_enabled ? 'on' : 'off');
        setAssistantMemory(!!c.memory_enabled);
      },
      (e) => {
        // Not knowing is not "off": the assistant itself then says what went wrong.
        if (!(e instanceof SessionChangedError)) setAssistant('on');
      },
    );
  }, [token]);
  useEffect(() => {
    if (!token) return;
    const sync = () => {
      if (document.visibilityState === 'visible') void perform(refresh);
    };
    window.addEventListener('focus', sync);
    window.addEventListener('online', sync);
    document.addEventListener('visibilitychange', sync);
    return () => {
      window.removeEventListener('focus', sync);
      window.removeEventListener('online', sync);
      document.removeEventListener('visibilitychange', sync);
    };
  }, [token]);
  const shownRecipes = recipes.filter(
    (r) =>
      (!onlyFavorites || fbOf(r).favorite) &&
      (recipeRating === 'all' || fbOf(r).rating === recipeRating) &&
      (recipeMethod === 'all' || r.cooking_methods.includes(recipeMethod)) &&
      matchesRecipe(r, recipeQuery),
  );
  // The whole state goes back every time, so switching a rating replaces it instead of stacking,
  // and a saved answer is kept in the card rather than waiting for the next list refresh.
  async function saveFeedback(recipe: Recipe, next: { favorite: boolean; rating: Rating }) {
    const saved = await mutation(
      '/recipes/' + recipe.id + '/feedback',
      { ...next, expected_version: fbOf(recipe).version },
      'PUT',
    );
    setRecipes((rows) => rows.map((r) => (r.id === recipe.id ? { ...r, feedback: saved } : r)));
    setSavedFeedback({ id: recipe.id, text: '评价已保存，开启个性化推荐时会参考你的选择。' });
    return saved;
  }
  // The home recommendation cards carry no feedback of their own, so the version comes from
  // the recipe list already loaded for this account rather than a second read.
  async function favoriteCandidate(candidate: any, next: { favorite: boolean; rating: Rating }) {
    const known = recipes.find((r) => r.id === candidate.recipe.id);
    if (!known) throw new Error('这道菜已不在你的菜谱里，请刷新后重试');
    return await saveFeedback(known, next);
  }
  const submitLogin = (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    const f = new FormData(event.currentTarget);
    void perform(async () => {
      const body = { username: f.get('username'), password: f.get('password') };
      if (register) await api('/auth/register', 'POST', { ...body, starter_recipes: true });
      const session = await api('/auth/login', 'POST', body);
      await startSession(session.access_token);
    });
  };
  async function startSession(accessToken: string) {
    changeSession(accessToken);
    const me = await api('/me', 'GET', undefined, undefined, accessToken);
    setUserId(me.id);
  }
  const [restoring, setRestoring] = useState(true);
  useEffect(() => {
    let active = true;
    void (async () => {
      try {
        const session = await api('/auth/refresh', 'POST');
        if (active && !sessionToken.current) await startSession(session.access_token);
      } catch {
        // No saved login, or it expired: show the login form.
      } finally {
        if (active) setRestoring(false);
      }
    })();
    return () => {
      active = false;
    };
  }, []);
  if (!token)
    return (
      <LoginScreen
        restoring={restoring}
        register={register}
        busy={busy}
        notice={notice}
        offlineBar={offlineBar}
        onSubmit={submitLogin}
        onToggleRegister={() => {
          setRegister(!register);
          setNotice('');
        }}
      />
    );
  return (
    <div className="shell">
      <aside className="sidebar">
        <div className="wordmark">
          <span className="brand-icon">
            <Icon name="leaf" />
          </span>
          <div>
            SoloMeal<small>一人食，也认真吃</small>
          </div>
        </div>
        <nav aria-label="主导航">
          {(
            [
              ['today', '今天'],
              // Shown even while it is off: the page then explains it and turns it on.
              ['nutrition', '营养'],
              ['inventory', '食材库存'],
              ['recipes', '我的菜谱'],
              ['shopping', '报价与采购'],
            ] as [Page, string][]
          ).map(([id, label]) => {
            const active =
              tab === id ||
              (id === 'inventory' && tab === 'receipts') ||
              (id === 'recipes' && tab === 'discovery');
            return (
              <button
                key={id}
                aria-label={label}
                className={active ? 'active' : ''}
                aria-current={active ? 'page' : undefined}
                onClick={() => openPage(id)}
              >
                <Icon name={id} />
                <span>{label}</span>
                {id === 'shopping' && basket.length > 0 && (
                  <span className="nav-count">{basket.length}</span>
                )}
              </button>
            );
          })}
        </nav>
        {assistant === 'on' && (
          <button
            aria-label="一人食助手"
            className={
              'assistant-launch' +
              (tab === 'agent' ? ' active' : '') +
              (scrollingDown ? ' out-of-the-way' : '')
            }
            onClick={() => openPage('agent')}
          >
            <Icon name="agent" />
            <span>
              一人食助手<small>把下一餐交给灵感</small>
            </span>
          </button>
        )}
        <div className="aside-bottom">
          <nav aria-label="厨房工具">
            <button
              className={tab === 'history' ? 'active' : ''}
              title="用餐记录"
              aria-label="用餐记录"
              onClick={() => openPage('history')}
            >
              <Icon name="history" />
              用餐记录
            </button>
            <button
              className={tab === 'settings' ? 'active' : ''}
              title="厨房偏好"
              aria-label="厨房偏好"
              onClick={() => openPage('settings')}
            >
              <Icon name="settings" />
              厨房偏好
            </button>
          </nav>
          <button
            className="text-button logout"
            onClick={() =>
              void perform(async () => {
                await api('/auth/logout', 'POST');
                changeSession('');
              })
            }
          >
            退出登录
          </button>
        </div>
      </aside>
      <main>
        {/* The assistant is a conversation with a heading of its own. */}
        {!(tab === 'agent' && assistant === 'on') && (
          <header className="app-header">
            <div>
              <p className="eyebrow">我的日常厨房</p>
              <h1>
                {
                  (
                    {
                      today: '今天做点什么',
                      agent: '助手',
                      inventory: '食材库存',
                      recipes: '我的菜谱',
                      discovery: '我的菜谱',
                      shopping: '采购清单',
                      receipts: '食材库存',
                      history: '用餐记录',
                      nutrition: '营养',
                      settings: '厨房偏好',
                    } as Record<string, string>
                  )[tab]
                }
              </h1>
            </div>
            <button
              className="secondary icon-button"
              aria-label="刷新库存"
              title="刷新厨房数据"
              disabled={busy}
              onClick={() => void perform(refreshPage)}
            >
              <Icon name="refresh" />
              <span className="sr-only">刷新库存</span>
            </button>
          </header>
        )}
        {(tab === 'inventory' || tab === 'receipts') && (
          <div className="workspace-tabs" role="navigation" aria-label="库存功能">
            <button
              className={tab === 'inventory' ? 'active' : ''}
              onClick={() => openPage('inventory')}
            >
              我的库存
            </button>
            <button
              className={tab === 'receipts' ? 'active' : ''}
              onClick={() => openPage('receipts')}
            >
              <Icon name="receipt" />
              小票录入
            </button>
          </div>
        )}
        {(tab === 'recipes' || tab === 'discovery') && (
          <div className="workspace-tabs" role="navigation" aria-label="菜谱功能">
            <button
              className={tab === 'recipes' ? 'active' : ''}
              onClick={() => openPage('recipes')}
            >
              菜谱库
            </button>
            <button
              className={tab === 'discovery' ? 'active' : ''}
              onClick={() => openPage('discovery')}
            >
              <Icon name="spark" />
              发现菜谱
            </button>
          </div>
        )}
        <div role="status" className={notice ? 'notice' : 'notice hidden'}>
          {notice || ' '}
        </div>
        {cooked && (
          <section className="notice cooked-meal" aria-label="记下这一餐">
            <span>
              吃了这次做的「{cooked.name}」吗？记下来，今天的营养和下一次推荐会按新的缺口算。
            </span>
            <span className="row">
              <button
                disabled={busy}
                onClick={() =>
                  void perform(async () => {
                    const portion = Math.min(1, cooked.servings);
                    // One key per cooking: a retried click cannot log the serving twice.
                    await api(
                      '/meals',
                      'POST',
                      {
                        source: {
                          type: 'cooking',
                          cooking_id: cooked.id,
                          portion: String(portion),
                        },
                      },
                      'cooked-' + cooked.id,
                    );
                    setCooked(null);
                    setNotice(`已记下吃了 ${portion} 份「${cooked.name}」`);
                  })
                }
              >
                吃了 1 份
              </button>
              <button className="secondary" onClick={() => setCooked(null)}>
                稍后再记
              </button>
            </span>
          </section>
        )}
        {offlineBar}
        {userId && (
          <CookingMode
            key={token}
            userId={userId}
            start={cookingStart}
            onStartHandled={() => setCookingStart(null)}
            items={items}
            batches={batches}
            api={api}
            onShop={(recipe, servings, includeOptional) => {
              addToBasket(recipe, servings, includeOptional);
              setTab('shopping');
            }}
            onDone={(record) => {
              setTab('history');
              // With nutrition on, offer to log the serving just cooked, so today's gap and the
              // next recommendation know about it.
              if (nutrition.enabled && record?.id)
                setCooked({ id: record.id, name: record.recipe.name, servings: record.servings });
              // perform() clears the notice when it starts, so the message goes in afterwards.
              void perform(async () => {
                await refresh();
                setNotice('已记录，库存同步更新');
              });
            }}
          />
        )}
        {tab === 'today' && (
          <HomePanel
            key={'home:' + token}
            refreshSignal={homeRefresh}
            api={api}
            schedule={
              <SchedulePanel
                api={api}
                mutation={mutation}
                recipes={recipes}
                refreshSignal={homeRefresh}
                assistant={assistant === 'on'}
                onCook={(recipe, servings) => setCookingStart({ recipe, servings })}
                onAsk={() => openPage('agent')}
                onShop={(id) => {
                  setShoppingFocus(id);
                  setTab('shopping');
                }}
              />
            }
            proactiveKeys={proactiveKeys.current}
            onProactiveAction={openProactiveAction}
            noStock={nutrition.loaded && !batches.length}
            noRecipes={!recipes.length}
            onImport={installStarter}
            goTo={(next) => {
              setTab(
                next === 'inventory-add' ? 'inventory' : next === 'recipes-add' ? 'recipes' : next,
              );
              if (next === 'inventory-add') openSection('inventory-entry');
              if (next === 'recipes-add') openSection('recipe-editor');
            }}
            preferenceText={preferenceText}
            onCook={(c) =>
              setCookingStart({
                recipe: c.recipe,
                servings: c.servings,
                includeOptional: c.include_optional,
              })
            }
            onAdd={(c) => {
              addToBasket(c.recipe, c.servings, c.include_optional);
              setTab('shopping');
            }}
            onSave={async (c, request) => {
              await mutation('/plans', { recipe_id: c.recipe.id, constraints: request });
              await refresh();
              setNotice('已保存方案，可在我的菜谱里确认或更新');
            }}
            onSettings={() => setTab('settings')}
            onDiscover={(constraints) => {
              setDiscoverySeed(constraints);
              setTab('discovery');
            }}
            favorite={favoriteCandidate}
          />
        )}
        {tab === 'agent' && assistant === 'off' && (
          <section className="panel">
            <h2>助手还没开通</h2>
            <p>在服务器上配置好模型的地址、名称和密钥后，这里就能对话。</p>
          </section>
        )}
        {tab === 'agent' && assistant === 'on' && (
          <AgentPanel
            api={api}
            token={token}
            onChanged={refresh}
            onCook={(c) =>
              setCookingStart({
                recipe: c.recipe,
                servings: c.servings,
                includeOptional: c.include_optional,
              })
            }
            onAdd={(c) => {
              addToBasket(c.recipe, c.servings, c.include_optional);
              setTab('shopping');
            }}
            hideEnergy={nutrition.enabled && nutrition.hide_energy}
            onSchedule={() => openPage('today')}
            memory={assistantMemory}
          />
        )}
        {tab === 'inventory' && (
          <InventoryPage
            items={items}
            batches={batches}
            query={inventoryQuery}
            onQuery={setInventoryQuery}
            busy={busy}
            api={api}
            mutation={mutation}
            perform={perform}
            refresh={refresh}
            onReceipts={() => setTab('receipts')}
          />
        )}
        {(tab === 'recipes' || tab === 'shopping') && basket.length > 0 && (
          <CombinedShoppingPanel
            key={'combination:' + token}
            api={api}
            basket={basket}
            onBasket={setBasket}
            budget={combinationBudget}
            onBudget={setCombinationBudget}
            operation={combinationOperation}
            saving={combinationSaving}
            onSave={saveCombination}
          />
        )}
        {tab === 'recipes' && (
          <>
            <div className="page-toolbar">
              <div className="row">
                <button
                  onClick={() => {
                    setEditingRecipe(null);
                    openSection('recipe-editor');
                  }}
                >
                  <Icon name="plus" />
                  添加菜谱
                </button>
                <button className="secondary" onClick={() => openSection('recipe-recommendations')}>
                  <Icon name="spark" />
                  智能推荐
                </button>
              </div>
            </div>
            <div className="recipe-filter">
              <label className="search-field">
                <span className="sr-only">搜索菜谱</span>
                <input
                  type="search"
                  placeholder="搜菜名或食材"
                  value={recipeQuery}
                  onChange={(e) => setRecipeQuery(e.target.value)}
                />
              </label>
              <label className="favorite-filter">
                只看收藏
                <input
                  type="checkbox"
                  checked={onlyFavorites}
                  onChange={(e) => setOnlyFavorites(e.target.checked)}
                />
              </label>
              <label>
                <span className="sr-only">做法筛选</span>
                <select value={recipeMethod} onChange={(e) => setRecipeMethod(e.target.value)}>
                  <option value="all">全部做法</option>
                  {COOKING_METHODS.map((m) => (
                    <option value={m} key={m}>
                      {methodName(m)}
                    </option>
                  ))}
                </select>
              </label>
              <label>
                <span className="sr-only">评价筛选</span>
                <select value={recipeRating} onChange={(e) => setRecipeRating(e.target.value)}>
                  <option value="all">全部评价</option>
                  <option value="like">喜欢</option>
                  <option value="dislike">不喜欢</option>
                  <option value="neutral">尚未评价</option>
                </select>
              </label>
            </div>
            <details className="panel recipe-recommendations" id="recipe-recommendations">
              <summary>智能推荐一餐</summary>
              <RecommendationPanel
                key={token}
                api={api}
                result={recommendations}
                onResult={setRecommendations}
                preferenceText={preferenceText}
                onAdd={(c) => addToBasket(c.recipe, c.servings, c.include_optional)}
                onCook={(c) =>
                  setCookingStart({
                    recipe: c.recipe,
                    servings: c.servings,
                    includeOptional: c.include_optional,
                  })
                }
                onSave={async (c, request) => {
                  await mutation('/plans', { recipe_id: c.recipe.id, constraints: request });
                  await refresh();
                  setNotice('已保存方案，可在待做餐食中查看');
                  openSection('saved-plans');
                }}
                onSettings={() => setTab('settings')}
                onDiscover={(constraints) => {
                  setDiscoverySeed(constraints);
                  setTab('discovery');
                }}
                nutritionEnabled={nutrition.enabled}
                hideEnergy={nutrition.hide_energy}
                onMealLogged={refresh}
              />
            </details>
            <StarterRecipes place="above" starter={starter} busy={busy} onAdd={addStarterRecipes} />
            <div className="recipe-grid">
              {shownRecipes.length === 0 ? (
                <section className="panel empty">
                  <h2>
                    {onlyFavorites
                      ? '收藏里还没有菜谱'
                      : recipes.length
                        ? '没有找到这样的菜'
                        : '还没有菜谱'}
                  </h2>
                  {onlyFavorites && <p>先在下面的菜谱上点「收藏」，它就会留在这份清单里。</p>}
                </section>
              ) : (
                shownRecipes.map((r) => (
                  <section className="panel recipe" key={r.id}>
                    <RecipeArt dish={r.name} names={r.ingredients.map((i) => i.name).join('、')} />
                    <h2>{r.name}</h2>
                    <p className="card-meta">
                      <span>
                        <Icon name="clock" />
                        {r.minutes} 分钟
                      </span>
                      {r.servings !== 1 && <span>{r.servings} 人份</span>}
                      {r.cooking_methods.length > 0 && (
                        <span className="methods">
                          {r.cooking_methods.map((m, n) => (
                            <span className="tag" key={n}>
                              {methodName(m)}
                            </span>
                          ))}
                        </span>
                      )}
                    </p>
                    <details className="recipe-contents">
                      <summary>食材与做法</summary>
                      <ul>
                        {r.ingredients.map((i, n) => (
                          <li key={n}>
                            {i.name}
                            {i.optional ? '（可选）' : ''}
                            <span>
                              {Number(i.quantity)} {units[i.unit]}
                            </span>
                          </li>
                        ))}
                      </ul>
                      <ol>
                        {r.steps.map((s, n) => (
                          <li key={n}>{s}</li>
                        ))}
                      </ol>
                    </details>
                    {nutrition.enabled && (
                      <RecipeNutrition
                        api={api}
                        recipeId={r.id}
                        hideEnergy={nutrition.hide_energy}
                      />
                    )}
                    <div className="row feedback-row">
                      <button
                        className={fbOf(r).favorite ? 'chosen' : ''}
                        aria-pressed={fbOf(r).favorite}
                        disabled={busy}
                        onClick={() =>
                          void perform(() =>
                            saveFeedback(r, {
                              favorite: !fbOf(r).favorite,
                              rating: fbOf(r).rating,
                            }),
                          )
                        }
                      >
                        {fbOf(r).favorite ? '已收藏' : '收藏'}
                      </button>
                      <button
                        className={fbOf(r).rating === 'like' ? 'chosen' : 'secondary'}
                        aria-pressed={fbOf(r).rating === 'like'}
                        disabled={busy}
                        onClick={() =>
                          void perform(() =>
                            saveFeedback(r, { favorite: fbOf(r).favorite, rating: 'like' }),
                          )
                        }
                      >
                        喜欢
                      </button>
                      <button
                        className={fbOf(r).rating === 'dislike' ? 'chosen' : 'secondary'}
                        aria-pressed={fbOf(r).rating === 'dislike'}
                        disabled={busy}
                        onClick={() =>
                          void perform(() =>
                            saveFeedback(r, { favorite: fbOf(r).favorite, rating: 'dislike' }),
                          )
                        }
                      >
                        不喜欢
                      </button>
                      {fbOf(r).rating !== 'neutral' && (
                        <button
                          className="text-button"
                          disabled={busy}
                          onClick={() =>
                            void perform(() =>
                              saveFeedback(r, { favorite: fbOf(r).favorite, rating: 'neutral' }),
                            )
                          }
                        >
                          清除评价
                        </button>
                      )}
                    </div>
                    {savedFeedback && savedFeedback.id === r.id && (
                      <p role="status" className="footnote">
                        {savedFeedback.text}
                      </p>
                    )}
                    <div className="recipe-primary">
                      <button
                        disabled={busy || !userId}
                        onClick={() => setCookingStart({ recipe: r })}
                      >
                        开始做饭
                      </button>
                      <MoreActions>
                        <button className="secondary" onClick={() => addToBasket(r)}>
                          加入采购组合
                        </button>
                        <button
                          disabled={busy}
                          onClick={() =>
                            setPending({
                              recipe: r,
                              servings: r.servings,
                              includeOptional: false,
                              key: crypto.randomUUID(),
                            })
                          }
                        >
                          记录做完这道菜
                        </button>
                        <button
                          className="secondary"
                          disabled={busy}
                          onClick={() => {
                            setEditingRecipe(r);
                            openSection('recipe-editor');
                          }}
                        >
                          编辑菜谱
                        </button>
                        <button
                          className="text-button"
                          disabled={busy}
                          onClick={() => {
                            if (
                              window.confirm('删除「' + r.name + '」？已有用餐与方案历史会保留。')
                            )
                              void perform(async () => {
                                await api(
                                  '/recipes/' + r.id,
                                  'DELETE',
                                  { expected_version: r.version },
                                  crypto.randomUUID(),
                                );
                                if (editingRecipe?.id === r.id) setEditingRecipe(null);
                                await refresh();
                              });
                          }}
                        >
                          删除菜谱
                        </button>
                      </MoreActions>
                    </div>
                  </section>
                ))
              )}
            </div>
            <details
              className="panel saved-plans"
              id="saved-plans"
              open={plans.some((p) => p.status === 'pending') || undefined}
            >
              <summary>
                待做餐食{' '}
                <span className="muted">
                  {plans.filter((p) => p.status === 'pending').length} 餐待确认
                </span>
              </summary>
              {plans.length === 0 ? (
                <p className="muted">还没有存下的方案。</p>
              ) : (
                plans.map((p) => (
                  <div className="history-row" key={p.id}>
                    <div>
                      <h3>
                        {p.snapshot.candidate.recipe.name} · {p.snapshot.candidate.servings} 人份
                      </h3>
                      <button
                        className="text-button"
                        disabled={busy}
                        onClick={() =>
                          void perform(async () =>
                            setPlanHistory({
                              ...planHistory,
                              [p.id]: await api('/plans/' + p.id + '/revisions'),
                            }),
                          )
                        }
                      >
                        查看版本历史
                      </button>
                      {planHistory[p.id] && (
                        <details open>
                          <summary>历史版本（只读）</summary>
                          {planHistory[p.id].map((v) => (
                            <div key={v.version}>
                              <b>
                                版本 {v.version} · {v.snapshot.candidate.recipe.name}
                              </b>
                              <p>
                                {v.snapshot.candidate.servings} 人份 · {v.snapshot.state.date} ·{' '}
                                {v.snapshot.candidate.recipe.minutes} 分钟 ·{' '}
                                {v.snapshot.candidate.can_cook_now
                                  ? '当时库存足够'
                                  : '当时需要补购'}
                              </p>
                              <small>
                                评分 {v.snapshot.candidate.score} ·{' '}
                                {v.snapshot.candidate.include_optional
                                  ? '使用可选配料'
                                  : '不使用可选配料'}
                              </small>
                            </div>
                          ))}
                        </details>
                      )}
                      <small>
                        版本 {p.version} ·{' '}
                        {p.status === 'completed'
                          ? '已完成'
                          : p.status === 'cancelled'
                            ? '已取消'
                            : '待确认'}
                      </small>
                    </div>
                    {p.status === 'pending' && (
                      <div className="row">
                        {p.snapshot.candidate.shopping.length > 0 && (
                          <button
                            className="secondary"
                            disabled={busy}
                            onClick={() =>
                              void perform(async () => {
                                await mutation('/shopping', {
                                  plan_id: p.id,
                                  expected_version: p.version,
                                });
                                setTab('shopping');
                              })
                            }
                          >
                            准备采购
                          </button>
                        )}
                        <button
                          className="secondary"
                          disabled={busy}
                          onClick={() =>
                            void perform(async () => {
                              await mutation('/plans/' + p.id + '/revisions', {
                                recipe_id: p.snapshot.candidate.recipe.id,
                                constraints: p.snapshot.request,
                                expected_version: p.version,
                              });
                              await refresh();
                              setNotice('方案已按最新库存更新');
                            })
                          }
                        >
                          按当前库存更新
                        </button>
                        <button
                          className="text-button"
                          disabled={busy}
                          onClick={() =>
                            void perform(async () => {
                              await mutation('/plans/' + p.id + '/cancel', {
                                expected_version: p.version,
                              });
                              await refresh();
                              setNotice('已取消待做餐食，库存未改变');
                            })
                          }
                        >
                          取消方案
                        </button>
                        <button
                          disabled={busy}
                          onClick={() =>
                            setPending({
                              recipe: p.snapshot.candidate.recipe,
                              servings: p.snapshot.candidate.servings,
                              includeOptional: !!p.snapshot.candidate.include_optional,
                              key: crypto.randomUUID(),
                              planId: p.id,
                              version: p.version,
                            })
                          }
                        >
                          确认做完
                        </button>
                      </div>
                    )}
                  </div>
                ))
              )}
            </details>
            <RecipeEditor
              key={editingRecipe?.id || 'new'}
              initial={editingRecipe}
              onClose={() => setEditingRecipe(null)}
              items={items}
              api={api}
              perform={perform}
              busy={busy}
              refresh={refresh}
            />
            <StarterRecipes place="below" starter={starter} busy={busy} onAdd={addStarterRecipes} />
          </>
        )}
        {tab === 'receipts' && <ReceiptPanel api={api} items={items} onChanged={refresh} />}
        {tab === 'discovery' && (
          <DiscoveryPanel
            api={api}
            items={items}
            seed={discoverySeed}
            onChanged={refresh}
            onRecommend={recommendWith}
          />
        )}
        {tab === 'shopping' && (
          <ShoppingPanel
            key={'shopping:' + token}
            refreshSignal={shoppingRefresh}
            focusId={shoppingFocus}
            api={api}
            items={items}
            onChanged={refresh}
          />
        )}
        {tab === 'nutrition' &&
          (!nutrition.loaded ? (
            <p className="muted">正在读取…</p>
          ) : nutrition.enabled ? (
            <NutritionPage
              api={api}
              mutation={mutation}
              perform={perform}
              busy={busy}
              items={items}
              onInventoryChanged={refresh}
            />
          ) : (
            <NutritionIntro
              api={api}
              mutation={mutation}
              perform={perform}
              busy={busy}
              onEnabled={(saved) =>
                setNutrition({
                  enabled: saved.enabled,
                  hide_energy: saved.hide_energy,
                  loaded: true,
                })
              }
              onSettings={() => openPage('settings')}
            />
          ))}
        {tab === 'history' && (
          <HistoryPage
            meals={history}
            busy={busy}
            api={api}
            mutation={mutation}
            perform={perform}
            refresh={refresh}
            onDurationSaved={(id, data) => {
              setHistory((rows) => rows.map((row) => (row.id === id ? { ...row, ...data } : row)));
              setNotice('用时已保存，库存未改变');
            }}
          />
        )}
        {tab === 'settings' && (
          <>
            <PreferencesPanel api={api} perform={perform} busy={busy} items={items} />
            <NutritionSettings
              api={api}
              mutation={mutation}
              perform={perform}
              busy={busy}
              onSaved={(saved) =>
                setNutrition({
                  enabled: saved.enabled,
                  hide_energy: saved.hide_energy,
                  loaded: true,
                })
              }
            />
          </>
        )}
        {pending && (
          <CookedDialog
            key={pending.key}
            meal={pending}
            items={items}
            batches={batches}
            busy={busy}
            notice={notice}
            perform={perform}
            onClose={() => setPending(null)}
            onConfirm={(body) => recordCooked(pending, body)}
          />
        )}
      </main>
    </div>
  );
}
