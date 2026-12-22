import { useState } from 'react';
import { fitTags } from './nutritionText';
import RecommendationCard from './RecommendationCard';
import {
  amountsLine,
  cardTags,
  oldResultText,
  purchaseLines,
  recommendedDishes,
} from './recommendationText';

// The dishes a finished recommendation picked. Every fact comes from the stored query result; the
// sentence above the cards is the only part the model wrote, and the server has checked it.
export default function AgentDishes({
  run,
  busy,
  hideEnergy,
  onCook,
  onAdd,
}: {
  run: any;
  busy: boolean;
  hideEnergy: boolean;
  onCook: (candidate: any) => void;
  onAdd: (candidate: any) => void;
}) {
  const [extra, setExtra] = useState(0);
  const { cards, rest, result } = recommendedDishes(run);
  const shown = [...cards, ...rest.slice(0, extra)],
    left = rest.length - extra;
  if (!cards.length && !rest.length) return null;
  const old = oldResultText(result.as_of, new Date());
  return (
    <div className="agent-dishes">
      {old && <p className="muted">{old}</p>}
      {shown.length > 0 && (
        <div className="recommendation-cards">
          {shown.map((c: any) => (
            <RecommendationCard
              key={c.recipe.id}
              candidate={c}
              tags={cardTags(
                c,
                c.nutrition && result.nutrition?.status === 'ok'
                  ? fitTags(c.nutrition, hideEnergy)
                  : [],
                'default',
              )}
              fold={
                <details className="card-why">
                  <summary>{c.can_cook_now ? '用量' : '用量和采购'}</summary>
                  <p>{amountsLine(c)}</p>
                  {purchaseLines(c).map((line) => (
                    <p key={line}>{line}</p>
                  ))}
                </details>
              }
            >
              <div className="recommendation-actions">
                {c.can_cook_now ? (
                  <button disabled={busy} onClick={() => onCook(c)}>
                    开始做饭
                  </button>
                ) : (
                  <button disabled={busy} onClick={() => onAdd(c)}>
                    加入采购组合
                  </button>
                )}
              </div>
            </RecommendationCard>
          ))}
        </div>
      )}
      {left > 0 && (
        <button className="text-button" onClick={() => setExtra(extra + 3)}>
          {shown.length ? `再看几道（还有 ${left} 道）` : `看看能选的 ${left} 道菜`}
        </button>
      )}
    </div>
  );
}
