import { useEffect, useState } from 'react';

// True while the reader moves down the page, so a floating button can step aside; any move back up
// brings it back. Small jitters of the thumb do not count.
export function useScrollingDown(slack = 8): boolean {
  const [down, setDown] = useState(false);
  useEffect(() => {
    let last = scrollY;
    const onScroll = () => {
      const now = Math.max(0, scrollY);
      if (now > 0 && Math.abs(now - last) < slack) return;
      setDown(now > last);
      last = now;
    };
    addEventListener('scroll', onScroll, { passive: true });
    return () => removeEventListener('scroll', onScroll);
  }, [slack]);
  return down;
}
