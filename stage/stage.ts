// One drawing code for the Studio preview and the final render. No network, no innerHTML writes: a person's words go
// in as text only. seek(frame) is a pure function of the frame: no CSS transitions, no timers.
import { measureText, setMeasureHost } from "./measure";
import { glue, fitSize, noBreak } from "./phrase";
import { hasSigns, inWords, need, wordsIn } from "./letters";
import { buildChunks, bestSplit, toLines, height, GEO, MAX_LINES, MAX_W, LEFT, PAUSE, SUB_BOTTOM, TRACK, inKeep, Word } from "./captions";

const FPS = 30;
type Css = Partial<CSSStyleDeclaration>;
// from, to: frames of the reel. zones: where the text may stand, top and bottom in px, the best place first.
type Scene = { id: string; type: "hook" | "title" | "cta" | "cover"; from: number; to: number; text: string; small?: string;
  accent?: number | [number, string];                                         // which word of the text stands out, from 0, or a part of it
  zones?: [number, number][]; logo?: string };
type Props = {
  brand: { primary: string; accent: string; light: string; textOnPrimary: string; textOnAccent: string; mark: string; textOnMark: string };
  fonts: { heading: string; body: string; more?: string[] }; // `more` draw the characters that the others lack
  // spans: seconds of each clip, by "seg" of a word. highlight: the phrase stands whole and the word that is said is marked;
  // without it the words come one by one.
  captions?: { words: Word[]; top?: number; spans?: [number, number][]; highlight?: boolean };
  scenes?: Scene[];
  frame?: { window: [number, number, number, number]; radius: number; logo?: string };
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
// A word on a field of its own. The field goes into the spaces beside it and takes no room: the line stays as it was.
const own = (side: string): Css => ({ display: "inline-block", padding: `0 ${side}`, margin: `0 -${side}` });
// Where no space stands beside it, the field ends with the word: over the neighbour it would hide a part of a letter.
const beside = (left: boolean, right: boolean): Css =>
  ({ ...(left ? { paddingLeft: "1px", marginLeft: "-1px" } : {}), ...(right ? { paddingRight: "1px", marginRight: "-1px" } : {}) });

// How a title is set: the largest and the smallest size, lines at most, the width it may take.
const SET = {
  hook: { most: 112, least: 60, lines: 3, wide: 880, weight: 700 },
  title: { most: 58, least: 44, lines: 2, wide: 880, weight: 700 },
  cover: { most: 136, least: 72, lines: 4, wide: 940, weight: 800 },
  cta: { most: 104, least: 56, lines: 4, wide: 940, weight: 800 },
};
const PITCH = 1.21; // a line with its plate, in sizes of the letters
const IN = 14, OUT = 9, NEXT = 4; // frames: a line comes in, all go out, the next line starts later

/** Lines of a title. The writer's own breaks are kept; without them the words are divided so that the longest line is as
 *  short as it can be, never after a short word or inside a number with its word. */
const divide = (text: string, count: number, width: (line: string) => number): string[] => {
  const words: { text: string; glue?: boolean }[] = [];
  for (const word of glue(text.trim()).split(" ")) {
    if (!hasSigns(word)) { words.push({ text: word }); continue; }
    wordsIn(word).forEach((part, k, all) => {
      if (k && noBreak(all[k - 1], part)) words[words.length - 1].text += part; else words.push({ text: part, glue: k > 0 });
    });
  }
  const joined = (list: typeof words) => list.map((w, k) => (k && !w.glue ? " " : "") + w.text).join("");
  if (count >= words.length) return words.map((w) => w.text);
  let best: string[] = [], least = Infinity;
  const go = (from: number, left: number, lines: string[], most: number) => {
    if (most >= least) return;
    if (left === 1) {
      const line = joined(words.slice(from)), all = Math.max(most, width(line));
      if (all < least) [least, best] = [all, [...lines, line]];
      return;
    }
    for (let to = from + 1; to <= words.length - left + 1; to++) {
      const line = joined(words.slice(from, to));
      go(to, left - 1, [...lines, line], Math.max(most, width(line)));
    }
  };
  go(0, count, [], 0);
  return best;
};

const SMALL = 0.62; // the small line above a title, in sizes of the large one
/** Room above and below the letters of a title, and of its small line, that its writing needs beyond the plate. */
const roomOf = (s: Scene) => ({ large: need(s.text, 0.95, 0.25), small: need(s.small ?? "", 1.1, 0.4) });
const more = ([up, down]: [number, number]) => up + down;
const pad = (up: number, side: string, down: number, [a, b]: [number, number]) => `${(up + a).toFixed(2)}em ${side} ${(down + b).toFixed(2)}em`;

type Placed = { lines: string[]; size: number; small: number; top: number };
/** The size, the lines and the place of a title: the first zone where it stands at a readable size, the largest size there. */
export const setTitle = (s: Scene, font: string): Placed => {
  const rule = SET[s.type], width = (line: string) =>
    measureText({ text: line, fontFamily: font, fontSize: 100, fontWeight: rule.weight, letterSpacing: "-1px" }).width / 100 + 0.4;
  const own = s.text.trim().split("\n").map((line) => line.trim()).filter(Boolean);
  const ways = own.length > 1 ? [own.map(glue)] : Array.from({ length: rule.lines }, (_, i) => divide(own[0], i + 1, width));
  const zones = s.zones?.length ? s.zones : [[330, 1500] as [number, number]];
  const room = roomOf(s), pitch = PITCH + more(room.large);
  let last: Placed | null = null;
  for (const [top, bottom] of zones) {
    let found: Placed | null = null;
    for (const lines of ways) {
      const over = s.small ? SMALL + 0.42 * more(room.small) : 0;
      const size = Math.floor(Math.min(rule.most, ...lines.map((line) => rule.wide / width(line)), (bottom - top) / (lines.length * pitch + over)));
      if (found && size <= found.size) continue;
      const high = size * (lines.length * pitch + over), spare = bottom - top - high;
      found = { lines, size, small: 0, top: Math.round(top + Math.max(0, Math.min(80, spare / 2))) };
    }
    if (found && found.size >= rule.least) { last = found; break; }
    if (!last || (found && found.size > last.size)) last = found;
  }
  const out = last!;
  if (out.size < rule.least) { // no room anywhere: readable all the same, and the checks say what it covers
    out.size = Math.floor(Math.min(rule.least, ...out.lines.map((line) => rule.wide / width(line))));
  }
  if (s.small) {
    const line = measureText({ text: s.small, fontFamily: font, fontSize: 100, fontWeight: 600 }).width / 100 + 0.7;
    out.small = Math.floor(Math.min(Math.max(34, out.size * 0.42), rule.wide / line));
  }
  return out;
};
/** The size of the small line of a card, measured in its own font. It stays readable: what is too long for that goes over to
 *  the next line, and only a word that is wider than the card, an address of a site, is made smaller. */
const setSmall = (text: string, font: string, size: number, wide: number): number => {
  const width = (part: string) => measureText({ text: part, fontFamily: font, fontSize: 100, fontWeight: 500 }).width / 100;
  const fits = (parts: string[]) => (wide - 8) / Math.max(...parts.map(width));
  return Math.floor(Math.min(Math.max(40, Math.min(size * 0.42, fits(text.split("\n")))), fits(text.split(/[ \n]/).flatMap((word) => (hasSigns(word) ? wordsIn(word) : [word])))));
};
const sign = (data: string) => { let h = data.length; for (let i = 0; i < data.length; i++) h = (h * 31 + data.charCodeAt(i)) | 0; return String(h); };

export const createStage = (host: HTMLElement, P: Props) => {
  host.textContent = "";
  const root = el(host, { position: "absolute", left: "0", top: "0", width: "1080px", height: "1920px", overflow: "hidden" });
  // Chromium writes a fully opaque picture as RGB and any other as RGBA; the change in mid-stream makes ffmpeg rebuild its
  // filters and lose frames. One see-through corner pixel keeps every capture RGBA (the renderer checks it).
  root.style.clipPath = "polygon(1px 0, 100% 0, 100% 100%, 0 100%, 0 1px, 1px 1px)";
  setMeasureHost(host, root);
  const { brand } = P, [heading, body] = [P.fonts.heading, P.fonts.body].map((name) => [name, ...(P.fonts.more ?? [])].join(", "));
  const pictures: HTMLImageElement[] = [];
  const picture = (parent: HTMLElement, data: string, css: Css) => {
    const e = document.createElement("img");
    e.src = data;
    e.dataset.mark = sign(data);
    Object.assign(e.style, { objectFit: "contain", display: "block", ...css });
    pictures.push(e);
    parent.appendChild(e);
  };
  const layer = () => el(root, { position: "absolute", inset: "0", display: "none" });
  const show = (e: HTMLElement, on: boolean) => { const v = on ? "block" : "none"; if (e.style.display !== v) e.style.display = v; };

  // "framed": a field of the brand color with a round window, drawn once
  const field = layer();
  if (P.frame) {
    const [x, y, w, h] = P.frame.window;
    el(field, { position: "absolute", left: px(x), top: px(y), width: px(w), height: px(h), borderRadius: px(P.frame.radius),
      boxShadow: `0 0 0 3000px ${brand.primary}` });
    if (P.frame.logo) picture(field, P.frame.logo, { position: "absolute", left: "60px", width: "960px", top: px(y - 84), height: "64px" });
  }

  // Titles: the kit's "slam" on plates, tone calm (rise 30 px). The card at the end is a field of its own.
  type Shown = { s: Scene; layer: HTMLElement; boxes: { box: HTMLElement; k: number }[]; color: string; under: string; size: number };
  const scenes: Shown[] = (P.scenes ?? []).map((s) => {
    const at = setTitle(s, heading), rule = SET[s.type], on = layer(), card = s.type === "cta", room = roomOf(s);
    const boxes: Shown["boxes"] = [];
    const quiet = s.type === "title"; // not to be taken for a caption: the other pair of colours
    const [color, under] = card || quiet ? [brand.textOnPrimary, brand.primary] : [brand.textOnAccent, brand.accent];
    const col = el(on, { position: "absolute", left: "60px", display: "flex", flexDirection: "column", alignItems: "flex-start" });
    const line = (text: string, k: number, css: Css) => boxes.push({ k, box: el(col, { fontFamily: heading, whiteSpace: "pre", ...css }, text) });
    // The accent as a stretch of the text, spaces not counted: a line without spaces may break in the middle of it.
    let [from, to] = [0, 0];
    if (s.accent !== undefined) {
      const words = glue(s.text.trim()).split(/\s+/), [which, part] = Array.isArray(s.accent) ? s.accent : [s.accent, ""];
      const word = words[which] ?? "", at = part ? word.indexOf(part) : -1;
      from = words.slice(0, which).join("").length + Math.max(0, at);
      to = from + (at < 0 ? word : part).length;
    }
    const accent = (box: HTMLElement, text: string) => { // line by line: what is behind is taken off
      let a = -1, b = -1, n = 0;
      for (let i = 0; i < text.length; i++) if (/\S/.test(text[i])) { if (n >= from && n < to) { if (a < 0) a = i; b = i + 1; } n++; }
      [from, to] = [from - n, to - n];
      if (a < 0) return;
      box.textContent = text.slice(0, a);
      el(box, { ...own("0.1em"), ...beside(/\S/.test(text[a - 1] ?? " "), /\S/.test(text[b] ?? " ")),
        backgroundColor: brand.mark, color: brand.textOnMark }, text.slice(a, b));
      box.append(text.slice(b));
    };
    const large: Css = { fontWeight: String(rule.weight), fontSize: px(at.size), lineHeight: "1.08", letterSpacing: "-0.01em" };
    if (card) {
      on.style.backgroundColor = brand.primary;
      Object.assign(col.style, { left: "0", width: "1080px", top: "250px", height: "1250px", alignItems: "center", justifyContent: "center", textAlign: "center" });
      if (s.logo) { const box = el(col, { marginBottom: "72px" }); picture(box, s.logo, { width: "560px", height: "220px" }); boxes.push({ box, k: 0 }); }
      at.lines.forEach((t, k) => line(t, k, { ...large, lineHeight: String(1.08 + more(room.large)), color }));
      if (s.small) {
        const small = s.small.split("\n").map(glue).join("\n");
        line(small, at.lines.length, { fontFamily: body, fontWeight: "500", fontSize: px(setSmall(small, body, at.size, rule.wide)), lineHeight: String(1.3 + more(room.small)),
          marginTop: "36px", maxWidth: px(rule.wide), whiteSpace: "pre-wrap", textWrap: "balance", color } as Css);
      }
    } else {
      col.style.top = px(at.top);
      if (s.small) line(glue(s.small), 0, { fontWeight: "600", fontSize: px(at.small), lineHeight: "1.2", padding: pad(0.14, "0.35em", 0.16, room.small), backgroundColor: brand.primary, color: brand.textOnPrimary });
      at.lines.forEach((t, k) => {
        line(t, k, { ...large, padding: pad(0.05, "0.2em", 0.08, room.large), backgroundColor: under, color });
        accent(boxes[boxes.length - 1].box, t);
      });
      if (s.logo) { const box = el(col, { marginTop: "40px" }); picture(box, s.logo, { width: "360px", height: "120px", objectPosition: "left" }); boxes.push({ box, k: 0 }); }
    }
    return { s, layer: on, boxes, color, under, size: at.size };
  });

  // captions, mode "plate": lines are fixed in advance; the words come as they are said, or all at once with a mark that goes
  type Block = { words: Word[]; lines: Word[][]; size: number; top: number; start: number; end: number; from?: number };
  const text = (l: Word[]) => l.map((w, k) => (k && !w.glue ? " " : "") + w.text).join("");
  const blocks: Block[] = [];
  const subs = layer();
  // one plate for the whole reel: its height does not jump from phrase to phrase
  const [above, below] = need(P.captions?.words.map((w) => w.text).join(" ") ?? "", 1, 0.34);
  const g = { ...GEO.plate, padT: GEO.plate.padT + Math.ceil(above * GEO.plate.size), padB: GEO.plate.padB + Math.ceil(below * GEO.plate.size) };
  const top = P.captions?.top ?? 1290;
  if (P.captions) {
    const fit = (wl: Word[]): Word[][] => {
      if (wl.length < 2 || toLines(wl, g, body, true).length <= MAX_LINES) return [wl];
      const k = bestSplit(wl);
      if (inKeep(wl[k - 1], wl[k])) return buildChunks(wl.map(({ keep: _k, ...w }) => w), 4, 26).flatMap((c) => fit(c.words)); // as the kit: too long to keep whole
      return [...fit(wl.slice(0, k)), ...fit(wl.slice(k))];
    };
    // The mark waits for the next word when it comes soon; in a pause it goes out with the end of the word.
    const words = inWords(P.captions.words, PAUSE), said = words.filter((w) => !w.mute);
    said.forEach((w, k) => { const next = said[k + 1]; w.until = next && next.start - w.end < PAUSE ? next.start : w.end; });
    buildChunks(words, 4, 26).forEach((c0) => fit(c0.words).forEach((wl, i, all) => {
      const lines = toLines(wl, g, body, true);
      const size = Math.min(g.size, ...lines.map((l) => fitSize({ text: text(l), size: g.size, font: body, weight: g.weight, maxWidth: MAX_W, padEm: g.padH / g.size, ready: true })));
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
  const plates = [0, 1].map(() => el(col, { fontFamily: body, fontWeight: String(g.weight), lineHeight: String(g.lh), letterSpacing: px(TRACK), whiteSpace: "pre",
    backgroundColor: brand.accent, color: brand.textOnAccent, padding: `${g.padT}px ${g.padH}px ${g.padB}px` }, ""));

  // The words of a line stand for as long as the line does; only their colours change.
  const NONE: Word[] = [], filled: Word[][] = [], spoken = new Map<Word, HTMLElement>();
  const fill = (plate: HTMLElement, i: number, words: Word[]) => {
    if (filled[i] === words) return;
    filled[i]?.forEach((w) => spoken.delete(w));
    filled[i] = words;
    plate.textContent = "";
    words.forEach((w, k) => { if (k && !w.glue) plate.append(" "); spoken.set(w, el(plate, { ...own("8px"), ...beside(!!k && !!w.glue, !!words[k + 1]?.glue) }, w.text)); });
  };
  const paint = (b: Block, t: number) => {
    const last = b.words.filter((w) => !w.mute && (w === b.words[0] || t >= w.start - 0.03)).pop();
    const now = last && t < last.until! - 1e-4 ? last : undefined;
    spoken.forEach((e, w) => { e.style.backgroundColor = w === now ? brand.mark : ""; e.style.color = w === now ? brand.textOnMark : ""; });
  };

  const code = layer();
  const bits = P.debugCode ? Array.from({ length: 12 }, (_, i) => el(code, { position: "absolute", left: px(180 + i * 60), top: "1640px", width: "60px", height: "60px" })) : [];
  bits.forEach((e) => (e.dataset.bit = "1"));

  // part: "back" is the still field of the framed layout, "front" everything that moves; the Studio draws both
  const seek = (f: number, part: "all" | "back" | "front" = "all") => {
    const t = f / FPS;
    show(field, part !== "front" && !!P.frame);
    if (part === "back") {
      [...scenes.map((c) => c.layer), subs, code].forEach((e) => show(e, false));
      return { key: P.frame ? root.innerHTML : "", box: P.frame ? [0, 0, 1080, 1920] : null };
    }
    const on = scenes.filter(({ s, layer }) => { const now = f >= s.from && f < s.to; show(layer, now); return now; });
    on.forEach(({ s, boxes }) => boxes.forEach(({ box, k }) => {
      const still = s.type === "cover";
      // the first picture of a card is not an empty field: a player may stop on it
      const p = still ? 1 : out3(clamp((f - s.from - k * NEXT + (s.type === "cta" ? 1 : 0)) / IN));
      const q = still || s.type === "cta" ? 0 : in3(clamp((f - (s.to - OUT)) / OUT));
      box.style.opacity = (p * (1 - q)).toFixed(4);
      box.style.transform = `translateY(${((1 - p) * 30 - q * 24).toFixed(3)}px)`;
    }));
    // A hook takes the place of the captions: two texts at once are read by nobody.
    const b = on.some(({ s }) => s.type !== "title") ? undefined : blocks.find((c) => t >= c.from! - 1e-4 && t < c.end - 1e-4);
    show(subs, !!b);
    if (b) {
      col.style.top = px(b.top);
      plates.forEach((p, i) => {
        const line = b.lines[i] ?? NONE;
        const shown = P.captions!.highlight ? line : line.filter((w) => w === b.words[0] || t >= w.start - 0.03);
        show(p, shown.length > 0);
        const s = text(shown);
        if (P.captions!.highlight) fill(p, i, line); else if (p.textContent !== s) p.textContent = s;
        p.style.fontSize = px(b.size);
      });
      if (P.captions!.highlight) paint(b, t);
    }
    show(code, !!P.debugCode);

    bits.forEach((e, i) => { e.style.backgroundColor = (f >> (11 - i)) & 1 ? "#ffffff" : "#000000"; });
    // what is visible: the key names the picture, the box is the only part worth capturing
    const seen = [...on.flatMap((c) => c.boxes.map((h) => h.box)), ...(b ? plates : []), ...(P.debugCode ? bits : [])];
    const whole = field.style.display === "block" || on.some(({ s }) => s.type === "cta");
    const box = whole ? [0, 0, 1080, 1920] : around(seen);
    // A hidden layer is not in the picture: a new title must leave the pieces without it as they are.
    const drawn = () => ([...root.children] as HTMLElement[]).filter((e) => e.style.display !== "none").map((e) => e.outerHTML).join("");
    // a picture is named by its mark: its bytes would make every key as long as itself
    return { key: box ? drawn().replace(/src="data:[^"]*"/g, "") : "", box };
  };
  const around = (list: HTMLElement[]): number[] | null => {
    const o = root.getBoundingClientRect(), s = o.width / 1080 || 1;
    let box: number[] | null = null;
    list.forEach((e) => {
      const r = e.getBoundingClientRect();
      if (!r.width) return;
      const c = [(r.left - o.left) / s, (r.top - o.top) / s, (r.right - o.left) / s, (r.bottom - o.top) / s];
      box = box ? [Math.min(box[0], c[0]), Math.min(box[1], c[1]), Math.max(box[2], c[2]), Math.max(box[3], c[3])] : c;
    });
    return box;
  };
  // Every text of the reel as it stands when all of it is shown: for the checks, which look at faces, zones and time.
  const texts = () => {
    const out = scenes.map(({ s, boxes, color, under, size }) => {
      seek(Math.max(s.from, Math.min(s.to - OUT - 1, s.from + IN + NEXT * boxes.length)), "front");
      const words = boxes.map((h) => h.box).filter((e) => e.textContent);
      return { id: s.id, kind: s.type as string, from: s.from, to: s.to, box: around(words), text: words.map((e) => e.textContent).join(" "), color, under, size };
    });
    blocks.forEach((b) => {
      let from = Math.ceil(b.from! * FPS - 1e-3), to = Math.ceil(b.end * FPS - 1e-3);
      for (const { s } of scenes) if (s.type !== "title" && s.from < to && s.to > from) s.from <= from ? (from = s.to) : (to = s.from); // seen only beside the hook
      if (to <= from) return;
      seek(to - 1, "front");
      const hidden = subs.style.display === "none";
      if (!hidden) out.push({ id: "captions", kind: "captions", from, to, box: around(plates.filter((p) => p.style.display !== "none")), text: text(b.lines.flat()),
        color: brand.textOnAccent, under: brand.accent, size: b.size });
    });
    return out;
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
  const ready = Promise.all(pictures.map((e) => e.decode())).then(() => true);
  return { seek, plan, root, texts, ready, blocks: blocks.map((b) => ({ start: b.start, end: b.end, lines: b.lines.map(text), size: b.size, top: b.top })) };
};

export const bytesOf = (base64: string) => {
  const text = atob(base64), out = new Uint8Array(text.length);
  for (let i = 0; i < text.length; i++) out[i] = text.charCodeAt(i);
  return out;
};
// Fonts travel as bytes: the same call works in Hermes Desktop, in a browser and in the renderer, with no file access.
// In pieces: a Chinese font is 18 MB, and as one text it would cost the browser half a gigabyte for a moment.
export const loadFont = async (family: string, pieces: Uint8Array[]) => {
  const face = new FontFace(family, await new Blob(pieces).arrayBuffer(), { weight: "100 900" });
  document.fonts.add(await face.load());
  if (!document.fonts.check(`700 60px "${family}"`)) throw new Error(`font ${family} did not load`);
  return family;
};
(globalThis as any).ReelStage = { createStage, loadFont, bytesOf };
