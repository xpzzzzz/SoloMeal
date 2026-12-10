type Target = {
  tagName: string;
  open?: boolean;
  scrollIntoView(options?: ScrollIntoViewOptions): void;
  querySelector(selector: string): { focus(options?: FocusOptions): void } | null;
};

type Options = {
  frames?: number;
  nextFrame?: (callback: () => void) => unknown;
  find?: (id: string) => Target | null;
};

// Callers often switch tabs and open a section in the same tick. React may not have rendered the
// new page by the next animation frame, so keep looking for a short while instead of giving up.
export function openSection(id: string, options: Options = {}) {
  const {
    frames = 60,
    nextFrame = (callback) => requestAnimationFrame(callback),
    find = (key) => document.getElementById(key) as Target | null,
  } = options;
  nextFrame(() => {
    const element = find(id);
    if (!element) {
      if (frames > 1) openSection(id, { frames: frames - 1, nextFrame, find });
      return;
    }
    if (element.tagName === 'DETAILS') element.open = true;
    element.scrollIntoView({ block: 'start', behavior: 'smooth' });
    element.querySelector('summary')?.focus({ preventScroll: true });
  });
}
