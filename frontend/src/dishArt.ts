// Which foods a dish's picture shows, worked out from its ingredient names alone, so every recipe
// (saved, imported or just typed in) gets a picture without any image files or network calls.

export type Kind =
  | 'noodle'
  | 'rice'
  | 'bread'
  | 'meat'
  | 'fish'
  | 'tofu'
  | 'egg'
  | 'tomato'
  | 'mushroom'
  | 'root'
  | 'greens'
  | 'dairy'
  | 'fruit'
  | 'seasoning'
  | 'oil'
  | 'banana'
  | 'generic';

// Seasonings and water are in most recipes and say nothing about how the dish looks.
const SEASONING =
  /^(食用|花生|橄榄|菜籽|玉米|芝麻|香|麻)?油$|盐$|糖$|醋$|酱油$|生抽|老抽|蚝油|料酒|胡椒|花椒|八角|桂皮|香叶|淀粉|味精|鸡精|孜然|咖喱|^(生|老)?姜$|^(大)?蒜$|^(小|香|大)?葱$|^(清)?水$|酱$/;

// Checked in this order, so 鸡蛋 is an egg and not meat, 牛奶 is milk, 土豆 a root, 番茄 not 茄子.
const RULES: [Kind, RegExp][] = [
  ['tomato', /番茄|西红柿/],
  ['egg', /蛋/],
  ['dairy', /奶|芝士|奶酪/],
  ['fruit', /苹果|香蕉|梨|橙|橘|桔|柚|葡萄|草莓|蓝莓|芒果|猕猴桃|西瓜|樱桃|菠萝|柠檬/],
  ['bread', /面包|吐司|馒头|饼|包子/],
  ['noodle', /面|粉丝|米粉|河粉|乌冬|通心粉/],
  ['root', /土豆|马铃薯|萝卜|红薯|紫薯|山药|南瓜|玉米|芋/],
  ['rice', /饭|米/],
  ['fish', /鱼|虾|蟹|贝|蛤|蚌|鱿|墨鱼|海鲜/],
  ['meat', /肉|鸡|鸭|鹅|牛|猪|羊|排骨|培根|火腿|香肠|腊/],
  ['tofu', /豆腐|豆干|腐竹|千张/],
  ['mushroom', /菇|菌|蘑|木耳/],
  ['greens', /菜|兰花|菠|芹|瓜|椒|豆芽|茄|韭|笋|葱|蒜苔|豆角|豌豆|荷兰豆|藕|生菜|苋/],
];

// The order the foods are laid on the plate: the staple first, then what goes with it.
const ORDER: Kind[] = [
  'noodle',
  'rice',
  'bread',
  'meat',
  'fish',
  'tofu',
  'egg',
  'tomato',
  'mushroom',
  'root',
  'greens',
  'dairy',
  'fruit',
];

export function kindOf(name: string): Kind | null {
  const text = name.trim();
  if (!text || SEASONING.test(text)) return null;
  for (const [kind, pattern] of RULES) if (pattern.test(text)) return kind;
  return null;
}

// A stock tile shows one food on its own; cooking oil gets a bottle and other seasonings a jar,
// so they tell apart from each other and from the plain bowl.
export function badgeKind(name: string): Kind {
  const text = name.trim();
  if (/油$/.test(text) && !/酱油|蚝油/.test(text)) return 'oil';
  if (/香蕉|芭蕉/.test(text)) return 'banana';
  return kindOf(text) || (SEASONING.test(text) ? 'seasoning' : 'generic');
}

// At most three foods, so the picture stays readable at card size. A dish of only unknown
// ingredients still gets a plate with something on it.
export function dishKinds(names: string[], limit = 3): Kind[] {
  const found = new Set<Kind>();
  for (const name of names) {
    const kind = kindOf(name);
    if (kind) found.add(kind);
  }
  const kinds = ORDER.filter((kind) => found.has(kind)).slice(0, limit);
  return kinds.length ? kinds : ['generic'];
}

// The tile behind the plate takes the colour of the first food on it.
export const TONES: Record<Kind, string> = {
  noodle: '#f3ead3',
  rice: '#eef0e2',
  bread: '#f4e7d2',
  meat: '#f5e1da',
  fish: '#e3ecf0',
  tofu: '#f3eedf',
  egg: '#f2ecd2',
  tomato: '#f6e3d8',
  mushroom: '#efe6dc',
  root: '#f6e7d4',
  greens: '#e6efdc',
  dairy: '#e6edf2',
  fruit: '#f6ecd2',
  seasoning: '#ece8de',
  oil: '#f3edd6',
  banana: '#f6ecd2',
  generic: '#edf0df',
};
