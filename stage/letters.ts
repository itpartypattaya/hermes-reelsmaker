// Writing without spaces between words: Chinese, Japanese, Thai, Lao, Khmer, Burmese. Python says where no space stands
// ("glue", reelsmaker/letters.py); where a word ends says the dictionary of the browser, the same in the Studio and in
// the renderer. A text without such signs goes through untouched.
import type { Word } from "./captions";

const SIGN = /[\p{Script=Han}\p{Script=Hiragana}\p{Script=Katakana}\p{Script=Thai}\p{Script=Lao}\p{Script=Khmer}\p{Script=Myanmar}]/u;
const BROAD = /[\p{scx=Han}\p{scx=Hiragana}\p{scx=Katakana}\uff01-\uff60]/u;
const OPENS = /^[\p{Ps}\p{Pi}#@]/u;
export const hasSigns = (text: string) => SIGN.test(text);

const dictionary = new Intl.Segmenter("zh", { granularity: "word" });
/** The words of a text without spaces, each with its marks: a line never begins with a comma or ends with a bracket. */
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

/** The room a word takes, in letters of an alphabet: a Chinese sign is as broad as two, a tone of Thai takes none. */
export const room = (text: string) =>
  hasSigns(text) ? [...text].reduce((n, c) => n + (/\p{M}/u.test(c) ? 0 : BROAD.test(c) ? 2 : 1), 0) : text.length;

/** Pieces that stand together without spaces, divided anew into words; the time of a word is that of its signs. */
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
    // every letter of the run with its time; marks have none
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
