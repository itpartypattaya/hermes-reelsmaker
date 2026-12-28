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
  var isNumber = (word) => {
    const t = word.replace(/^[\u00ab"(\u201c\u201e]+/, "");
    const w = t.toLowerCase().replace(/\u0451/g, "е");
    return NUM_RE.test(t) || NUM_WORDS.has(w) || NUM_STEM.test(w);
  };
  var noBreak = (prev, next) => {
    const prevLast = prev.split(NB).pop() ?? prev;
    if (/[,.;:!?\u2026)\u00bb\u201d]$/.test(prevLast.trim()))
      return false;
    const bare = prevLast.toLowerCase().replace(/^[\u00ab"'(\[\u201c\u201e\u2018]+|[\u00bb"')\]\u201d\u2019]+$/g, "").replace(/\u0451/g, "е");
    return SHORT.has(bare) || isNumber(prevLast) || prevLast === "%" || /^[%\u2014\u2013-]/.test(next) || AFTER.has(next.toLowerCase().replace(/[.,!?\u2026]/g, ""));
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

  // stage/captions.ts
  var PAUSE = 0.25;
  var SENTENCE_END = /[.!?\u2026\u3002\uff01\uff1f\uff61]["\u00bb\u201d\u300d\u300f\uff09)]*$/;
  var wordsLen = (wlist) => wlist.reduce((n, w) => n + w.text.length + 1, 0);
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
    const fits = (wlist) => wlist.length <= maxWords && len(wlist) - 1 <= maxChars * 1.1;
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
  var height = (g, size, n) => g === GEO.plate ? n * (size * g.lh + g.padT + g.padB) + (n - 1) * g.gap : n * size * g.lh + g.padT + g.padB;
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
  var createStage = (host, P) => {
    host.textContent = "";
    const root = el(host, { position: "absolute", left: "0", top: "0", width: "1080px", height: "1920px", overflow: "hidden" });
    root.style.clipPath = "polygon(1px 0, 100% 0, 100% 100%, 0 100%, 0 1px, 1px 1px)";
    setMeasureHost(host, root);
    const { brand, font } = P;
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
      if (P.frame.label)
        el(field, {
          position: "absolute",
          left: "60px",
          right: "60px",
          top: px(y - 160),
          textAlign: "center",
          color: brand.textOnPrimary,
          fontFamily: font,
          fontWeight: "800",
          fontSize: "76px",
          lineHeight: "1.12"
        }, P.frame.label);
    }
    const hook = layer();
    const hookLines = [];
    if (P.hook) {
      const lines = P.hook.lines.map(glue);
      const size = Math.min(96, ...lines.map((t) => fitSize({ text: t, size: 96, font, weight: 700, maxWidth: 880, padEm: 0.2, tracking: -0.01, ready: true })));
      const col = el(hook, { position: "absolute", left: "60px", top: px(P.hook.y ?? 330), display: "flex", flexDirection: "column", alignItems: "flex-start" });
      lines.forEach((t, k) => hookLines.push({ k, box: el(col, {
        fontFamily: font,
        fontWeight: "700",
        fontSize: px(size),
        lineHeight: "1.08",
        letterSpacing: "-0.01em",
        whiteSpace: "pre",
        padding: "0.05em 0.2em 0.08em",
        backgroundColor: brand.accent,
        color: brand.textOnAccent
      }, t) }));
    }
    const text = (l) => l.map((w, k) => (k && !w.glue ? " " : "") + w.text).join("");
    const blocks = [];
    const subs = layer();
    const g = GEO.plate;
    const top = P.captions?.top ?? 1290;
    if (P.captions) {
      const fit = (wl) => {
        if (wl.length < 2 || toLines(wl, g, font, true).length <= MAX_LINES)
          return [wl];
        const k = bestSplit(wl);
        if (inKeep(wl[k - 1], wl[k]))
          return buildChunks(wl.map(({ keep: _k, ...w }) => w), 4, 26).flatMap((c) => fit(c.words));
        return [...fit(wl.slice(0, k)), ...fit(wl.slice(k))];
      };
      buildChunks(P.captions.words, 4, 26).forEach((c0) => fit(c0.words).forEach((wl, i, all) => {
        const lines = toLines(wl, g, font, true);
        const size = Math.min(g.size, ...lines.map((l) => fitSize({ text: text(l), size: g.size, font, weight: g.weight, maxWidth: MAX_W, padEm: g.padH / g.size, ready: true })));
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
      fontFamily: font,
      fontWeight: String(g.weight),
      lineHeight: String(g.lh),
      letterSpacing: px(TRACK),
      whiteSpace: "pre",
      backgroundColor: brand.accent,
      color: brand.textOnAccent,
      padding: `${g.padT}px ${g.padH}px ${g.padB}px`
    }, ""));
    const end = layer();
    if (P.end) {
      end.style.backgroundColor = brand.primary;
      const c = el(end, { position: "absolute", left: "60px", right: "60px", top: "760px", textAlign: "center", color: brand.textOnPrimary, fontFamily: font, fontWeight: "800", lineHeight: "1.1" });
      P.end.lines.map(glue).forEach((t) => el(c, { fontSize: "104px", whiteSpace: "pre" }, t));
    }
    const code = layer();
    const bits = P.debugCode ? Array.from({ length: 12 }, (_, i) => el(code, { position: "absolute", left: px(180 + i * 60), top: "1640px", width: "60px", height: "60px" })) : [];
    bits.forEach((e) => e.dataset.bit = "1");
    const seek = (f, part = "all") => {
      const t = f / FPS;
      show(field, part !== "front" && !!P.frame);
      if (part === "back") {
        [hook, subs, end, code].forEach((e) => show(e, false));
        return { key: P.frame ? root.innerHTML : "", box: P.frame ? [0, 0, 1080, 1920] : null };
      }
      const H = P.hook;
      const hookOn = !!H && f >= H.from && f < H.to;
      show(hook, hookOn);
      if (H && hookOn)
        hookLines.forEach(({ box, k }) => {
          const p = out3(clamp((f - H.from - k * 4) / 14));
          const q = in3(clamp((f - (H.to - 9)) / 9));
          box.style.opacity = (p * (1 - q)).toFixed(4);
          box.style.transform = `translateY(${((1 - p) * 30 - q * 24).toFixed(3)}px)`;
        });
      const covered = hookOn && (H.y ?? 330) + 400 > top;
      const b = covered || P.end && f >= P.end.from ? undefined : blocks.find((c) => t >= c.from - 0.0001 && t < c.end - 0.0001);
      show(subs, !!b);
      if (b) {
        col.style.top = px(b.top);
        plates.forEach((p, i) => {
          const shown = (b.lines[i] ?? []).filter((w) => w === b.words[0] || t >= w.start - 0.03);
          show(p, shown.length > 0);
          const s = text(shown);
          if (p.textContent !== s)
            p.textContent = s;
          p.style.fontSize = px(b.size);
        });
      }
      const endOn = !!P.end && f >= P.end.from && f < P.end.to;
      show(end, endOn);
      if (P.end && endOn)
        end.style.opacity = out3(clamp((f - P.end.from + 1) / 10)).toFixed(4);
      show(code, !!P.debugCode);
      bits.forEach((e, i) => {
        e.style.backgroundColor = f >> 11 - i & 1 ? "#ffffff" : "#000000";
      });
      const parts = [[hookOn, hookLines.map((h) => h.box)], [!!b, plates], [!!P.debugCode, bits]];
      let box = null;
      if (field.style.display === "block" || endOn)
        box = [0, 0, 1080, 1920];
      else
        parts.forEach(([on, list]) => on && list.forEach((e) => {
          const r = e.getBoundingClientRect(), o = root.getBoundingClientRect(), s = o.width / 1080 || 1;
          if (!r.width)
            return;
          const c = [(r.left - o.left) / s, (r.top - o.top) / s, (r.right - o.left) / s, (r.bottom - o.top) / s];
          box = box ? [Math.min(box[0], c[0]), Math.min(box[1], c[1]), Math.max(box[2], c[2]), Math.max(box[3], c[3])] : c;
        }));
      return { key: box ? root.innerHTML : "", box };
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
    return { seek, plan, root, blocks: blocks.map((b) => ({ start: b.start, end: b.end, lines: b.lines.map(text), size: b.size, top: b.top })) };
  };
  var loadFont = async (family, base64) => {
    const bytes = Uint8Array.from(atob(base64), (c) => c.charCodeAt(0));
    const face = new FontFace(family, bytes, { weight: "100 900" });
    document.fonts.add(await face.load());
    if (!document.fonts.check(`700 60px "${family}"`, "Ая"))
      throw new Error(`font ${family} did not load`);
    return family;
  };
  globalThis.ReelStage = { createStage, loadFont };
})();
