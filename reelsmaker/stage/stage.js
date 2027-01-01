(() => {
  // stage/measure.ts
  var probe = null;
  var page;
  var cache = new Map;
  var setMeasureHost = (host, root) => {
    probe = document.createElement("span");
    Object.assign(probe.style, { position: "absolute", left: "-20000px", top: "0", whiteSpace: "pre", display: "inline-block", visibility: "hidden" });
    host.appendChild(probe);
    page = root;
    cache.clear();
  };
  var measureText = (o) => {
    const key = JSON.stringify(o);
    let width = cache.get(key);
    if (width === undefined) {
      const p = probe;
      p.textContent = o.text;
      Object.assign(p.style, {
        fontFamily: o.fontFamily,
        fontSize: `${o.fontSize}px`,
        fontWeight: String(o.fontWeight),
        letterSpacing: o.letterSpacing ?? "normal",
        textTransform: o.textTransform ?? "none"
      });
      width = p.getBoundingClientRect().width / (page.getBoundingClientRect().width / 1080 || 1);
      cache.set(key, width);
    }
    return { width };
  };

  // stage/phrase.ts
  var NB = " ";
  var SHORT = new Set([
    "в",
    "во",
    "к",
    "ко",
    "с",
    "со",
    "у",
    "о",
    "об",
    "и",
    "а",
    "но",
    "не",
    "ни",
    "на",
    "по",
    "за",
    "от",
    "до",
    "из",
    "без",
    "для",
    "при",
    "про",
    "что",
    "как",
    "это",
    "то",
    "вы",
    "мы",
    "я",
    "он",
    "она",
    "их",
    "обо",
    "ее",
    "его",
    "над",
    "под",
    "через",
    "или",
    "да",
    "a",
    "an",
    "the",
    "to",
    "of",
    "in",
    "on",
    "at",
    "by",
    "for",
    "with",
    "from",
    "into",
    "and",
    "or",
    "but",
    "nor",
    "as",
    "if",
    "so",
    "not",
    "no",
    "my",
    "our",
    "your",
    "its",
    "his",
    "her",
    "their",
    "this",
    "that",
    "i",
    "we",
    "you",
    "he",
    "she",
    "it"
  ]);
  var AFTER = new Set(["ли", "же", "бы", "ль", "ж", "б"]);
  var NUM_WORDS = new Set([
    "billion",
    "billions",
    "couple",
    "dozen",
    "dozens",
    "eight",
    "eighteen",
    "eighty",
    "eleven",
    "fifteen",
    "fifty",
    "five",
    "forty",
    "four",
    "fourteen",
    "half",
    "hundred",
    "hundreds",
    "million",
    "millions",
    "nine",
    "nineteen",
    "ninety",
    "one",
    "seven",
    "seventeen",
    "seventy",
    "several",
    "six",
    "sixteen",
    "sixty",
    "ten",
    "thirteen",
    "thirty",
    "thousand",
    "thousands",
    "three",
    "twelve",
    "twenty",
    "two",
    "zero",
    "восемь",
    "восемьдесят",
    "восемьсот",
    "восемью",
    "восьми",
    "восьмидесяти",
    "два",
    "двадцати",
    "двадцать",
    "две",
    "двести",
    "двум",
    "двумя",
    "двух",
    "двухсот",
    "девяноста",
    "девяносто",
    "девяти",
    "девять",
    "девятьсот",
    "девятью",
    "десяти",
    "десять",
    "десятью",
    "нескольких",
    "несколько",
    "один",
    "одна",
    "одни",
    "одним",
    "одно",
    "одного",
    "одной",
    "одном",
    "одному",
    "одну",
    "пара",
    "пару",
    "полтора",
    "полторы",
    "полутора",
    "пяти",
    "пятидесяти",
    "пять",
    "пятьдесят",
    "пятьсот",
    "пятью",
    "семи",
    "семидесяти",
    "семь",
    "семьдесят",
    "семьсот",
    "сорок",
    "сорока",
    "сотен",
    "сотни",
    "сотня",
    "ста",
    "сто",
    "трем",
    "тремя",
    "трех",
    "трехсот",
    "три",
    "тридцати",
    "тридцать",
    "триста",
    "четыре",
    "четырем",
    "четыреста",
    "четырех",
    "четырехсот",
    "четырьмя",
    "шести",
    "шестидесяти",
    "шесть",
    "шестьдесят",
    "шестьсот",
    "шестью"
  ]);
  var NUM_STEM = /^(?:[\u0430-\u044f]+\u043d\u0430\u0434\u0446\u0430\u0442[\u044c\u0438\u044e]|\u0442\u044b\u0441\u044f\u0447[\u0430-\u044f]*|\u043c\u0438\u043b\u043b\u0438(?:\u043e\u043d|\u0430\u0440\u0434)[\u0430-\u044f]*)$/;
  var NUM_RE = /^[+\-\u2212~\u2248]?[$\u20ac\u00a3\u20bd\u00a5\u20b8]?\d+(?:[.,:/'\u2009]\d+)*(?:%|\u2030|[$\u20ac\u00a3\u20bd\u00a5\u20b8]|\+|[x\u00d7]|[kmb]|st|nd|rd|th|-?[\u0430-\u044f\u0451]{1,3})?$/i;
  var HAN_FIRST = /^[\u7b2c\u4e00\u4e24\u4e8c\u4e09\u56db\u4e94\u516d\u4e03\u516b\u4e5d\u5341\u767e\u5343\u4e07\u51e0]+$/;
  var HAN_AFTER = /^(?:[\u7684\u5730\u5f97\u4e86\u7740\u8fc7\u5417\u5462\u5427\u554a\u561b\u4eec]|[\u3041-\u3096\u30fc]+)(?![\p{L}\p{N}])/u;
  var isNumber = (word) => {
    const t = word.replace(/^[\u00ab"(\u201c\u201e]+/, "");
    const w = t.toLowerCase().replace(/\u0451/g, "е");
    return NUM_RE.test(t) || NUM_WORDS.has(w) || NUM_STEM.test(w);
  };
  var noBreak = (prev, next) => {
    const prevLast = prev.split(NB).pop() ?? prev;
    if (/[,.;:!?\u2026)\u00bb\u201d\u3001\u3002\uff0c\uff01\uff1f\uff1a\uff1b\uff09\u300d\u300f\u300b]$/.test(prevLast.trim()))
      return false;
    const bare = prevLast.toLowerCase().replace(/^[\u00ab"'(\[\u201c\u201e\u2018]+|[\u00bb"')\]\u201d\u2019]+$/g, "").replace(/\u0451/g, "е");
    return SHORT.has(bare) || isNumber(prevLast) || prevLast === "%" || /^[%\u2014\u2013-]/.test(next) || AFTER.has(next.toLowerCase().replace(/[.,!?\u2026]/g, "")) || HAN_FIRST.test(prevLast) || HAN_AFTER.test(next);
  };
  var glueLine = (line) => {
    const t = line.replace(/[ \t]+/g, " ").trim().replace(/ [-\u2013\u2014] /g, " — ").replace(/\.\.\./g, "…");
    if (!t)
      return t;
    const w = t.split(" ");
    let out = w[0];
    for (let k = 1;k < w.length; k++)
      out += (noBreak(w[k - 1], w[k]) ? NB : " ") + w[k];
    return out;
  };
  var glue = (text) => text.split(`
`).map(glueLine).join(`
`);
  var fitSize = (o) => {
    if (!o.ready || !o.text)
      return o.size;
    const { width } = measureText({
      text: o.text,
      fontFamily: o.font,
      fontSize: o.size,
      fontWeight: o.weight,
      letterSpacing: o.tracking ? `${o.tracking}em` : undefined,
      textTransform: o.upper ? "uppercase" : undefined
    });
    const full = width + 2 * (o.padEm ?? 0) * o.size;
    return full <= o.maxWidth ? o.size : Math.floor(o.size * o.maxWidth / full);
  };

  // stage/letters.ts
  var SIGN = /[\p{Script=Han}\p{Script=Hiragana}\p{Script=Katakana}\p{Script=Thai}\p{Script=Lao}\p{Script=Khmer}\p{Script=Myanmar}]/u;
  var BROAD = /[\p{scx=Han}\p{scx=Hiragana}\p{scx=Katakana}\uff01-\uff60]/u;
  var OPENS = /^[\p{Ps}\p{Pi}#@]/u;
  var hasSigns = (text) => SIGN.test(text);
  var dictionary = new Intl.Segmenter("zh", { granularity: "word" });
  var wordsIn = (text) => {
    const out = [];
    let open = "";
    for (const { segment, isWordLike } of dictionary.segment(text)) {
      if (isWordLike || SIGN.test(segment)) {
        out.push(open + segment);
        open = "";
      } else if (open || !out.length || OPENS.test(segment) || /^\p{Sc}/u.test(segment) && !/\d$/.test(out[out.length - 1]))
        open += segment;
      else
        out[out.length - 1] += segment;
    }
    if (open)
      out.length ? out[out.length - 1] += open : out.push(open);
    return out;
  };
  var room = (text) => hasSigns(text) ? [...text].reduce((n, c) => n + (/\p{M}/u.test(c) ? 0 : BROAD.test(c) ? 2 : 1), 0) : text.length;
  var inWords = (words, pause) => {
    if (!words.some((w) => hasSigns(w.text)))
      return words;
    const out = [];
    for (let i = 0;i < words.length; ) {
      const run = [words[i++]];
      for (let last = run[0];i < words.length; last = words[i++]) {
        const w = words[i];
        if (!w.glue || w.seg !== last.seg || w.speaker !== last.speaker || w.keep !== last.keep || w.start - last.end >= pause)
          break;
        run.push(w);
      }
      if (!run.some((w) => hasSigns(w.text))) {
        out.push(...run);
        continue;
      }
      const times = [], owner = [];
      for (const w of run) {
        const said = [...w.text].map((c) => !w.mute && /[\p{L}\p{N}%]/u.test(c)), n = said.filter(Boolean).length || 1;
        let k = 0;
        [...w.text].forEach((c, i) => {
          const step = (w.end - w.start) / n, time = said[i] ? [w.start + k * step, w.start + ++k * step] : null;
          for (let unit = 0;unit < c.length; unit++) {
            times.push(time);
            owner.push(w);
          }
        });
      }
      let at = 0;
      for (const text of wordsIn(run.map((w) => w.text).join(""))) {
        const { mute: _, ...own } = owner[at], heard = times.slice(at, at + text.length).filter((t) => t !== null);
        const before = out[out.length - 1];
        out.push({
          ...own,
          text,
          ...at ? { glue: true } : {},
          ...heard.length ? { start: heard[0][0], end: heard[heard.length - 1][1] } : { start: at ? before.end : own.start, end: at ? before.end : own.end, mute: true }
        });
        at += text.length;
      }
    }
    return out;
  };
  var REACH = [
    [/[ẤẦẨẪẮẰẲẴẾỀỂỄỐỒỔỖ]/u, 1.11, 0.24],
    [/\p{Script=Thai}/u, 1.06, 0.44],
    [/\p{Script=Lao}/u, 1.18, 0.5],
    [/\p{Script=Khmer}/u, 1.02, 0.55],
    [/\p{Script=Myanmar}/u, 1.02, 0.55]
  ];
  var need = (text, up, down) => {
    const found = REACH.filter(([signs]) => signs.test(text.normalize("NFC")));
    const over = (at, room) => Math.ceil(Math.max(0, ...found.map((each) => each[at] - room)) * 100) / 100;
    return [over(1, up), over(2, down)];
  };

  // stage/captions.ts
  var PAUSE = 0.25;
  var SENTENCE_END = /[.!?\u2026\u3002\uff01\uff1f\uff61]["\u00bb\u201d\u300d\u300f\uff09)]*$/;
  var wordsLen = (wlist) => wlist.reduce((n, w) => n + room(w.text) + (w.glue ? 0 : 1), 0);
  var inKeep = (a, b) => !!a?.keep && a.keep === b?.keep;
  var bestSplit = (wlist) => {
    let best = 1;
    let bestScore = null;
    for (let k = 1;k < wlist.length; k++) {
      const a = wlist.slice(0, k);
      const b = wlist.slice(k);
      const gap = Math.min(PAUSE, Math.max(0, wlist[k].start - wlist[k - 1].end));
      const strong = /[;:—–\uff1b\uff1a]$/.test(wlist[k - 1].text) ? 0.6 : /[,\uff0c\u3001]$/.test(wlist[k - 1].text) ? 0.3 : 0;
      const score = [
        inKeep(wlist[k - 1], wlist[k]) ? 1 : 0,
        noBreak(wlist[k - 1].text, wlist[k].text) ? 1 : 0,
        a.length === 1 || b.length === 1 ? 1 : 0,
        Math.abs(wordsLen(a) - wordsLen(b)) / wordsLen(wlist) - 2 * gap - strong
      ];
      const j = bestScore ? score.findIndex((v, i) => v !== bestScore[i]) : -1;
      if (!bestScore || j >= 0 && score[j] < bestScore[j]) {
        bestScore = score;
        best = k;
      }
    }
    return best;
  };
  var buildChunks = (words, maxWords = 3, maxChars = 20) => {
    const len = wordsLen;
    const fits = (wlist) => wlist.filter((w, k) => !k || !w.glue).length <= maxWords && len(wlist) - 1 <= maxChars * 1.1;
    const phrases = [];
    let cur = [];
    words.forEach((w, k) => {
      const prev = words[k - 1];
      if (cur.length && prev && !inKeep(prev, w) && (w.seg !== prev.seg || w.start - prev.end >= PAUSE || (w.speaker ?? "") !== (prev.speaker ?? ""))) {
        phrases.push(cur);
        cur = [];
      }
      cur.push(w);
      if (SENTENCE_END.test(w.text) && !inKeep(w, words[k + 1])) {
        phrases.push(cur);
        cur = [];
      }
    });
    if (cur.length)
      phrases.push(cur);
    const split = (wlist) => {
      if (wlist.length < 2 || fits(wlist))
        return [wlist];
      const best = bestSplit(wlist);
      if (inKeep(wlist[best - 1], wlist[best]))
        return [wlist];
      return [...split(wlist.slice(0, best)), ...split(wlist.slice(best))];
    };
    const out = phrases.flatMap(split).map((wlist) => ({ words: wlist, start: wlist[0].start, end: wlist[wlist.length - 1].end }));
    out.forEach((c, k) => {
      const next = out[k + 1];
      c.end = next ? Math.min(next.start, c.end + 0.4) : c.end + 0.5;
    });
    return out;
  };
  var SUB_BOTTOM = 1500;
  var LEFT = 60;
  var MAX_W = 880;
  var TRACK = 0.3;
  var GEO = {
    plate: { size: 60, weight: 700, lh: 1.15, padT: 5, padB: 8, padH: 22, gap: 6 },
    accent: { size: 66, weight: 800, lh: 1.15, padT: 6, padB: 10, padH: 22, gap: 0 },
    typewriter: { size: 56, weight: 500, lh: 1.22, padT: 0, padB: 0, padH: 0, gap: 0 }
  };
  var text = (wlist) => wlist.map((w, k) => (k && !w.glue ? " " : "") + w.text).join("");
  var height = (g, size, n) => g.gap ? n * (size * g.lh + g.padT + g.padB) + (n - 1) * g.gap : n * size * g.lh + g.padT + g.padB;
  var toLines = (wlist, g, font, ready, maxW = MAX_W) => {
    if (!ready)
      return [wlist];
    const width = (l) => measureText({ text: text(l), fontFamily: font, fontSize: g.size, fontWeight: g.weight, letterSpacing: `${TRACK}px` }).width + 2 * g.padH;
    const lines = [];
    let cur = [];
    wlist.forEach((w) => {
      if (cur.length && width([...cur, w]) > maxW) {
        const keep = cur.length > 1 && noBreak(cur[cur.length - 1].text, w.text) ? [cur.pop()] : [];
        lines.push(cur);
        cur = keep;
      }
      cur.push(w);
    });
    if (cur.length)
      lines.push(cur);
    if (lines.length !== 2)
      return lines;
    let best = -1;
    let bestW = Infinity;
    for (let k = 1;k < wlist.length; k++) {
      if (noBreak(wlist[k - 1].text, wlist[k].text))
        continue;
      const w1 = width(wlist.slice(0, k));
      const w2 = width(wlist.slice(k));
      if (w1 <= maxW && w2 <= maxW && Math.max(w1, w2) < bestW) {
        bestW = Math.max(w1, w2);
        best = k;
      }
    }
    return best > 0 ? [wlist.slice(0, best), wlist.slice(best)] : lines;
  };
  var MAX_LINES = 2;

  // stage/stage.ts
  var FPS = 30;
  var el = (parent, css, text) => {
    const e = document.createElement("div");
    Object.assign(e.style, css);
    if (text !== undefined)
      e.textContent = text;
    parent.appendChild(e);
    return e;
  };
  var clamp = (v) => Math.min(1, Math.max(0, v));
  var out3 = (p) => 1 - (1 - p) ** 3;
  var in3 = (p) => p ** 3;
  var px = (v) => `${v}px`;
  var own = (side) => ({ display: "inline-block", padding: `0 ${side}`, margin: `0 -${side}` });
  var beside = (left, right) => ({ ...left ? { paddingLeft: "1px", marginLeft: "-1px" } : {}, ...right ? { paddingRight: "1px", marginRight: "-1px" } : {} });
  var SET = {
    hook: { most: 112, least: 60, lines: 3, wide: 880, weight: 700 },
    title: { most: 58, least: 44, lines: 2, wide: 880, weight: 700 },
    cover: { most: 136, least: 72, lines: 4, wide: 940, weight: 800 },
    cta: { most: 104, least: 56, lines: 4, wide: 940, weight: 800 }
  };
  var PITCH = 1.21;
  var IN = 14;
  var OUT = 9;
  var NEXT = 4;
  var divide = (text, count, width) => {
    const words = [];
    for (const word of glue(text.trim()).split(" ")) {
      if (!hasSigns(word)) {
        words.push({ text: word });
        continue;
      }
      wordsIn(word).forEach((part, k, all) => {
        if (k && noBreak(all[k - 1], part))
          words[words.length - 1].text += part;
        else
          words.push({ text: part, glue: k > 0 });
      });
    }
    const joined = (list) => list.map((w, k) => (k && !w.glue ? " " : "") + w.text).join("");
    if (count >= words.length)
      return words.map((w) => w.text);
    let best = [], least = Infinity;
    const go = (from, left, lines, most) => {
      if (most >= least)
        return;
      if (left === 1) {
        const line = joined(words.slice(from)), all = Math.max(most, width(line));
        if (all < least)
          [least, best] = [all, [...lines, line]];
        return;
      }
      for (let to = from + 1;to <= words.length - left + 1; to++) {
        const line = joined(words.slice(from, to));
        go(to, left - 1, [...lines, line], Math.max(most, width(line)));
      }
    };
    go(0, count, [], 0);
    return best;
  };
  var SMALL = 0.62;
  var roomOf = (s) => ({ large: need(s.text, 0.95, 0.25), small: need(s.small ?? "", 1.1, 0.4) });
  var more = ([up, down]) => up + down;
  var pad = (up, side, down, [a, b]) => `${(up + a).toFixed(2)}em ${side} ${(down + b).toFixed(2)}em`;
  var setTitle = (s, font) => {
    const rule = SET[s.type], width = (line) => measureText({ text: line, fontFamily: font, fontSize: 100, fontWeight: rule.weight, letterSpacing: "-1px" }).width / 100 + 0.4;
    const own = s.text.trim().split(`
`).map((line) => line.trim()).filter(Boolean);
    const ways = own.length > 1 ? [own.map(glue)] : Array.from({ length: rule.lines }, (_, i) => divide(own[0], i + 1, width));
    const zones = s.zones?.length ? s.zones : [[330, 1500]];
    const room = roomOf(s), pitch = PITCH + more(room.large);
    let last = null;
    for (const [top, bottom] of zones) {
      let found = null;
      for (const lines of ways) {
        const over = s.small ? SMALL + 0.42 * more(room.small) : 0;
        const size = Math.floor(Math.min(rule.most, ...lines.map((line) => rule.wide / width(line)), (bottom - top) / (lines.length * pitch + over)));
        if (found && size <= found.size)
          continue;
        const high = size * (lines.length * pitch + over), spare = bottom - top - high;
        found = { lines, size, small: 0, top: Math.round(top + Math.max(0, Math.min(80, spare / 2))) };
      }
      if (found && found.size >= rule.least) {
        last = found;
        break;
      }
      if (!last || found && found.size > last.size)
        last = found;
    }
    const out = last;
    if (out.size < rule.least) {
      out.size = Math.floor(Math.min(rule.least, ...out.lines.map((line) => rule.wide / width(line))));
    }
    if (s.small) {
      const line = measureText({ text: s.small, fontFamily: font, fontSize: 100, fontWeight: 600 }).width / 100 + 0.7;
      out.small = Math.floor(Math.min(Math.max(34, out.size * 0.42), rule.wide / line));
    }
    return out;
  };
  var setSmall = (text, font, size, wide) => {
    const width = (part) => measureText({ text: part, fontFamily: font, fontSize: 100, fontWeight: 500 }).width / 100;
    const fits = (parts) => (wide - 8) / Math.max(...parts.map(width));
    return Math.floor(Math.min(Math.max(40, Math.min(size * 0.42, fits(text.split(`
`)))), fits(text.split(/[ \n]/).flatMap((word) => hasSigns(word) ? wordsIn(word) : [word]))));
  };
  var sign = (data) => {
    let h = data.length;
    for (let i = 0;i < data.length; i++)
      h = h * 31 + data.charCodeAt(i) | 0;
    return String(h);
  };
  var createStage = (host, P) => {
    host.textContent = "";
    const root = el(host, { position: "absolute", left: "0", top: "0", width: "1080px", height: "1920px", overflow: "hidden" });
    root.style.clipPath = "polygon(1px 0, 100% 0, 100% 100%, 0 100%, 0 1px, 1px 1px)";
    setMeasureHost(host, root);
    const { brand } = P, [heading, body] = [P.fonts.heading, P.fonts.body].map((name) => [name, ...P.fonts.more ?? []].join(", "));
    const pictures = [];
    const picture = (parent, data, css) => {
      const e = document.createElement("img");
      e.src = data;
      e.dataset.mark = sign(data);
      Object.assign(e.style, { objectFit: "contain", display: "block", ...css });
      pictures.push(e);
      parent.appendChild(e);
    };
    const layer = () => el(root, { position: "absolute", inset: "0", display: "none" });
    const show = (e, on) => {
      const v = on ? "block" : "none";
      if (e.style.display !== v)
        e.style.display = v;
    };
    const field = layer();
    if (P.frame) {
      const [x, y, w, h] = P.frame.window;
      el(field, {
        position: "absolute",
        left: px(x),
        top: px(y),
        width: px(w),
        height: px(h),
        borderRadius: px(P.frame.radius),
        boxShadow: `0 0 0 3000px ${brand.primary}`
      });
      if (P.frame.logo)
        picture(field, P.frame.logo, { position: "absolute", left: "60px", width: "960px", top: px(y - 84), height: "64px" });
    }
    const scenes = (P.scenes ?? []).map((s) => {
      const at = setTitle(s, heading), rule = SET[s.type], on = layer(), card = s.type === "cta", room = roomOf(s);
      const boxes = [];
      const quiet = s.type === "title";
      const [color, under] = card || quiet ? [brand.textOnPrimary, brand.primary] : [brand.textOnAccent, brand.accent];
      const col = el(on, { position: "absolute", left: "60px", display: "flex", flexDirection: "column", alignItems: "flex-start" });
      const line = (text, k, css) => boxes.push({ k, box: el(col, { fontFamily: heading, whiteSpace: "pre", ...css }, text) });
      let [from, to] = [0, 0];
      if (s.accent !== undefined) {
        const words = glue(s.text.trim()).split(/\s+/), [which, part] = Array.isArray(s.accent) ? s.accent : [s.accent, ""];
        const word = words[which] ?? "", at = part ? word.indexOf(part) : -1;
        from = words.slice(0, which).join("").length + Math.max(0, at);
        to = from + (at < 0 ? word : part).length;
      }
      const accent = (box, text) => {
        let a = -1, b = -1, n = 0;
        for (let i = 0;i < text.length; i++)
          if (/\S/.test(text[i])) {
            if (n >= from && n < to) {
              if (a < 0)
                a = i;
              b = i + 1;
            }
            n++;
          }
        [from, to] = [from - n, to - n];
        if (a < 0)
          return;
        box.textContent = text.slice(0, a);
        el(box, {
          ...own("0.1em"),
          ...beside(/\S/.test(text[a - 1] ?? " "), /\S/.test(text[b] ?? " ")),
          backgroundColor: brand.mark,
          color: brand.textOnMark
        }, text.slice(a, b));
        box.append(text.slice(b));
      };
      const large = { fontWeight: String(rule.weight), fontSize: px(at.size), lineHeight: "1.08", letterSpacing: "-0.01em" };
      if (card) {
        on.style.backgroundColor = brand.primary;
        Object.assign(col.style, { left: "0", width: "1080px", top: "250px", height: "1250px", alignItems: "center", justifyContent: "center", textAlign: "center" });
        if (s.logo) {
          const box = el(col, { marginBottom: "72px" });
          picture(box, s.logo, { width: "560px", height: "220px" });
          boxes.push({ box, k: 0 });
        }
        at.lines.forEach((t, k) => line(t, k, { ...large, lineHeight: String(1.08 + more(room.large)), color }));
        if (s.small) {
          const small = s.small.split(`
`).map(glue).join(`
`);
          line(small, at.lines.length, {
            fontFamily: body,
            fontWeight: "500",
            fontSize: px(setSmall(small, body, at.size, rule.wide)),
            lineHeight: String(1.3 + more(room.small)),
            marginTop: "36px",
            maxWidth: px(rule.wide),
            whiteSpace: "pre-wrap",
            textWrap: "balance",
            color
          });
        }
      } else {
        col.style.top = px(at.top);
        if (s.small)
          line(glue(s.small), 0, { fontWeight: "600", fontSize: px(at.small), lineHeight: "1.2", padding: pad(0.14, "0.35em", 0.16, room.small), backgroundColor: brand.primary, color: brand.textOnPrimary });
        at.lines.forEach((t, k) => {
          line(t, k, { ...large, padding: pad(0.05, "0.2em", 0.08, room.large), backgroundColor: under, color });
          accent(boxes[boxes.length - 1].box, t);
        });
        if (s.logo) {
          const box = el(col, { marginTop: "40px" });
          picture(box, s.logo, { width: "360px", height: "120px", objectPosition: "left" });
          boxes.push({ box, k: 0 });
        }
      }
      return { s, layer: on, boxes, color, under, size: at.size };
    });
    const text = (l) => l.map((w, k) => (k && !w.glue ? " " : "") + w.text).join("");
    const blocks = [];
    const subs = layer();
    const [above, below] = need(P.captions?.words.map((w) => w.text).join(" ") ?? "", 1, 0.34);
    const g = { ...GEO.plate, padT: GEO.plate.padT + Math.ceil(above * GEO.plate.size), padB: GEO.plate.padB + Math.ceil(below * GEO.plate.size) };
    const top = P.captions?.top ?? 1290;
    if (P.captions) {
      const fit = (wl) => {
        if (wl.length < 2 || toLines(wl, g, body, true).length <= MAX_LINES)
          return [wl];
        const k = bestSplit(wl);
        if (inKeep(wl[k - 1], wl[k]))
          return buildChunks(wl.map(({ keep: _k, ...w }) => w), 4, 26).flatMap((c) => fit(c.words));
        return [...fit(wl.slice(0, k)), ...fit(wl.slice(k))];
      };
      const words = inWords(P.captions.words, PAUSE), said = words.filter((w) => !w.mute);
      said.forEach((w, k) => {
        const next = said[k + 1];
        w.until = next && next.start - w.end < PAUSE ? next.start : w.end;
      });
      buildChunks(words, 4, 26).forEach((c0) => fit(c0.words).forEach((wl, i, all) => {
        const lines = toLines(wl, g, body, true);
        const size = Math.min(g.size, ...lines.map((l) => fitSize({ text: text(l), size: g.size, font: body, weight: g.weight, maxWidth: MAX_W, padEm: g.padH / g.size, ready: true })));
        blocks.push({
          words: wl,
          lines,
          size,
          start: i ? wl[0].start : c0.start,
          end: i + 1 < all.length ? all[i + 1][0].start : c0.end,
          top: Math.min(top, Math.floor(SUB_BOTTOM - height(g, size, lines.length)))
        });
      }));
      blocks.forEach((b) => {
        const span = P.captions.spans?.[b.words[0].seg];
        b.from = Math.max(b.start - 0.05, span ? span[0] : -Infinity);
        if (span)
          b.end = Math.min(b.end, span[1]);
      });
    }
    const col = el(subs, { position: "absolute", left: px(LEFT), display: "flex", flexDirection: "column", alignItems: "flex-start", gap: px(g.gap) });
    const plates = [0, 1].map(() => el(col, {
      fontFamily: body,
      fontWeight: String(g.weight),
      lineHeight: String(g.lh),
      letterSpacing: px(TRACK),
      whiteSpace: "pre",
      backgroundColor: brand.accent,
      color: brand.textOnAccent,
      padding: `${g.padT}px ${g.padH}px ${g.padB}px`
    }, ""));
    const NONE = [], filled = [], spoken = new Map;
    const fill = (plate, i, words) => {
      if (filled[i] === words)
        return;
      filled[i]?.forEach((w) => spoken.delete(w));
      filled[i] = words;
      plate.textContent = "";
      words.forEach((w, k) => {
        if (k && !w.glue)
          plate.append(" ");
        spoken.set(w, el(plate, { ...own("8px"), ...beside(!!k && !!w.glue, !!words[k + 1]?.glue) }, w.text));
      });
    };
    const paint = (b, t) => {
      const last = b.words.filter((w) => !w.mute && (w === b.words[0] || t >= w.start - 0.03)).pop();
      const now = last && t < last.until - 0.0001 ? last : undefined;
      spoken.forEach((e, w) => {
        e.style.backgroundColor = w === now ? brand.mark : "";
        e.style.color = w === now ? brand.textOnMark : "";
      });
    };
    const code = layer();
    const bits = P.debugCode ? Array.from({ length: 12 }, (_, i) => el(code, { position: "absolute", left: px(180 + i * 60), top: "1640px", width: "60px", height: "60px" })) : [];
    bits.forEach((e) => e.dataset.bit = "1");
    const seek = (f, part = "all") => {
      const t = f / FPS;
      show(field, part !== "front" && !!P.frame);
      if (part === "back") {
        [...scenes.map((c) => c.layer), subs, code].forEach((e) => show(e, false));
        return { key: P.frame ? root.innerHTML : "", box: P.frame ? [0, 0, 1080, 1920] : null };
      }
      const on = scenes.filter(({ s, layer }) => {
        const now = f >= s.from && f < s.to;
        show(layer, now);
        return now;
      });
      on.forEach(({ s, boxes }) => boxes.forEach(({ box, k }) => {
        const still = s.type === "cover";
        const p = still ? 1 : out3(clamp((f - s.from - k * NEXT + (s.type === "cta" ? 1 : 0)) / IN));
        const q = still || s.type === "cta" ? 0 : in3(clamp((f - (s.to - OUT)) / OUT));
        box.style.opacity = (p * (1 - q)).toFixed(4);
        box.style.transform = `translateY(${((1 - p) * 30 - q * 24).toFixed(3)}px)`;
      }));
      const b = on.some(({ s }) => s.type !== "title") ? undefined : blocks.find((c) => t >= c.from - 0.0001 && t < c.end - 0.0001);
      show(subs, !!b);
      if (b) {
        col.style.top = px(b.top);
        plates.forEach((p, i) => {
          const line = b.lines[i] ?? NONE;
          const shown = P.captions.highlight ? line : line.filter((w) => w === b.words[0] || t >= w.start - 0.03);
          show(p, shown.length > 0);
          const s = text(shown);
          if (P.captions.highlight)
            fill(p, i, line);
          else if (p.textContent !== s)
            p.textContent = s;
          p.style.fontSize = px(b.size);
        });
        if (P.captions.highlight)
          paint(b, t);
      }
      show(code, !!P.debugCode);
      bits.forEach((e, i) => {
        e.style.backgroundColor = f >> 11 - i & 1 ? "#ffffff" : "#000000";
      });
      const seen = [...on.flatMap((c) => c.boxes.map((h) => h.box)), ...b ? plates : [], ...P.debugCode ? bits : []];
      const whole = field.style.display === "block" || on.some(({ s }) => s.type === "cta");
      const box = whole ? [0, 0, 1080, 1920] : around(seen);
      const drawn = () => [...root.children].filter((e) => e.style.display !== "none").map((e) => e.outerHTML).join("");
      return { key: box ? drawn().replace(/src="data:[^"]*"/g, "") : "", box };
    };
    const around = (list) => {
      const o = root.getBoundingClientRect(), s = o.width / 1080 || 1;
      let box = null;
      list.forEach((e) => {
        const r = e.getBoundingClientRect();
        if (!r.width)
          return;
        const c = [(r.left - o.left) / s, (r.top - o.top) / s, (r.right - o.left) / s, (r.bottom - o.top) / s];
        box = box ? [Math.min(box[0], c[0]), Math.min(box[1], c[1]), Math.max(box[2], c[2]), Math.max(box[3], c[3])] : c;
      });
      return box;
    };
    const texts = () => {
      const out = scenes.map(({ s, boxes, color, under, size }) => {
        seek(Math.max(s.from, Math.min(s.to - OUT - 1, s.from + IN + NEXT * boxes.length)), "front");
        const words = boxes.map((h) => h.box).filter((e) => e.textContent);
        return { id: s.id, kind: s.type, from: s.from, to: s.to, box: around(words), text: words.map((e) => e.textContent).join(" "), color, under, size };
      });
      blocks.forEach((b) => {
        let from = Math.ceil(b.from * FPS - 0.001), to = Math.ceil(b.end * FPS - 0.001);
        for (const { s } of scenes)
          if (s.type !== "title" && s.from < to && s.to > from)
            s.from <= from ? from = s.to : to = s.from;
        if (to <= from)
          return;
        seek(to - 1, "front");
        const hidden = subs.style.display === "none";
        if (!hidden)
          out.push({
            id: "captions",
            kind: "captions",
            from,
            to,
            box: around(plates.filter((p) => p.style.display !== "none")),
            text: text(b.lines.flat()),
            color: brand.textOnAccent,
            under: brand.accent,
            size: b.size
          });
      });
      return out;
    };
    const plan = (from, to) => {
      const runs = [];
      let box = null;
      for (let f = from;f < to; f++) {
        const s = seek(f, "front");
        const last = runs[runs.length - 1];
        if (last && last.key === s.key)
          last.n++;
        else
          runs.push({ at: f, n: 1, key: s.key });
        if (s.box)
          box = box ? [Math.min(box[0], s.box[0]), Math.min(box[1], s.box[1]), Math.max(box[2], s.box[2]), Math.max(box[3], s.box[3])] : [...s.box];
      }
      return { runs, box };
    };
    const ready = Promise.all(pictures.map((e) => e.decode())).then(() => true);
    return { seek, plan, root, texts, ready, blocks: blocks.map((b) => ({ start: b.start, end: b.end, lines: b.lines.map(text), size: b.size, top: b.top })) };
  };
  var bytesOf = (base64) => {
    const text = atob(base64), out = new Uint8Array(text.length);
    for (let i = 0;i < text.length; i++)
      out[i] = text.charCodeAt(i);
    return out;
  };
  var loadFont = async (family, pieces) => {
    const face = new FontFace(family, await new Blob(pieces).arrayBuffer(), { weight: "100 900" });
    document.fonts.add(await face.load());
    if (!document.fonts.check(`700 60px "${family}"`))
      throw new Error(`font ${family} did not load`);
    return family;
  };
  globalThis.ReelStage = { createStage, loadFont, bytesOf };
})();
