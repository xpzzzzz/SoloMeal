import type { ReactNode } from 'react';
import { minutesLine, needsLine } from './recommendationText';
import { Icon, RecipeArt } from './ui';

// The top of a dish card: a picture, the name, how long it takes and what is missing. The home
// page and the assistant show the same facts the same way; each adds its own fold and buttons.
export default function RecommendationCard({
  candidate: c,
  tags,
  fold,
  children,
}: {
  candidate: any;
  tags: string[];
  fold?: ReactNode;
  children: ReactNode;
}) {
  const minutesText = minutesLine(c.time_estimate),
    needs = needsLine(c);
  return (
    <article className="recommendation-card">
      <RecipeArt
        dish={c.recipe.name}
        names={(c.recipe.ingredients || []).map((i: any) => i.name).join('、')}
      />
      <div className="card-body">
        <h3>
          {c.recipe.name}
          {Number(c.servings) !== 1 && ` · ${c.servings} 人份`}
        </h3>
        <p className="card-meta">
          {minutesText && (
            <span>
              <Icon name="clock" />
              {minutesText}
            </span>
          )}
          {needs && (
            <span className={c.can_cook_now ? 'ready' : 'missing'}>
              <Icon name={c.can_cook_now ? 'check' : 'cart'} />
              {needs}
            </span>
          )}
        </p>
        {tags.length > 0 && (
          <p className="card-tags">
            {tags.map((tag) => (
              <span className="tag" key={tag}>
                {tag}
              </span>
            ))}
          </p>
        )}
        {fold}
      </div>
      {children}
    </article>
  );
}
