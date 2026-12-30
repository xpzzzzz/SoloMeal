// Which foods a dish's picture shows, worked out from its ingredient names alone, so every recipe
// (saved, imported or just typed in) gets a picture without any image files or network calls.

export type Kind =
  | 'noodle'
  | 'rice'
  | 'bread'
  | 'belly'
  | 'beef'
  | 'ribs'
  | 'poultry'
  | 'meat'
  | 'fish'
  | 'shrimp'
  | 'clam'
  | 'tofu'
  | 'egg'
  | 'tomato'
  | 'eggplant'
  | 'broccoli'
  | 'cauliflower'
  | 'cabbage'
  | 'cucumber'
  | 'gourd'
  | 'beans'
  | 'stalks'
  | 'potato'
  | 'corn'
  | 'root'
  | 'carrot'
  | 'mushroom'
  | 'pepper'
  | 'hotpepper'
  | 'onion'
  | 'greens'
  | 'seaweed'
  | 'nuts'
  | 'chili'
  | 'dairy'
  | 'fruit'
  | 'seasoning'
  | 'oil'
  | 'banana'
  | 'generic';

// Seasonings and water are in most recipes and say nothing about how the dish looks.
const SEASONING =
  /^(食用|花生|橄榄|菜籽|玉米|芝麻|香|麻)?油$|盐$|糖$|醋$|酱油$|生抽|老抽|蚝油|料酒|胡椒|花椒|八角|桂皮|香叶|淀粉|味精|鸡精|孜然|咖喱|^(白|黑)?芝麻$|^(生|老)?姜$|^(大)?蒜$|^(小|香|大)?葱$|^(清)?水$|酱$/;

// Checked in this order, so 鸡蛋 is an egg and not a drumstick, 牛奶 is milk, 番茄 not 茄子,
// 玉米 and 花生米 no rice, and 洋葱 no spring onion.
const RULES: [Kind, RegExp][] = [
  ['tomato', /番茄|西红柿/],
  ['egg', /蛋/],
  ['dairy', /奶|芝士|奶酪/],
  [
    'fruit',
    /苹果|香蕉|梨|橙|橘|桔|柚|葡萄|草莓|蓝莓|芒果|猕猴桃|西瓜|哈密瓜|樱桃|菠萝|柠檬|牛油果/,
  ],
  ['bread', /面包|吐司|馒头|饼|包子|面粉/],
  ['noodle', /面|粉丝|米粉|河粉|乌冬|通心粉/],
  ['chili', /干辣椒|红辣椒|小米椒|小米辣|剁椒|泡椒/],
  ['nuts', /花生|腰果|核桃|杏仁|坚果|松子/],
  ['carrot', /胡萝卜/],
  ['corn', /玉米/],
  ['potato', /土豆|马铃薯|山药|芋/],
  ['root', /萝卜|红薯|紫薯|南瓜/],
  ['shrimp', /虾/],
  ['rice', /饭|米|燕麦/],
  ['clam', /蛤|贝|蚌|蛏|螺/],
  ['fish', /鱼|蟹|鱿|海鲜/],
  ['ribs', /排骨|肋排|小排/],
  ['beef', /牛|羊/],
  ['poultry', /鸡|鸭|鹅/],
  ['belly', /五花/],
  ['meat', /肉|猪|培根|火腿|香肠|腊/],
  ['tofu', /豆腐|豆干|腐竹|千张/],
  ['mushroom', /菇|菌|蘑|木耳/],
  ['seaweed', /紫菜|海带/],
  ['hotpepper', /尖椒|辣椒|杭椒|线椒/],
  ['pepper', /椒/],
  ['eggplant', /茄/],
  ['broccoli', /西兰花|西蓝花/],
  ['cauliflower', /菜花|花菜/],
  ['cucumber', /黄瓜|青瓜|西葫芦|丝瓜|苦瓜/],
  ['gourd', /瓜/],
  ['cabbage', /大白菜|^白菜|娃娃菜|包菜|卷心菜|圆白菜|甘蓝|生菜/],
  ['beans', /豆角|四季豆|豇豆|扁豆|豌豆|荷兰豆|毛豆/],
  ['onion', /洋葱/],
  ['stalks', /韭|芹|蒜苔|蒜苗|芦笋/],
  ['greens', /菜|兰花|菠|笋|豆芽|藕|苋|葱/],
];

// The order the foods are laid on the plate: the staple first, then what goes with it.
const ORDER: Kind[] = [
  'noodle',
  'rice',
  'bread',
  'beef',
  'ribs',
  'belly',
  'poultry',
  'meat',
  'fish',
  'shrimp',
  'clam',
  'tofu',
  'egg',
  'tomato',
  'eggplant',
  'broccoli',
  'cauliflower',
  'cabbage',
  'cucumber',
  'gourd',
  'beans',
  'stalks',
  'potato',
  'corn',
  'root',
  'carrot',
  'mushroom',
  'pepper',
  'hotpepper',
  'onion',
  'greens',
  'seaweed',
  'nuts',
  'chili',
  'dairy',
  'fruit',
];

// What the dish is served in, from the way its name ends or says it is cooked.
export type Vessel = 'plate' | 'bowl' | 'soup' | 'pot';
export function vesselOf(dish: string): Vessel {
  const name = dish.trim();
  if (/汤$|粥$|羹$/.test(name) && !/蛋羹$/.test(name)) return 'soup';
  if (/面$|面条$|粉$|饭$|蛋羹$/.test(name)) return 'bowl';
  return /炖|焖|煲|牛腩|火锅/.test(name) ? 'pot' : 'plate';
}

// Tomato colours a soup, rice whitens it, seaweed leaves it clear.
export function brothOf(kinds: Kind[]): string {
  if (kinds.includes('tomato')) return '#f4c7a1';
  return kinds.includes('rice') ? '#fdfaf0' : '#f5ebc8';
}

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
  belly: '#f5e1da',
  beef: '#f1ddd6',
  ribs: '#f4e2d3',
  poultry: '#f7e8d2',
  meat: '#f5e1da',
  fish: '#e3ecf0',
  shrimp: '#f7e4da',
  clam: '#e6ecea',
  tofu: '#f3eedf',
  egg: '#f2ecd2',
  tomato: '#f6e3d8',
  eggplant: '#e9e1ee',
  broccoli: '#e2eddc',
  cauliflower: '#eaf0dc',
  cabbage: '#eaf2dd',
  cucumber: '#e3eedb',
  gourd: '#e8f0dd',
  beans: '#e5eed8',
  stalks: '#e7efd9',
  potato: '#f4ead4',
  corn: '#f8efcf',
  carrot: '#f8e6d3',
  mushroom: '#efe6dc',
  pepper: '#e6efdc',
  hotpepper: '#e6efdc',
  onion: '#f0e4ec',
  seaweed: '#e2eae4',
  nuts: '#f3e8d6',
  chili: '#f6e0da',
  root: '#f6e7d4',
  greens: '#e6efdc',
  dairy: '#e6edf2',
  fruit: '#f6ecd2',
  seasoning: '#ece8de',
  oil: '#f3edd6',
  banana: '#f6ecd2',
  generic: '#edf0df',
};
