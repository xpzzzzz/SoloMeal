import type { ReactNode } from 'react';
import { dishNote, mealName, riceText, type ArrangedDish, type ArrangedMeal } from './scheduleText';
import { RecipeArt } from './ui';

// One row per meal, the same on the home page and under the assistant's answer.
export default function ArrangedMeals({
  meals,
  today,
  foods,
  actions,
}: {
  meals: ArrangedMeal[];
  today: string;
  // What is in a dish, for its picture, where the arrangement does not carry it.
  foods?: (dish: ArrangedDish) => string[];
  actions?: (meal: ArrangedMeal, dish: ArrangedDish, index: number) => ReactNode;
}) {
  return (
    <ul className="arranged-meals">
      {meals.map((meal) => (
        <li key={meal.date + meal.slot} data-change={meal.change} data-date={meal.date}>
          <h3>
            {mealName(meal, today)}
            {meal.servings !== 1 && <small> · {meal.servings} 人份</small>}
            {meal.change === 'changed' && <span className="tag">改了</span>}
          </h3>
          {meal.dishes.map((dish, index) => {
            const note = dishNote(dish);
            return (
              <div className="arranged-dish" key={dish.recipe_id} data-state={dish.state}>
                <RecipeArt
                  compact
                  dish={dish.name}
                  names={(dish.foods || foods?.(dish) || []).join('、')}
                />
                <div>
                  <b>{dish.name}</b>
                  <p>
                    {dish.minutes !== null && <span>{dish.minutes} 分钟</span>}
                    <span className={note.tone}>{note.text}</span>
                  </p>
                </div>
                {actions?.(meal, dish, index)}
              </div>
            );
          })}
          {meal.rice && <p className="arranged-rice">{riceText(meal)}</p>}
        </li>
      ))}
    </ul>
  );
}
