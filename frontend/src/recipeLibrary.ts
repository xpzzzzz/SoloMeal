// How the recipe library is listed and searched, kept apart from the page so it can be tested.
type Line = {
  name: string;
  quantity: string | number;
  unit: string;
  optional?: boolean;
  is_staple?: boolean;
};
type Listed = {
  name: string;
  source_type?: string;
  source_ref?: string | null;
  ingredients: Line[];
};

// What makes the dish first and most of it first, then the seasoning, then what can be left out.
export function inCookingOrder<L extends Line>(lines: L[]): L[] {
  const group = (l: L) => (l.optional ? 2 : l.is_staple ? 1 : 0);
  return [...lines].sort(
    (a, b) =>
      group(a) - group(b) ||
      Number(b.unit === 'piece') - Number(a.unit === 'piece') ||
      Number(b.quantity) - Number(a.quantity),
  );
}

// The person's own dishes come first, by how the name is read. The built-in ones follow in their
// own order, best known first, which their source_ref starts with.
export function inLibraryOrder<T extends Listed>(recipes: T[]): T[] {
  const place = (r: T) => (r.source_type === 'starter' ? r.source_ref || '' : '');
  return recipes
    .map((r) => ({ ...r, ingredients: inCookingOrder(r.ingredients) }))
    .sort(
      (a, b) =>
        (place(a) < place(b) ? -1 : place(a) > place(b) ? 1 : 0) ||
        a.name.localeCompare(b.name, 'zh-CN'),
    );
}

// 土豆 finds 酸辣土豆丝 by its name and 地三鲜 by what is in it.
export function matchesRecipe(recipe: Listed, query: string): boolean {
  const wanted = query.trim();
  return recipe.name.includes(wanted) || recipe.ingredients.some((i) => i.name.includes(wanted));
}
