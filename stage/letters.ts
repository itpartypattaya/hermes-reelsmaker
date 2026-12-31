// Scripts without spaces between words: Chinese, Japanese, Thai, Lao, Khmer, Burmese. Python decides where a space is left
// out ("glue", reelsmaker/letters.py); word ends come from the dictionary built into the browser, in the Studio and in the
// renderer alike. A text without such characters ("signs") passes through untouched.
import type { Word } from "./captions";

const SIGN = /[\p{Script=Han}\p{Script=Hiragana}\p{Script=Katakana}\p{Script=Thai}\p{Script=Lao}\p{Script=Khmer}\p{Script=Myanmar}]/u;
const BROAD = /[\p{scx=Han}\p{scx=Hiragana}\p{scx=Katakana}\uff01-\uff60]/u;
const OPENS = /^[\p{Ps}\p{Pi}#@]/u;
export const hasSigns = (text: string) => SIGN.test(text);

const dictionary = new Intl.Segmenter("zh", { granularity: "word" });
/** A text without spaces in words, each with its punctuation: so no line begins with a comma or ends with an opening bracket. */
export const wordsIn = (text: string): string[] => {
  const out: string[] = [];
  let open = ""; // marks that wait for the word after them
  for (const { segment, isWordLike } of dictionary.segment(text)) {
    if (isWordLike || SIGN.test(segment)) { out.push(open + segment); open = ""; }
    // a currency goes with its number, on whichever side that is
    else if (open || !out.length || OPENS.test(segment) || (/^\p{Sc}/u.test(segment) && !/\d$/.test(out[out.length - 1]))) open += segment;
    else out[out.length - 1] += segment;
  }
  if (open) out.length ? (out[out.length - 1] += open) : out.push(open);
  return out;
};

/** The width of a word in letters: a Chinese sign or a full-width mark is two, a vowel or a tone above a letter is none. */
export const room = (text: string) =>
  hasSigns(text) ? [...text].reduce((n, c) => n + (/\p{M}/u.test(c) ? 0 : BROAD.test(c) ? 2 : 1), 0) : text.length;

/** Joins the pieces that have no space between them and divides them into words; a word is timed by its characters. */
export const inWords = (words: Word[], pause: number): Word[] => {
  if (!words.some((w) => hasSigns(w.text))) return words;
  const out: Word[] = [];
  for (let i = 0; i < words.length; ) {
    const run = [words[i++]];
    for (let last = run[0]; i < words.length; last = words[i++]) {
      const w = words[i];
      if (!w.glue || w.seg !== last.seg || w.speaker !== last.speaker || w.keep !== last.keep || w.start - last.end >= pause) break;
      run.push(w);
    }
    if (!run.some((w) => hasSigns(w.text))) { out.push(...run); continue; }
    // the time of every character of the run; punctuation has none
    const times: ([number, number] | null)[] = [], owner: Word[] = [];
    for (const w of run) {
      const said = [...w.text].map((c) => !w.mute && /[\p{L}\p{N}%]/u.test(c)), n = said.filter(Boolean).length || 1;
      let k = 0;
      [...w.text].forEach((c, i) => {
        const step = (w.end - w.start) / n, time: [number, number] | null = said[i] ? [w.start + k * step, w.start + ++k * step] : null;
        for (let unit = 0; unit < c.length; unit++) { times.push(time); owner.push(w); }
      });
    }
    let at = 0;
    for (const text of wordsIn(run.map((w) => w.text).join(""))) {
      const { mute: _, ...own } = owner[at], heard = times.slice(at, at + text.length).filter((t) => t !== null);
      const before = out[out.length - 1];
      out.push({ ...own, text, ...(at ? { glue: true } : {}),
        ...(heard.length ? { start: heard[0][0], end: heard[heard.length - 1][1] }
          : { start: at ? before.end : own.start, end: at ? before.end : own.end, mute: true }) });
      at += text.length;
    }
  }
  return out;
};

// Signs that stand above and below the letters reach out of a plate made for Latin and Cyrillic, and the plate of the next
// line covers them. How far, in sizes of the letters: Noto Sans and Inter in Chromium, weights 700 and 800.
const REACH: [RegExp, number, number][] = [
  [/[ẤẦẨẪẮẰẲẴẾỀỂỄỐỒỔỖ]/u, 1.11, 0.24],
  [/\p{Script=Thai}/u, 1.06, 0.44],
  [/\p{Script=Lao}/u, 1.18, 0.5],
  [/\p{Script=Khmer}/u, 1.02, 0.55],
  [/\p{Script=Myanmar}/u, 1.02, 0.55],
];
/** What a line needs over the room it has above and below its baseline; nothing for all other writing. */
export const need = (text: string, up: number, down: number): [number, number] => {
  const found = REACH.filter(([signs]) => signs.test(text.normalize("NFC")));
  const over = (at: 1 | 2, room: number) => Math.ceil(Math.max(0, ...found.map((each) => each[at] - room)) * 100) / 100;
  return [over(1, up), over(2, down)];
};
