// The same way @remotion/layout-utils measures: a hidden span in the page, so wrapping equals what is drawn.
let probe: HTMLSpanElement | null = null;
let page: HTMLElement;
const cache = new Map<string, number>();
// The span stands beside the page, not in it: the page as text names a finished piece of the reel, and the phrase measured
// last would make every piece stale.
export const setMeasureHost = (host: HTMLElement, root: HTMLElement) => {
  probe = document.createElement("span");
  Object.assign(probe.style, { position: "absolute", left: "-20000px", top: "0", whiteSpace: "pre", display: "inline-block", visibility: "hidden" });
  host.appendChild(probe);
  page = root;
  cache.clear();
};
export const measureText = (o: { text: string; fontFamily: string; fontSize: number; fontWeight: number; letterSpacing?: string; textTransform?: string }) => {
  const key = JSON.stringify(o);
  let width = cache.get(key);
  if (width === undefined) {
    const p = probe!;
    p.textContent = o.text;
    Object.assign(p.style, { fontFamily: o.fontFamily, fontSize: `${o.fontSize}px`, fontWeight: String(o.fontWeight),
      letterSpacing: o.letterSpacing ?? "normal", textTransform: o.textTransform ?? "none" });
    // the Studio shows the page scaled down: divide the scale out, or the lines would break differently there
    width = p.getBoundingClientRect().width / (page.getBoundingClientRect().width / 1080 || 1);
    cache.set(key, width);
  }
  return { width };
};
