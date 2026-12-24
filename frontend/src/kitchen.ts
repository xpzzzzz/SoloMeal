import { methodName } from './cookingMethods';

export type Api = (path: string, method?: string, body?: unknown, key?: string) => Promise<any>;
export type Perform = (action: () => Promise<void>) => Promise<void>;

export type Ingredient = { id: string; name: string; unit: string; is_staple?: boolean };
export type Batch = {
  id: string;
  ingredient_id?: string;
  name: string;
  quantity: string;
  unit: string;
  location: string;
  expires_on: string | null;
  expiry_status: string;
  expiry_source: string;
  archived: boolean;
  version: number;
};
export type Rating = 'neutral' | 'like' | 'dislike';
export type Feedback = {
  recipe_id: string;
  favorite: boolean;
  rating: Rating;
  version: number;
  updated_at: string | null;
};
export type Recipe = {
  id: string;
  name: string;
  version: number;
  source: string;
  source_type?: string;
  source_ref?: string | null;
  minutes: number;
  servings: number;
  equipment: string[];
  steps: string[];
  cooking_methods: string[];
  feedback?: Feedback;
  ingredients: {
    ingredient_id: string;
    name: string;
    quantity: string;
    unit: string;
    optional?: boolean;
  }[];
};
// The built-in dishes this kitchen does not have, and whether it ever had any of them.
export type Starter = { total: number; missing: number; installed: boolean };
export type Cook = {
  id: string;
  recipe: Recipe;
  servings: number;
  status: string;
  created_at?: string | null;
  actual_minutes: number | null;
  duration_source: string | null;
  feedback_version: number;
};
export const units: Record<string, string> = {
  g: '克',
  kg: '千克',
  ml: '毫升',
  l: '升',
  piece: '个',
};
// A recipe the server never annotated reads as the empty state, the same way the backend does.
export const fbOf = (recipe: Recipe): Feedback =>
  recipe.feedback ?? {
    recipe_id: recipe.id,
    favorite: false,
    rating: 'neutral',
    version: 0,
    updated_at: null,
  };
// The panel already says this once above the cards, so a card leaves it out.
export const NO_HISTORY = '暂无完成记录，偏好仍在积累';
export function preferenceText(candidate: any) {
  const p = candidate.personalization;
  if (!p?.enabled) return '个性化排序已关闭';
  const reason = p.reasons?.[0];
  if (reason?.type === 'feedback')
    return reason.rating === 'dislike'
      ? '根据你的不喜欢评价降低排序'
      : '根据你的收藏/喜欢评价提高排序';
  if (!p.history_count) return NO_HISTORY;
  if (reason?.type === 'method')
    return `最近${reason.window_count}次完成记录中${reason.occurrence_count}次使用${methodName(reason.method)}${reason.window_count < 5 ? '，偏好仍在积累' : ''}`;
  const line = candidate.recipe.ingredients.find(
    (i: any) => i.ingredient_id === reason?.ingredient_id,
  );
  return line
    ? `最近${reason.window_count}次完成记录中${reason.occurrence_count}次使用${line.name}${reason.window_count < 5 ? '，偏好仍在积累' : ''}`
    : '基于最近完成记录个性化排序';
}
