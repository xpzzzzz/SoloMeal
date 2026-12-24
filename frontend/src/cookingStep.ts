// What a cook needs to see at one step, worked out from the step's own words.
export type Food = { name: string; amount: string };

// A step rarely repeats an ingredient's full name: it says 放油 for 食用油 and 蛋液 for 鸡蛋.
const SHORT_NAMES = [/油/, /蛋/, /盐/, /糖/, /醋/, /葱/, /姜/, /蒜/, /米|饭/, /面/, /番茄|西红柿/];

function mentions(step: string, food: Food, all: Food[]) {
  if (step.includes(food.name)) return true;
  return SHORT_NAMES.some(
    (short) =>
      short.test(food.name) &&
      short.test(step) &&
      // 油 says nothing about which of two oils is meant, and 酱油 is not the cooking oil.
      all.filter((f) => short.test(f.name)).length === 1,
  );
}

/**
 * The ingredients a step mentions. An amount needed in several steps is the whole dish's, so it is
 * marked 共: nobody should add the salt twice.
 */
export function stepFoods(steps: string[], index: number, foods: Food[]): Food[] {
  return foods
    .filter((food) => mentions(steps[index] ?? '', food, foods))
    .map((food) =>
      steps.filter((step) => mentions(step, food, foods)).length > 1
        ? { ...food, amount: `共 ${food.amount}` }
        : food,
    );
}

/** The larger the letters, the farther away they can be read; a long step has to fit as well. */
export function stepSize(step: string) {
  const length = step.trim().length;
  return length <= 14 ? 'huge' : length <= 34 ? 'large' : length <= 80 ? 'medium' : 'small';
}

export function clock(ms: number) {
  const seconds = Math.floor(ms / 1000);
  const two = (n: number) => String(n).padStart(2, '0');
  return `${two(Math.floor(seconds / 60))}:${two(seconds % 60)}`;
}
