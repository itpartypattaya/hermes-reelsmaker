// Ported from it-reelsmaker (MIT, same author): Subtitles.tsx; writing without spaces (letters.ts) is added here.
import { measureText } from "./measure";
import { noBreak, fitSize } from "./phrase";
import { room } from "./letters";
export type Word = { text: string; start: number; end: number; seg: number; src?: number; glue?: boolean; phrase?: string;
  speaker?: string; keep?: string; mute?: boolean; until?: number }; // mute: marks nobody says; until: see stage.ts
export type Chunk = { words: Word[]; start: number; end: number };

export const PAUSE = 0.25; // s: a pause this long ends a chunk (typography.md: by phrases and pauses)
// the full-width marks of Chinese and Japanese too, here and in bestSplit
const SENTENCE_END = /[.!?\u2026\u3002\uff01\uff1f\uff61]["\u00bb\u201d\u300d\u300f\uff09)]*$/;

// The speech in chunks of up to maxWords words / maxChars characters. First the phrases: a cut between segments, a pause
// of PAUSE or more, a sentence end. A phrase that does not fit is split where it reads as two — never inside what noBreak
// keeps together (a short function word or a number with its word), rather not leaving a one-word chunk, at the longest
// pause or after a comma nearest the middle — and each half again if needed. T3: a greedy 52-character cut gave
// "...vacancies in different | fields:" and tails of one or two words.
const wordsLen = (wlist: Word[]) => wlist.reduce((n, w) => n + room(w.text) + (w.glue ? 0 : 1), 0);
// two neighboring words of one "keep" group: a block never ends between them
export const inKeep = (a?: Word, b?: Word) => !!a?.keep && a.keep === b?.keep;

// Where a run of words reads best as two: never inside a "keep" group, never inside what noBreak keeps together,
// rather not leaving a one-word part, then at the longest pause or after a dash, colon or comma nearest the middle.
// Returns the index of the second part's first word; it falls inside a keep group only when every split does (the run
// is one group).
export const bestSplit = (wlist: Word[]): number => {
  let best = 1;
  let bestScore: number[] | null = null;
  for (let k = 1; k < wlist.length; k++) {
    const a = wlist.slice(0, k);
    const b = wlist.slice(k);
    const gap = Math.min(PAUSE, Math.max(0, wlist[k].start - wlist[k - 1].end));
    const strong = /[;:—–\uff1b\uff1a]$/.test(wlist[k - 1].text) ? 0.6 : /[,\uff0c\u3001]$/.test(wlist[k - 1].text) ? 0.3 : 0;
    const score = [inKeep(wlist[k - 1], wlist[k]) ? 1 : 0, noBreak(wlist[k - 1].text, wlist[k].text) ? 1 : 0,
      a.length === 1 || b.length === 1 ? 1 : 0, Math.abs(wordsLen(a) - wordsLen(b)) / wordsLen(wlist) - 2 * gap - strong];
    const j = bestScore ? score.findIndex((v, i) => v !== (bestScore as number[])[i]) : -1;
    if (!bestScore || (j >= 0 && score[j] < bestScore[j])) {
      bestScore = score;
      best = k;
    }
  }
  return best;
};

export const buildChunks = (words: Word[], maxWords = 3, maxChars = 20): Chunk[] => {
  const len = wordsLen;
  // maxChars is a guide ("up to ~52 characters"): a whole phrase up to 10 % longer stays one chunk, the lines are measured anyway
  // words without spaces between them are counted by their room alone
  const fits = (wlist: Word[]) => wlist.filter((w, k) => !k || !w.glue).length <= maxWords && len(wlist) - 1 <= maxChars * 1.1;
  const phrases: Word[][] = [];
  let cur: Word[] = [];
  words.forEach((w, k) => {
    const prev = words[k - 1];
    // a change of speaker ends a phrase too: one block, one speaker's color; nothing ends one inside a keep group
    if (cur.length && prev && !inKeep(prev, w) &&
      (w.seg !== prev.seg || w.start - prev.end >= PAUSE || (w.speaker ?? "") !== (prev.speaker ?? ""))) {
      phrases.push(cur);
      cur = [];
    }
    cur.push(w);
    if (SENTENCE_END.test(w.text) && !inKeep(w, words[k + 1])) {
      phrases.push(cur);
      cur = [];
    }
  });
  if (cur.length) phrases.push(cur);
  const split = (wlist: Word[]): Word[][] => {
    if (wlist.length < 2 || fits(wlist)) return [wlist];
    const best = bestSplit(wlist);
    if (inKeep(wlist[best - 1], wlist[best])) return [wlist]; // one keep group: one chunk past the limits (fit() measures it)
    return [...split(wlist.slice(0, best)), ...split(wlist.slice(best))];
  };
  const out: Chunk[] = phrases.flatMap(split).map((wlist) => ({ words: wlist, start: wlist[0].start, end: wlist[wlist.length - 1].end }));
  out.forEach((c, k) => {
    const next = out[k + 1];
    c.end = next ? Math.min(next.start, c.end + 0.4) : c.end + 0.5;
  });
  return out;
};

export const SUB_BOTTOM = 1500; // subtitle bottom: below it are 420 px of UI (faces.py UI_BOTTOM)
export const LEFT = 60;
export const MAX_W = 880; // block width including plate padding
export const TRACK = 0.3; // letterSpacing, px
export const GEO = {
  plate: { size: 60, weight: 700, lh: 1.15, padT: 5, padB: 8, padH: 22, gap: 6 },
  accent: { size: 66, weight: 800, lh: 1.15, padT: 6, padB: 10, padH: 22, gap: 0 },
  typewriter: { size: 56, weight: 500, lh: 1.22, padT: 0, padB: 0, padH: 0, gap: 0 },
};
type Geo = (typeof GEO)["plate"];
type Block = Chunk & { lines: Word[][]; size: number; top: number };

const text = (wlist: Word[]) => wlist.map((w, k) => (k && !w.glue ? " " : "") + w.text).join("");

export const height = (g: Geo, size: number, n: number) =>
  g === GEO.plate ? n *(size * g.lh + g.padT + g.padB) + (n - 1) * g.gap : n * size * g.lh + g.padT + g.padB;

export const toLines = (wlist: Word[], g: Geo, font: string, ready: boolean, maxW: number = MAX_W): Word[][] => {
  if (!ready) return [wlist]; // do not measure before the font loads: measureText would cache the fallback font's width
  const width = (l: Word[]) =>
    measureText({ text: text(l), fontFamily: font, fontSize: g.size, fontWeight: g.weight, letterSpacing: `${TRACK}px` }).width + 2 * g.padH;
  const lines: Word[][] = [];
  let cur: Word[] = [];
  wlist.forEach((w) => {
    if (cur.length && width([...cur, w]) > maxW) {
      // a short function word or a number never ends a line: it moves down with its word
      const keep = cur.length > 1 && noBreak(cur[cur.length - 1].text, w.text) ? [cur.pop() as Word] : [];
      lines.push(cur);
      cur = keep;
    }
    cur.push(w);
  });
  if (cur.length) lines.push(cur);
  if (lines.length !== 2) return lines;
  // two lines: the break that makes them most even (greedy filling left one word on the second line: T4 "I realized
  // that sales | left"), still never after a short function word or a number
  let best = -1;
  let bestW = Infinity;
  for (let k = 1; k < wlist.length; k++) {
    if (noBreak(wlist[k - 1].text, wlist[k].text)) continue;
    const w1 = width(wlist.slice(0, k));
    const w2 = width(wlist.slice(k));
    if (w1 <= maxW && w2 <= maxW && Math.max(w1, w2) < bestW) {
      bestW = Math.max(w1, w2);
      best = k;
    }
  }
  return best > 0 ? [wlist.slice(0, best), wlist.slice(best)] : lines;
};

export const MAX_LINES = 2; // a subtitle block is one or two lines: the band export records (reels_common.SUB_BLOCK_H) holds two

