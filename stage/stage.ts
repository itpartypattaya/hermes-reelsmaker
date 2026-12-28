// One drawing code for the Studio preview and the final render. No network, no innerHTML writes: a person's words go
// in as text only. seek(frame) is a pure function of the frame: no CSS transitions, no timers.
import { setMeasureHost } from "./measure";
import { glue, fitSize } from "./phrase";
import { buildChunks, bestSplit, toLines, height, GEO, MAX_LINES, MAX_W, LEFT, SUB_BOTTOM, TRACK, inKeep, Word } from "./captions";

const FPS = 30;
type Css = Partial<CSSStyleDeclaration>;
type Props = {
  brand: { primary: string; accent: string; light: string; textOnPrimary: string; textOnAccent: string };
  font: string;
  captions?: { words: Word[]; top?: number; spans?: [number, number][] };   // spans: seconds of each clip, by "seg" of a word
  hook?: { from: number; to: number; lines: string[]; y?: number };          // frames of the reel
  frame?: { window: [number, number, number, number]; radius: number; label?: string };
  end?: { from: number; to: number; lines: string[] };                        // full-screen end card
  debugCode?: boolean;                                                        // frame number as 12 blocks, for the checks
};
const el = (parent: HTMLElement, css: Css, text?: string) => {
  const e = document.createElement("div");
  Object.assign(e.style, css);
  if (text !== undefined) e.textContent = text;
  parent.appendChild(e);
  return e;
};
const clamp = (v: number) => Math.min(1, Math.max(0, v));
const out3 = (p: number) => 1 - (1 - p) ** 3;
const in3 = (p: number) => p ** 3;
const px = (v: number) => `${v}px`;

export const createStage = (host: HTMLElement, P: Props) => {
  host.textContent = "";
  const root = el(host, { position: "absolute", left: "0", top: "0", width: "1080px", height: "1920px", overflow: "hidden" });
  // Chromium writes a fully opaque picture as RGB and any other as RGBA; the change in mid-stream makes ffmpeg rebuild its
  // filters and lose frames. One see-through corner pixel keeps every capture RGBA (the renderer checks it).
  root.style.clipPath = "polygon(1px 0, 100% 0, 100% 100%, 0 100%, 0 1px, 1px 1px)";
  setMeasureHost(host, root);
  const { brand, font } = P;
  const layer = () => el(root, { position: "absolute", inset: "0", display: "none" });
  const show = (e: HTMLElement, on: boolean) => { const v = on ? "block" : "none"; if (e.style.display !== v) e.style.display = v; };

  // "framed": a field of the brand color with a round window, drawn once
  const field = layer();
  if (P.frame) {
    const [x, y, w, h] = P.frame.window;
    el(field, { position: "absolute", left: px(x), top: px(y), width: px(w), height: px(h), borderRadius: px(P.frame.radius),
      boxShadow: `0 0 0 3000px ${brand.primary}` });
    if (P.frame.label) el(field, { position: "absolute", left: "60px", right: "60px", top: px(y - 160), textAlign: "center",
      color: brand.textOnPrimary, fontFamily: font, fontWeight: "800", fontSize: "76px", lineHeight: "1.12" }, P.frame.label);
  }

  // hook: the kit's "slam" on plates, tone calm (in 14, out 9, rise 30 px, stagger 4)
  const hook = layer();
  const hookLines: { box: HTMLElement; k: number }[] = [];
  if (P.hook) {
    const lines = P.hook.lines.map(glue);
    const size = Math.min(96, ...lines.map((t) => fitSize({ text: t, size: 96, font, weight: 700, maxWidth: 880, padEm: 0.2, tracking: -0.01, ready: true })));
    const col = el(hook, { position: "absolute", left: "60px", top: px(P.hook.y ?? 330), display: "flex", flexDirection: "column", alignItems: "flex-start" });
    lines.forEach((t, k) => hookLines.push({ k, box: el(col, { fontFamily: font, fontWeight: "700", fontSize: px(size), lineHeight: "1.08",
      letterSpacing: "-0.01em", whiteSpace: "pre", padding: "0.05em 0.2em 0.08em", backgroundColor: brand.accent, color: brand.textOnAccent }, t) }));
  }

  // captions, mode "plate": lines are fixed in advance, words are added as they are said
  type Block = { words: Word[]; lines: Word[][]; size: number; top: number; start: number; end: number; from?: number };
  const text = (l: Word[]) => l.map((w, k) => (k && !w.glue ? " " : "") + w.text).join("");
  const blocks: Block[] = [];
  const subs = layer();
  const g = GEO.plate;
  const top = P.captions?.top ?? 1290;
  if (P.captions) {
    const fit = (wl: Word[]): Word[][] => {
      if (wl.length < 2 || toLines(wl, g, font, true).length <= MAX_LINES) return [wl];
      const k = bestSplit(wl);
      if (inKeep(wl[k - 1], wl[k])) return buildChunks(wl.map(({ keep: _k, ...w }) => w), 4, 26).flatMap((c) => fit(c.words)); // as the kit: too long to keep whole
      return [...fit(wl.slice(0, k)), ...fit(wl.slice(k))];
    };
    buildChunks(P.captions.words, 4, 26).forEach((c0) => fit(c0.words).forEach((wl, i, all) => {
      const lines = toLines(wl, g, font, true);
      const size = Math.min(g.size, ...lines.map((l) => fitSize({ text: text(l), size: g.size, font, weight: g.weight, maxWidth: MAX_W, padEm: g.padH / g.size, ready: true })));
      blocks.push({ words: wl, lines, size, start: i ? wl[0].start : c0.start, end: i + 1 < all.length ? all[i + 1][0].start : c0.end,
        top: Math.min(top, Math.floor(SUB_BOTTOM - height(g, size, lines.length))) });
    }));
    // the kit holds a block a little longer and shows it a little earlier; never over a neighbour clip
    blocks.forEach((b) => {
      const span = P.captions!.spans?.[b.words[0].seg];
      b.from = Math.max(b.start - 0.05, span ? span[0] : -Infinity);
      if (span) b.end = Math.min(b.end, span[1]);
    });
  }
  const col = el(subs, { position: "absolute", left: px(LEFT), display: "flex", flexDirection: "column", alignItems: "flex-start", gap: px(g.gap) });
  const plates = [0, 1].map(() => el(col, { fontFamily: font, fontWeight: String(g.weight), lineHeight: String(g.lh), letterSpacing: px(TRACK), whiteSpace: "pre",
    backgroundColor: brand.accent, color: brand.textOnAccent, padding: `${g.padT}px ${g.padH}px ${g.padB}px` }, ""));

  // end card: a full field that fades in
  const end = layer();
  if (P.end) {
    end.style.backgroundColor = brand.primary;
    const c = el(end, { position: "absolute", left: "60px", right: "60px", top: "760px", textAlign: "center", color: brand.textOnPrimary, fontFamily: font, fontWeight: "800", lineHeight: "1.1" });
    P.end.lines.map(glue).forEach((t) => el(c, { fontSize: "104px", whiteSpace: "pre" }, t));
  }

  const code = layer();
  const bits = P.debugCode ? Array.from({ length: 12 }, (_, i) => el(code, { position: "absolute", left: px(180 + i * 60), top: "1640px", width: "60px", height: "60px" })) : [];
  bits.forEach((e) => (e.dataset.bit = "1"));

  // part: "back" is the still field of the framed layout, "front" everything that moves; the Studio draws both
  const seek = (f: number, part: "all" | "back" | "front" = "all") => {
    const t = f / FPS;
    show(field, part !== "front" && !!P.frame);
    if (part === "back") {
      [hook, subs, end, code].forEach((e) => show(e, false));
      return { key: P.frame ? root.innerHTML : "", box: P.frame ? [0, 0, 1080, 1920] : null };
    }
    const H = P.hook;
    const hookOn = !!H && f >= H.from && f < H.to;
    show(hook, hookOn);
    if (H && hookOn) hookLines.forEach(({ box, k }) => {
      const p = out3(clamp((f - H.from - k * 4) / 14));
      const q = in3(clamp((f - (H.to - 9)) / 9));
      box.style.opacity = (p * (1 - q)).toFixed(4);
      box.style.transform = `translateY(${((1 - p) * 30 - q * 24).toFixed(3)}px)`;
    });
    const covered = hookOn && (H!.y ?? 330) + 400 > top;
    const b = covered || (P.end && f >= P.end.from) ? undefined : blocks.find((c) => t >= c.from! - 1e-4 && t < c.end - 1e-4);
    show(subs, !!b);
    if (b) {
      col.style.top = px(b.top);
      plates.forEach((p, i) => {
        const shown = (b.lines[i] ?? []).filter((w) => w === b.words[0] || t >= w.start - 0.03);
        show(p, shown.length > 0);
        const s = text(shown);
        if (p.textContent !== s) p.textContent = s;
        p.style.fontSize = px(b.size);
      });
    }
    const endOn = !!P.end && f >= P.end.from && f < P.end.to;
    show(end, endOn);
    if (P.end && endOn) end.style.opacity = out3(clamp((f - P.end.from + 1) / 10)).toFixed(4);
    show(code, !!P.debugCode);

    bits.forEach((e, i) => { e.style.backgroundColor = (f >> (11 - i)) & 1 ? "#ffffff" : "#000000"; });
    // what is visible: the key names the picture, the box is the only part worth capturing
    const parts: [boolean, HTMLElement[]][] = [[hookOn, hookLines.map((h) => h.box)], [!!b, plates], [!!P.debugCode, bits]];
    let box: number[] | null = null;
    if (field.style.display === "block" || endOn) box = [0, 0, 1080, 1920];
    else parts.forEach(([on, list]) => on && list.forEach((e) => {
      const r = e.getBoundingClientRect(), o = root.getBoundingClientRect(), s = o.width / 1080 || 1;
      if (!r.width) return;
      const c = [(r.left - o.left) / s, (r.top - o.top) / s, (r.right - o.left) / s, (r.bottom - o.top) / s];
      box = box ? [Math.min(box[0], c[0]), Math.min(box[1], c[1]), Math.max(box[2], c[2]), Math.max(box[3], c[3])] : c;
    }));
    return { key: box ? root.innerHTML : "", box };
  };
  // runs of equal pictures and the box around everything visible in [from, to): what the renderer has to capture
  const plan = (from: number, to: number) => {
    const runs: { at: number; n: number; key: string }[] = [];
    let box: number[] | null = null;
    for (let f = from; f < to; f++) {
      const s = seek(f, "front");
      const last = runs[runs.length - 1];
      if (last && last.key === s.key) last.n++; else runs.push({ at: f, n: 1, key: s.key });
      if (s.box) box = box ? [Math.min(box[0], s.box[0]), Math.min(box[1], s.box[1]), Math.max(box[2], s.box[2]), Math.max(box[3], s.box[3])] : [...s.box];
    }
    return { runs, box };
  };
  return { seek, plan, root, blocks: blocks.map((b) => ({ start: b.start, end: b.end, lines: b.lines.map(text), size: b.size, top: b.top })) };
};

// Fonts travel as bytes: the same call works in Hermes Desktop, in a browser and in the renderer, with no file access.
export const loadFont = async (family: string, base64: string) => {
  const bytes = Uint8Array.from(atob(base64), (c) => c.charCodeAt(0));
  const face = new FontFace(family, bytes, { weight: "100 900" });
  document.fonts.add(await face.load());
  if (!document.fonts.check(`700 60px "${family}"`, "Ая")) throw new Error(`font ${family} did not load`);
  return family;
};
(globalThis as any).ReelStage = { createStage, loadFont };
