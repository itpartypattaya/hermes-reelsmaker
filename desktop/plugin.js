// studio/plugin.jsx
import { host as host2, PALETTE_AREA, ROUTES_AREA, SIDEBAR_NAV_AREA, TOOL_MEDIA_RENDERER_AREA } from "@hermes/plugin-sdk";

// studio/card.jsx
import { usePluginI18n as usePluginI18n2 } from "@hermes/plugin-sdk";
import { useEffect as useEffect6, useState as useState6 } from "react";

// studio/studio.jsx
import { host, usePluginI18n, useI18n, useValue } from "@hermes/plugin-sdk";
import { useCallback as useCallback2, useEffect as useEffect5, useMemo as useMemo5, useRef as useRef5, useState as useState5 } from "react";

// studio/auto.jsx
import { useEffect as useEffect2, useMemo as useMemo2, useState as useState2 } from "react";

// studio/model.js
var FPS = 30;
var LOUD = [-60, 0];
var KEEP = 15;
var clock = (frames) => {
  const seconds = Math.max(0, Math.floor(frames / FPS + 0.000001));
  return `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, "0")}`;
};
var tenths = (frames, lang) => (Math.round(frames / 3) / 10).toLocaleString(lang);
var clamp = (value, low, high) => Math.min(high, Math.max(low, value));
var contentOf = (reel) => `${reel.id}/${reel.rev}/${reel.written}`;
var hasCard = (reel) => reel.length > reel.footage;
var textOf = (words) => words.filter((word) => word.text.trim()).map((word, i) => (i && !word.glue ? " " : "") + word.text).join("");
function written(words) {
  const out = [];
  for (const word of words) {
    const last = out[out.length - 1];
    if (word.end <= word.start)
      continue;
    if (word.text.trim())
      out.push(word);
    else if (last?.hidden)
      last.hidden.push(...word.words ?? [word.id]);
    else
      out.push({ hidden: [...word.words ?? [word.id]] });
  }
  return out;
}
var short = (name) => {
  const letters = [...name];
  return letters.length > 60 ? `${letters.slice(0, 36).join("")}…${letters.slice(-20).join("")}` : name;
};
var allWords = (reel) => reel.clips.flatMap((clip) => clip.words.filter((word) => word.end > word.start).map((word) => ({ ...word, clip: clip.clip })));
var placesOf = (reel, name) => reel.clips.reduce((sum, { words }) => sum + words.filter((word, i) => word.maybe === name && words[i - 1]?.maybe !== name).length, 0);
var find = (reel, id) => {
  if (!id)
    return null;
  if (id === "music")
    return reel.music && { type: "music", id, start: reel.music.at ?? 0, end: reel.length, ...reel.music };
  const clip = reel.clips.findIndex((each) => each.clip === id);
  if (clip >= 0)
    return { type: "clip", number: clip + 1, start: reel.clips[clip].at, end: reel.clips[clip].at + reel.clips[clip].n, ...reel.clips[clip], id };
  const scene = reel.scenes.find((each) => each.id === id);
  if (scene)
    return { ...scene, type: "scene", scene: scene.type };
  const insert = reel.inserts.find((each) => each.id === id);
  if (insert)
    return { ...insert, type: "insert", number: reel.inserts.indexOf(insert) + 1 };
  const cut = reel.cuts.find((each) => each.id === id);
  return cut ? { ...cut, type: "cut", start: cut.at, end: cut.at } : null;
};
function shots(reel) {
  const out = [];
  const inserts = [...reel.inserts].sort((a, b) => a.start - b.start);
  for (const clip of reel.clips) {
    const end = clip.at + clip.n;
    let at = clip.at;
    const own = (to) => {
      if (to - at >= 6)
        out.push({ id: clip.clip, clip: clip.clip, start: at, end: to, src: clip.src, frame: clip.first + at - clip.at, fit: clip.fit, aim: clip.aim });
    };
    for (const insert of inserts) {
      const from = Math.max(insert.start, at), to = Math.min(insert.end, end);
      if (from >= to)
        continue;
      own(from);
      out.push({ id: insert.id, clip: clip.clip, start: from, end: to, src: insert.src, frame: insert.in + from - insert.start, fit: insert.fit, aim: insert.aim });
      at = to;
    }
    own(end);
    const last = out[out.length - 1];
    if (last && reel.cuts.some((cut) => cut.at === end))
      last.cut = true;
  }
  const words = allWords(reel);
  for (const shot of out)
    shot.said = textOf(words.filter((word) => word.start >= shot.start - 2 && word.start < shot.end - 2));
  const card = reel.scenes.find((scene) => scene.fixed === "end");
  if (card)
    out.push({ id: card.id, start: card.start, end: card.end, card: true, said: card.text.replace(/\n/g, " ") });
  return out;
}
function pictureAt(edit, frame) {
  const insert = edit.inserts.findLast((each) => frame >= each.start && frame < each.end);
  const shown = (from, at) => ({ src: from.src, frame: from.kind === "photo" ? 0 : at, fit: from.fit, aim: from.aim, ...from.shade && { shade: from.shade } });
  if (insert)
    return shown(insert, insert.in + frame - insert.start);
  const piece = (edit.pieces ?? edit.clips).find((each) => frame >= each.at && frame < each.at + each.n);
  return piece ? shown(piece, piece.first + frame - piece.at) : null;
}
function plan(clips, pieces) {
  const out = [];
  const add = (at, n, from) => {
    const last = out[out.length - 1];
    if (last && from !== null && last.from !== null && last.from + last.n === from)
      last.n += n;
    else
      out.push({ at, n, from });
  };
  for (const clip of clips) {
    const same = pieces.filter((piece) => piece.src === clip.src).sort((a, b) => (b.clip === clip.clip) - (a.clip === clip.clip));
    let done = 0;
    while (done < clip.n) {
      const frame = clip.first + done;
      const piece = same.find((each) => frame >= each.first && frame < each.first + each.n);
      if (piece) {
        const own = same.filter((each) => each.clip === clip.clip && piece.clip !== clip.clip && each.first > frame).map((each) => each.first - frame);
        const n = Math.min(clip.n - done, piece.first + piece.n - frame, ...own);
        add(clip.at + done, n, piece.at + frame - piece.first);
        done += n;
      } else {
        const next = Math.min(clip.first + clip.n, ...same.map((each) => each.first).filter((first) => first > frame));
        add(clip.at + done, next - frame, null);
        done += next - frame;
      }
    }
  }
  return out;
}
function sameColour(reel, video, frame) {
  const insert = reel.inserts.findLast((each) => frame >= each.start && frame < each.end);
  if (insert)
    return !video.shades || (video.shades[insert.id] ?? "") === (insert.shade ?? "");
  const clip = reel.clips.find((each) => frame >= each.at && frame < each.at + each.n);
  const source = clip && clip.first + frame - clip.at;
  const pieces = clip ? video.pieces.filter((each) => each.src === clip.src && source >= each.first && source < each.first + each.n) : [];
  const piece = pieces.find((each) => each.clip === clip.clip) ?? pieces[0];
  return !piece || piece.shade === clip.shade;
}
var toneOf = (value, under) => value || under ? value : null;
var withCard = (spans, reel, video) => {
  const n = reel.length - reel.footage;
  if (!n || !video)
    return spans;
  return [...spans, { at: reel.footage, n, from: video.length - video.footage >= n ? video.footage : null }];
};
var standing = (place, stage) => {
  const [x, y, w, h] = stage?.frame?.window ?? [0, 0, 1080, 1920], part = (value, whole) => `${value / whole * 100}%`;
  const [across, down] = place?.aim ?? [0.5, 0.5];
  return { left: part(x, 1080), top: part(y, 1920), width: part(w, 1080), height: part(h, 1920), objectFit: place?.fit ?? "cover", objectPosition: `${across * 100}% ${down * 100}%` };
};
var spanAt = (spans, frame) => spans.find((span) => frame >= span.at && frame < span.at + span.n) ?? null;
var heard = (spans, word) => spanAt(spans, word.start)?.from != null;
function dropClip(reel, id, middle) {
  const others = reel.clips.filter((clip) => clip.clip !== id);
  let place = others.findIndex((clip) => middle < clip.at + clip.n / 2);
  if (place < 0)
    place = others.length;
  const after = place ? others[place - 1].clip : "start";
  const at = place < others.length ? others[place].at : reel.footage;
  return { at, after, edit: place === reel.clips.findIndex((clip) => clip.clip === id) ? null : { op: "move", clip: id, after } };
}
function shiftClip(reel, id, step) {
  const place = reel.clips.findIndex((clip) => clip.clip === id), to = place + step;
  if (place < 0 || to < 0 || to >= reel.clips.length)
    return null;
  const others = reel.clips.filter((clip) => clip.clip !== id);
  return { op: "move", clip: id, after: to ? others[to - 1].clip : "start" };
}
function trimClip(clip, edge, by) {
  if (edge === 0)
    by = clamp(by, -clip.first, Math.max(0, clip.n - KEEP));
  else
    by = clamp(by, Math.min(0, KEEP - clip.n), clip.limit == null ? Infinity : clip.limit - clip.first - clip.n);
  if (clip.kind === "photo" && edge === 0)
    by = 0;
  const trim = [...clip.trim];
  trim[edge] += by;
  return { by, n: clip.n + (edge ? by : -by), edit: by ? { op: "trim", clip: clip.clip, trim } : null };
}
function shiftMusic(reel, by) {
  const now = reel.music.at ?? 0, at = clamp(Math.round(now + by), 0, Math.max(0, reel.length - FPS));
  return { at, edit: at === now ? null : { op: "set", music: { at } } };
}
function stretches(reel) {
  const out = [];
  for (const clip of reel.clips) {
    const spoken = clip.words.length > 0, words = clip.words.filter((word) => word.end > word.start), last = out[out.length - 1];
    if (last?.spoken === spoken) {
      last.words.push(...words);
      last.end = clip.at + clip.n;
    } else
      out.push({ spoken, words, at: clip.at, end: clip.at + clip.n });
  }
  for (const each of out)
    if (each.words.length)
      each.end = each.words[each.words.length - 1].end;
  return out.filter((each) => !each.spoken || each.words.length);
}
function* reaches(reel, start, until) {
  const parts = [];
  for (const clip of reel.clips) {
    if (clip.at + clip.n <= start)
      continue;
    if (parts.length && clip.at >= until)
      return;
    if (clip.words.length) {
      const own = clip.words.filter((word) => word.end > word.start && word.start >= start), from = (parts.length ? clip.words : own)[0].id;
      for (const word of own)
        yield { end: word.end, at: [...parts, { clip: clip.clip, from, to: word.to }] };
      parts.push({ clip: clip.clip, from, to: clip.words[clip.words.length - 1].to });
    } else {
      const frame = clip.first + Math.max(0, start - clip.at), end = Math.min(until, clip.at + clip.n);
      yield { end, at: [...parts, { clip: clip.clip, frame, to_frame: clip.first + end - clip.at }] };
      parts.push({ clip: clip.clip, frame, to_frame: clip.first + clip.n });
    }
  }
}
function moveOver(reel, item, frame) {
  const field = item.type === "scene" ? "scene" : "insert", all = stretches(reel);
  const till = item.held ?? item.end, long = till - item.start;
  const near = (list, where) => list.reduce((best, each) => where(each) < where(best) ? each : best);
  const nearest = (words) => near(words, (word) => Math.abs(word.start - frame));
  const place = near(all, (each) => Math.max(0, each.at - frame, frame - each.end + 1));
  const held = all.filter((each) => each.at < till && each.end > item.start);
  const count = held.every((each) => each.spoken) && Math.max(1, held.flatMap((each) => each.words).filter((word) => word.start >= item.start && word.start < till).length);
  let start, end;
  if (place.spoken && count && count <= place.words.length) {
    const first = nearest(place.words.slice(0, place.words.length - count + 1));
    start = first.start;
    end = place.words[place.words.indexOf(first) + count - 1].end;
  } else {
    const most = Math.max(0, all[all.length - 1].end - long), fit = (each, limit) => each.spoken ? nearest([each.words[0], ...each.words.filter((word) => word.start <= limit)]).start : clamp(Math.round(frame), each.at, Math.max(each.at, limit));
    start = fit(place, place.end - long);
    if (start > most) {
      const before = all.findLast((each) => each.at <= most) ?? all[0];
      start = fit(before, most < before.end ? most : before.end - long);
    }
    end = start + long;
  }
  const { at, end: reached } = near([...reaches(reel, start, end)], (each) => Math.abs(each.end - end));
  const said = "from" in at[0] ? all.flatMap((each) => each.words).find((word) => word.start === start).text : "";
  const same = start === item.start && reached === till;
  const stays = same || item.at?.length === at.length && at.every((part, i) => Object.keys(part).every((key) => item.at[i][key] === part[key]));
  return { start, said, edit: stays ? null : { op: `change_${field}`, [field]: item.id, at: at.length > 1 ? at : at[0] } };
}
function stepOver(reel, item, step) {
  const words = allWords(reel);
  const stops = reel.clips.flatMap((clip) => {
    const own = words.filter((word) => word.clip === clip.clip);
    return own.length ? own.map((word) => word.start) : Array.from({ length: Math.max(1, Math.ceil((clip.n - KEEP) / 6)) }, (_, i) => clip.at + i * 6);
  });
  let now = 0;
  stops.forEach((at, i) => {
    if (Math.abs(at - item.start) < Math.abs(stops[now] - item.start))
      now = i;
  });
  for (let i = now + step;stops[i] !== undefined; i += step) {
    const { start, edit } = moveOver(reel, item, stops[i]);
    if (edit && (start - item.start) * step > 0)
      return edit;
  }
  return null;
}
var restoring = (cut) => cut.clip ? { op: "join", clip: cut.clip } : { op: "restore", piece: cut.id };
var isClosed = (task) => task.state === "skipped" || task.state === "done" && (task.check === "code" || Boolean(task.agreed));
var isOpen = (task) => ["todo", "failed", "recheck"].includes(task.state);
var scoreOf = (tasks) => [tasks.filter((task) => task.state === "done").length, tasks.filter((task) => task.state !== "skipped").length];
function marks(length, most) {
  const step = [1, 2, 4, 5, 10, 15, 30, 60, 120, 300].find((each) => length / FPS / each <= most) ?? 600;
  const out = [];
  for (let at = 0;at < length - step * FPS * 0.6; at += step * FPS)
    out.push(at);
  return [...out, length];
}
var staleBy = (reel) => reel?.phase !== "stale" ? null : reel.video?.font ? "font" : "edits";
function describe(t, changes) {
  const lines = changes.map((change) => {
    const fields = change.fields ?? {};
    if ("music" in fields) {
      const { src, file, level, at } = fields.music ?? {};
      if (!fields.music || src || file)
        return t(fields.music ? "musicAdded" : "musicGone");
      const parts = [level != null && t("musicLevel", level), at != null && t("musicFrom", clock(at))].filter(Boolean);
      if (parts.length)
        return parts.join(". ");
    }
    if ("cover" in fields)
      return t("coverChanged");
    if ("accent" in fields)
      return t(fields.accent === false ? "accentOff" : "accentOn");
    if ("names" in fields)
      return t(fields.names === "russian" ? "namesRussian" : fields.names === "heard" ? "namesHeard" : "namesOwn");
    if ("meant" in fields) {
      const [name, is] = Object.entries(fields.meant ?? {})[0] ?? [];
      return t(is == null ? "namesAsked" : is ? "nameMeant" : "nameOrdinary", name);
    }
    if ("highlight" in fields)
      return t(fields.highlight === false ? "markOff" : "markOn");
    if ("color" in fields)
      return t(fields.color ? "colourOfReel" : "colourGone");
    if (change.color)
      return t("colourOfOne");
    if ("brand" in fields || "layout" in fields)
      return t("brandChanged");
    if (change.op === "caption" && !change.said?.trim())
      return t(change.said == null ? "captionsHeard" : "captionsHidden");
    const text = t(`did.${change.op}`, change.op === "undo" ? change.to : change.said ?? "");
    return text.startsWith("did.") ? change.op : text;
  });
  const once = [...new Set(lines)];
  return once.length > 3 ? `${once.slice(0, 3).join(". ")}…` : once.join(". ");
}

// studio/bits.jsx
import { jsx, jsxs, Fragment } from "react/jsx-runtime";
var P = {
  play: /* @__PURE__ */ jsx("path", {
    d: "M7 4.8v14.4L19 12z",
    fill: "currentColor",
    stroke: "none"
  }),
  pause: /* @__PURE__ */ jsx("path", {
    d: "M8 5v14M16 5v14",
    strokeWidth: "3"
  }),
  down: /* @__PURE__ */ jsx("path", {
    d: "m6 9 6 6 6-6"
  }),
  right: /* @__PURE__ */ jsx("path", {
    d: "m9 6 6 6-6 6"
  }),
  left: /* @__PURE__ */ jsx("path", {
    d: "m15 6-6 6 6 6"
  }),
  ok: /* @__PURE__ */ jsxs(Fragment, {
    children: [
      /* @__PURE__ */ jsx("circle", {
        cx: "12",
        cy: "12",
        r: "9"
      }),
      /* @__PURE__ */ jsx("path", {
        d: "m8 12.3 2.7 2.7L16 9.5"
      })
    ]
  }),
  warn: /* @__PURE__ */ jsxs(Fragment, {
    children: [
      /* @__PURE__ */ jsx("path", {
        d: "M12 4 2.8 19.5h18.4z"
      }),
      /* @__PURE__ */ jsx("path", {
        d: "M12 10v4.5M12 17v.1"
      })
    ]
  }),
  eye: /* @__PURE__ */ jsxs(Fragment, {
    children: [
      /* @__PURE__ */ jsx("path", {
        d: "M2 12s3.6-6.5 10-6.5S22 12 22 12s-3.6 6.5-10 6.5S2 12 2 12z"
      }),
      /* @__PURE__ */ jsx("circle", {
        cx: "12",
        cy: "12",
        r: "2.8"
      })
    ]
  }),
  wait: /* @__PURE__ */ jsx("circle", {
    cx: "12",
    cy: "12",
    r: "9"
  }),
  spin: /* @__PURE__ */ jsx("path", {
    d: "M12 3a9 9 0 1 0 9 9"
  }),
  film: /* @__PURE__ */ jsxs(Fragment, {
    children: [
      /* @__PURE__ */ jsx("rect", {
        x: "3",
        y: "4.5",
        width: "18",
        height: "15",
        rx: "1.5"
      }),
      /* @__PURE__ */ jsx("path", {
        d: "M7.5 4.5v15M16.5 4.5v15M3 9.5h4.5M3 14.5h4.5M16.5 9.5H21M16.5 14.5H21"
      })
    ]
  }),
  layers: /* @__PURE__ */ jsxs(Fragment, {
    children: [
      /* @__PURE__ */ jsx("path", {
        d: "m12 4 9 4.6-9 4.6-9-4.6z"
      }),
      /* @__PURE__ */ jsx("path", {
        d: "m3 13.4 9 4.6 9-4.6"
      })
    ]
  }),
  image: /* @__PURE__ */ jsxs(Fragment, {
    children: [
      /* @__PURE__ */ jsx("rect", {
        x: "3",
        y: "4.5",
        width: "18",
        height: "15",
        rx: "1.5"
      }),
      /* @__PURE__ */ jsx("circle", {
        cx: "9",
        cy: "10",
        r: "1.7"
      }),
      /* @__PURE__ */ jsx("path", {
        d: "m4 18 5.5-5 3.5 3 3-2.6 4.5 4"
      })
    ]
  }),
  text: /* @__PURE__ */ jsx("path", {
    d: "M5 7V5h14v2M12 5v14M9 19h6"
  }),
  voice: /* @__PURE__ */ jsx("path", {
    d: "M4 10v4M8 7v10M12 4v16M16 8v8M20 10.5v3"
  }),
  music: /* @__PURE__ */ jsxs(Fragment, {
    children: [
      /* @__PURE__ */ jsx("circle", {
        cx: "7",
        cy: "17.5",
        r: "2.7"
      }),
      /* @__PURE__ */ jsx("circle", {
        cx: "17",
        cy: "15.5",
        r: "2.7"
      }),
      /* @__PURE__ */ jsx("path", {
        d: "M9.7 17.5V6l10-2v11.5"
      })
    ]
  }),
  plus: /* @__PURE__ */ jsx("path", {
    d: "M12 5v14M5 12h14"
  }),
  minus: /* @__PURE__ */ jsx("path", {
    d: "M5 12h14"
  }),
  up: /* @__PURE__ */ jsx("path", {
    d: "M12 16V4.5M7.5 9 12 4.5 16.5 9M4 16v3.5h16V16"
  }),
  x: /* @__PURE__ */ jsx("path", {
    d: "m6 6 12 12M18 6 6 18"
  }),
  send: /* @__PURE__ */ jsx("path", {
    d: "M12 20V5M5.5 11.5 12 5l6.5 6.5"
  }),
  chat: /* @__PURE__ */ jsx("path", {
    d: "M4 5h16v11.5H11L6.5 20v-3.5H4z"
  })
};
var Icon = ({ name, className = "" }) => /* @__PURE__ */ jsx("svg", {
  className: `i ${className}`,
  viewBox: "0 0 24 24",
  "aria-hidden": "true",
  children: P[name]
});
var Bar = ({ value }) => /* @__PURE__ */ jsx("div", {
  className: "bar",
  role: "progressbar",
  "aria-valuemin": 0,
  "aria-valuemax": 100,
  "aria-valuenow": Math.round(value),
  children: /* @__PURE__ */ jsx("i", {
    style: { width: `${value}%` }
  })
});
var megabytes = (size, lang) => (size < 1e7 ? Math.max(0.1, Math.round(size / 1e5) / 10) : Math.round(size / 1e6)).toLocaleString(lang);
var said = (t, group, word) => {
  const own = t(`${group}.${word}`);
  return own === `${group}.${word}` ? word : own;
};
var linkSaid = (t, code) => {
  const own = t(`links.${code}`);
  return own.startsWith("links.") ? "" : own;
};
function nameOf(t, item) {
  if (!item)
    return "";
  if (item.type === "clip")
    return t("clip", item.number);
  if (item.type === "insert")
    return t("insert", item.number);
  if (item.type === "music")
    return t("music");
  if (item.type === "scene") {
    const own = t(`scenes.${item.scene}`);
    return own.startsWith("scenes.") ? t("scene") : own;
  }
  return "";
}
var findingOf = (t, found) => {
  const text = t(`found.${found.code}`, found.what);
  return text.startsWith("found.") ? found.text : text;
};
var notesOf = (t, notes) => [...new Set(notes.map((note) => {
  const text = t(`notes.${note.code}`, /“(.*)”/.exec(note.text)?.[1] ?? "");
  return text.startsWith("notes.") ? "" : text;
}).filter(Boolean))].join(" ");
var cardOf = (reel) => hasCard(reel) ? reel.scenes.find((scene) => scene.fixed === "end") : null;

// studio/net.js
class Refused extends Error {
  constructor({ code, text, rev }) {
    super(text);
    this.code = code;
    this.rev = rev;
  }
}
var wait = (ms) => new Promise((done) => setTimeout(done, ms));
var statusOf = (error) => error instanceof Refused ? 0 : Number(/(?:^|: )([45]\d\d): /.exec(String(error?.message))?.[1] ?? 0);
var forGood = (error) => statusOf(error) >= 400 && statusOf(error) < 500 && ![408, 429].includes(statusOf(error));
var notThere = (error) => [404, 409].includes(statusOf(error));
var serverBroke = (error) => statusOf(error) >= 500 && ![502, 503, 504].includes(statusOf(error)) && !(statusOf(error) >= 520 && statusOf(error) < 530);
var STUMBLES = 5;
var bytesOf = (base64) => {
  const text = atob(base64), out = new Uint8Array(text.length);
  for (let i = 0;i < text.length; i++)
    out[i] = text.charCodeAt(i);
  return out;
};
var base64Of = (bytes) => {
  let text = "";
  for (let at = 0;at < bytes.length; at += 32768)
    text += String.fromCharCode(...bytes.subarray(at, at + 32768));
  return btoa(text);
};
var CHUNK = 1 << 20;
function connect(ctx) {
  const ask = async (path, options) => {
    const answer = await ctx.rest(path, options);
    if (answer.refused)
      throw new Refused(answer.refused);
    return answer;
  };
  const post = (path, body, timeoutMs) => ask(path, { method: "POST", body: body ?? {}, ...timeoutMs ? { timeoutMs } : {} });
  const pieces = async (address, from, size, say, signal, parts = []) => {
    let next = from, got = parts.reduce((sum, part) => sum + part.length, 0), over = false;
    if (got)
      say?.(Math.round(100 * got / size));
    await Promise.all([0, 1, 2, 3].map(async () => {
      while (next < size && !over) {
        const at = next;
        next += CHUNK;
        if (parts[(at - from) / CHUNK])
          continue;
        for (let tries = 0;; tries++) {
          if (signal?.aborted)
            throw signal.reason;
          if (over)
            return;
          try {
            const piece = bytesOf((await ask(address + at, { timeoutMs: 120000 })).data);
            parts[(at - from) / CHUNK] = piece;
            got += piece.length;
            break;
          } catch (error) {
            if (error instanceof Refused || tries >= 4) {
              over = true;
              throw error;
            }
            await wait(700 * (tries + 1));
          }
        }
        if (!over && !signal?.aborted)
          say?.(Math.round(100 * got / size));
      }
    }));
    return parts;
  };
  const pictures = new Map, wanted = [];
  const fonts = new Map;
  let half = { name: "", parts: [] };
  let drawing = false;
  const draw = async () => {
    if (drawing || !wanted.length)
      return;
    drawing = true;
    await wait(30);
    const { reel } = wanted[wanted.length - 1], batch = [];
    for (let i = wanted.length - 1;i >= 0 && batch.length < 8; i--)
      if (wanted[i].reel === reel)
        batch.push(...wanted.splice(i, 1));
    try {
      const answer = await ask(`/reel/${reel}/stills?want=${batch.map((each) => each.name).join()}`, { timeoutMs: 150000 });
      for (const each of batch) {
        const data = answer.pictures[each.name];
        if (data)
          each.done(`data:image/jpeg;base64,${data}`);
        else
          each.fail(Object.assign(new Error("no picture"), { later: Boolean(answer.late?.includes(each.name)) }));
      }
    } catch (error) {
      error.later = !(error instanceof Refused) && !forGood(error);
      for (const each of batch)
        each.fail(error);
    }
    drawing = false;
    draw();
  };
  return {
    reels: () => ask("/reels").then((answer) => answer.reels),
    create: () => post("/reels").then((answer) => answer.id),
    look: (reel, have) => ask(`/reel/${reel}${have ? `?have=${have}` : ""}`),
    edit: (reel, rev, edit) => post(`/reel/${reel}/edit`, { base_rev: rev, edits: [edit] }),
    make: (reel, what, rev) => post(`/reel/${reel}/make`, { what, rev }),
    stop: (reel, launch) => post(`/reel/${reel}/stop`, { launch: launch ?? "" }),
    chat: (reel) => ask(`/reel/${reel}/chat`).then((answer) => answer.chat, (error) => {
      if (statusOf(error) === 404)
        return "";
      throw error;
    }),
    forgetLost: (reel, lost) => post(`/reel/${reel}/lost/${lost}/forget`),
    font(reel, name, load) {
      const bring = async () => {
        const address = `/reel/${reel}/font/${name}?at=`, first = await ask(`${address}0`, { timeoutMs: 120000 });
        return load(name, [bytesOf(first.data), ...await pieces(address, CHUNK, first.size)]);
      };
      if (!fonts.has(name))
        fonts.set(name, bring().catch((error) => {
          fonts.delete(name);
          throw error;
        }));
      return fonts.get(name);
    },
    cover: (reel) => ask(`/reel/${reel}/cover`, { timeoutMs: 60000 }).then((answer) => `data:image/jpeg;base64,${answer.data}`),
    still(reel, source, frame, shade = "") {
      const name = `${source}:${Math.max(0, Math.round(frame))}${shade && `:${shade}`}`, key = `${reel}/${name}`;
      if (!pictures.has(key)) {
        const asked = new Promise((done, fail) => wanted.push({ reel, name, done, fail }));
        asked.catch(() => pictures.delete(key));
        draw();
        pictures.set(key, asked);
        if (pictures.size > 400)
          pictures.delete(pictures.keys().next().value);
      }
      return pictures.get(key);
    },
    async video(reel, kind, { file, size }, say, signal) {
      const address = `/reel/${reel}/video/${kind}/${file}?at=`, name = address + size;
      if (half.name !== name)
        half = { name, parts: [] };
      const { parts } = half;
      try {
        await pieces(address, 0, size, say, signal, parts);
      } catch (error) {
        if (half.parts === parts && (error instanceof Refused || signal?.aborted))
          half = { name: "", parts: [] };
        throw error;
      }
      if (half.parts === parts)
        half = { name: "", parts: [] };
      return new Blob(parts, { type: "video/mp4" });
    },
    async upload(reel, file, control, say) {
      const read = (at) => file.slice(at, at + CHUNK).arrayBuffer().catch(() => {
        throw new Refused({ code: "unreadable", text: "" });
      });
      const digest = async (bytes) => new Uint8Array(await crypto.subtle.digest("SHA-256", bytes)), hashes = [];
      for (let at = 0;at < file.size; at += CHUNK) {
        if (control.state === "leave" || control.state === "drop")
          return null;
        hashes.push(await digest(await read(at)));
        if (at % (CHUNK * 32) === 0)
          say({ state: "read", read: at });
      }
      const mark = [...await digest(await new Blob(hashes).arrayBuffer())].map((byte) => byte.toString(16).padStart(2, "0")).join("");
      const choice = crypto.randomUUID();
      let upload = "", have = 0, started = null;
      const begin = async () => {
        ({ upload, have } = await post(`/reel/${reel}/upload`, { name: file.name, size: file.size, mark }));
        started ??= { at: performance.now(), have };
      };
      const speed = () => (have - started.have) / Math.max(1, performance.now() - started.at);
      let fails = 0, stumbles = 0, trouble = "";
      for (;; ) {
        if (control.state === "leave")
          return null;
        if (control.state === "drop") {
          if (upload)
            await post(`/reel/${reel}/upload/${upload}/forget`).catch(() => {});
          return null;
        }
        if (control.state === "pause") {
          say({ state: "paused", have });
          await wait(300);
          continue;
        }
        try {
          if (!upload)
            await begin();
          if (have < file.size) {
            say({ state: trouble || "go", have, left: speed() > 0 ? (file.size - have) / speed() / 60000 : null });
            const piece = new Uint8Array(await read(have));
            have = (await post(`/reel/${reel}/upload/${upload}`, { at: have, data: base64Of(piece) }, 120000)).have;
          } else {
            say({ state: "check", have });
            const answer = await post(`/reel/${reel}/upload/${upload}/end`, { choice }, 1860000);
            if (answer.source)
              return answer;
            have = answer.have;
          }
          fails = stumbles = 0;
          trouble = "";
        } catch (error) {
          const code = error instanceof Refused ? error.code : "";
          if (code === "no_libraries") {
            say({ state: "libraries", have: 0 });
            await wait(3000);
            continue;
          }
          if (code === "taking") {
            say({ state: "check", have: file.size });
            await wait(2000);
            continue;
          }
          if (code === "gone" && upload) {
            upload = "";
            continue;
          }
          if (code || forGood(error))
            throw error;
          if (serverBroke(error) && ++stumbles >= STUMBLES)
            throw Object.assign(error, { code: "server" });
          fails++;
          trouble = serverBroke(error) ? "stumbled" : "broken";
          say({ state: trouble, have });
          for (let i = Math.min(50, 4 * fails);i > 0 && control.state === "go"; i--)
            await wait(300);
          if (control.state === "go")
            upload = "";
        }
      }
    }
  };
}

// studio/player.jsx
import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";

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
var FPS2 = 30;
var el = (parent, css, text) => {
  const e = document.createElement("div");
  Object.assign(e.style, css);
  if (text !== undefined)
    e.textContent = text;
  parent.appendChild(e);
  return e;
};
var clamp2 = (v) => Math.min(1, Math.max(0, v));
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
    const t = f / FPS2;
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
      const p = still ? 1 : out3(clamp2((f - s.from - k * NEXT + (s.type === "cta" ? 1 : 0)) / IN));
      const q = still || s.type === "cta" ? 0 : in3(clamp2((f - (s.to - OUT)) / OUT));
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
      let from = Math.ceil(b.from * FPS2 - 0.001), to = Math.ceil(b.end * FPS2 - 0.001);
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
var bytesOf2 = (base64) => {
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
globalThis.ReelStage = { createStage, loadFont, bytesOf: bytesOf2 };

// studio/player.jsx
import { jsx as jsx2, jsxs as jsxs2 } from "react/jsx-runtime";

class Clock {
  frame = 0;
  playing = false;
  jumps = 0;
  #heard = new Set;
  hear(listener) {
    this.#heard.add(listener);
    return () => this.#heard.delete(listener);
  }
  #tell() {
    for (const listener of [...this.#heard])
      listener();
  }
  move(frame) {
    if (frame !== this.frame) {
      this.frame = frame;
      this.#tell();
    }
  }
  seek(frame) {
    this.frame = Math.max(0, Math.round(frame));
    this.jumps++;
    this.#tell();
  }
  play(on) {
    if (on !== this.playing) {
      this.playing = on;
      this.#tell();
    }
  }
}
function useClock(clock, read) {
  const [value, setValue] = useState(() => read(clock));
  const reader = useRef(read);
  reader.current = read;
  useEffect(() => {
    const look = () => setValue(reader.current(clock));
    look();
    return clock.hear(look);
  }, [clock]);
  return read(clock) === value ? value : read(clock);
}
function useScale(box, layer) {
  useLayoutEffect(() => {
    const fit = () => {
      if (box.current && layer.current)
        layer.current.style.transform = `scale(${box.current.clientWidth / 1080})`;
    };
    fit();
    const watch = new ResizeObserver(fit);
    watch.observe(box.current);
    return () => watch.disconnect();
  }, []);
}
var LATE = 10;
function useStill(net, reel, place, late = 0) {
  const key = place ? `${place.src}/${place.frame}/${place.shade ?? ""}` : "";
  const [found, setFound] = useState({ reel: "", key: "", url: "" });
  useEffect(() => {
    if (!key)
      return setFound((none) => none.url ? { reel: "", key: "", url: "" } : none);
    let live = true, tries = 0, timer = 0;
    const [source, frame, shade] = key.split("/");
    const show = (url) => live && setFound({ reel, key, url });
    const ask = () => net.still(reel, source, +frame, shade).then(show, (error) => {
      if (live && error.later && ++tries < LATE)
        timer = setTimeout(ask, Math.min(60000, 2500 * 2 ** tries));
      else if (live && error.code === "no_libraries")
        timer = setTimeout(ask, 5000);
      else
        show("");
    });
    timer = setTimeout(ask, late);
    return () => {
      live = false;
      clearTimeout(timer);
    };
  }, [net, reel, key]);
  const near = late > 0 && found.key.split("/")[0] === place?.src;
  return key && found.reel === reel && (found.key === key || near) ? found.url : "";
}
function Picture({ net, reel, place, stage, drawing, children, className = "" }) {
  const url = useStill(net, reel, place), box = useRef(null), layer = useRef(null);
  useScale(box, layer);
  useLayoutEffect(() => {
    layer.current.replaceChildren(...drawing ? [drawing] : []);
  }, [drawing]);
  return /* @__PURE__ */ jsxs2("div", {
    className: `pl ${className}`,
    ref: box,
    children: [
      url && /* @__PURE__ */ jsx2("img", {
        alt: "",
        src: url,
        style: standing(place, stage)
      }),
      /* @__PURE__ */ jsx2("div", {
        className: "gr",
        ref: layer,
        "aria-hidden": "true"
      }),
      children
    ]
  });
}
function useDrawings(props, ready, frames) {
  const host = useRef(null);
  const key = frames.join();
  const [made, setMade] = useState({});
  useEffect(() => {
    if (!props || !ready) {
      setMade({});
      return;
    }
    const stage = createStage(host.current, props);
    const out = {};
    for (const frame of frames) {
      stage.seek(frame);
      out[frame] = stage.root.cloneNode(true);
    }
    host.current.textContent = "";
    setMade(out);
  }, [props, ready, key]);
  return [made, /* @__PURE__ */ jsx2("div", {
    className: "offstage",
    ref: host,
    "aria-hidden": "true"
  }, "offstage")];
}
function Player({ net, reel, clock, video, loading, fontReady, t, children, big }) {
  const film = useRef(null), layer = useRef(null), box = useRef(null), stage = useRef(null);
  const content = contentOf(reel);
  const spans = useMemo(() => video ? withCard(plan(reel.clips, video.pieces), reel, video) : [], [content, video]);
  const playing = useClock(clock, (now) => now.playing);
  const covered = useClock(clock, (now) => spanAt(spans, now.frame)?.from != null && (now.playing || sameColour(reel, video, now.frame)));
  const stands = useClock(clock, (now) => spanAt(spans, now.frame)?.from != null);
  const place = useClock(clock, (now) => {
    const seen = covered ? null : pictureAt(reel, now.frame);
    return seen && now.playing ? holdOf(reel, seen, now.frame) : seen && placeKey(seen, seen.frame);
  });
  const [source, frame, fit, aim, shade] = (place ?? "").split("/");
  const still = useStill(net, reel.id, source ? { src: source, frame: +frame, shade } : null, 90);
  useScale(box, layer);
  useEffect(() => {
    if (!fontReady || !reel.stage) {
      stage.current = null;
      layer.current.textContent = "";
      return;
    }
    stage.current = createStage(layer.current, reel.stage);
    stage.current.seek(clock.frame);
  }, [content, fontReady]);
  useEffect(() => clock.hear(() => stage.current?.seek(clock.frame)), [clock]);
  const wind = useCallback(() => {
    const span = spanAt(spans, clock.frame);
    if (film.current && span?.from != null)
      film.current.currentTime = (span.from + clock.frame - span.at + 0.5) / FPS;
  }, [spans, clock]);
  useEffect(() => {
    wind();
    let seen = clock.jumps;
    return clock.hear(() => {
      if (clock.jumps !== seen) {
        seen = clock.jumps;
        wind();
      }
    });
  }, [wind, video?.url]);
  useEffect(() => {
    if (!playing)
      return;
    const element = film.current;
    if (clock.frame >= reel.length - 2)
      clock.seek(0);
    let live = true, timer = 0, now = null, last = performance.now(), { jumps, frame: exact } = clock;
    const enter = (span) => {
      now = span;
      if (!element)
        return;
      if (span?.from != null) {
        element.currentTime = (span.from + clock.frame - span.at + 0.5) / FPS;
        element.play().catch(() => {});
      } else
        element.pause();
    };
    const step = (time) => {
      if (!live)
        return;
      const passed = (time - last) / 1000 * FPS;
      last = time;
      if (clock.jumps !== jumps) {
        jumps = clock.jumps;
        exact = clock.frame;
        enter(spanAt(spans, clock.frame));
      }
      let next = clock.frame;
      if (now?.from != null && element && !element.error) {
        if (!element.seeking)
          next = Math.max(clock.frame, now.at + Math.floor(element.currentTime * FPS + 0.01) - now.from);
        if (element.ended)
          next = now.at + now.n;
        exact = next;
      } else {
        exact += passed;
        next = Math.floor(exact);
      }
      if (next >= reel.length - 1) {
        clock.move(reel.length - 1);
        clock.play(false);
        return;
      }
      if (now && next >= now.at + now.n) {
        clock.move(now.at + now.n);
        exact = clock.frame;
        enter(spanAt(spans, clock.frame));
      } else
        clock.move(next);
      timer = requestAnimationFrame(step);
    };
    enter(spanAt(spans, clock.frame));
    timer = requestAnimationFrame(step);
    return () => {
      live = false;
      cancelAnimationFrame(timer);
      element?.pause();
    };
  }, [playing, spans, reel.length, video?.url]);
  const shown = covered || stands && !still;
  return /* @__PURE__ */ jsxs2("div", {
    className: "pl",
    ref: box,
    "data-live": "",
    "data-playing": playing || undefined,
    children: [
      still && !covered && /* @__PURE__ */ jsx2("img", {
        alt: "",
        src: still,
        style: standing({ fit, aim: aim?.split(",").map(Number) }, reel.stage)
      }),
      video && /* @__PURE__ */ jsx2("video", {
        ref: film,
        src: video.url,
        playsInline: true,
        preload: "auto",
        style: { visibility: shown ? "visible" : "hidden" }
      }),
      /* @__PURE__ */ jsx2("div", {
        className: "gr",
        ref: layer,
        "aria-hidden": "true"
      }),
      loading != null && /* @__PURE__ */ jsx2("span", {
        className: "tag old",
        children: t("videoLoading", loading)
      }),
      children,
      big && /* @__PURE__ */ jsx2("button", {
        className: "big",
        onClick: () => clock.play(!playing),
        "aria-label": t(playing ? "pause" : "play"),
        children: /* @__PURE__ */ jsx2("span", {
          children: /* @__PURE__ */ jsx2(Icon, {
            name: playing ? "pause" : "play"
          })
        })
      })
    ]
  });
}
function holdOf(reel, seen, frame) {
  const clip = reel.clips.find((each) => frame >= each.at && frame < each.at + each.n);
  const insert = reel.inserts.findLast((each) => frame >= each.start && frame < each.end);
  const first = insert ? insert.in : clip ? clip.first : seen.frame;
  return placeKey(seen, first);
}
var placeKey = (seen, frame) => `${seen.src}/${frame}/${seen.fit ?? "cover"}/${(seen.aim ?? [0.5, 0.5]).join()}/${seen.shade ?? ""}`;
function useSeekBar(clock, length) {
  return (event) => {
    if (event.button)
      return;
    const bar = event.currentTarget, box = bar.getBoundingClientRect();
    const go = (x) => clock.seek(clamp((x - box.left) / box.width, 0, 1) * (length - 1));
    go(event.clientX);
    bar.setPointerCapture(event.pointerId);
    const move = (each) => go(each.clientX);
    const up = () => {
      bar.removeEventListener("pointermove", move);
      bar.removeEventListener("pointerup", up);
      bar.removeEventListener("pointercancel", up);
    };
    bar.addEventListener("pointermove", move);
    bar.addEventListener("pointerup", up);
    bar.addEventListener("pointercancel", up);
  };
}
var seekKeys = (clock, length) => (event) => {
  const step = { ArrowLeft: -30, ArrowRight: 30, PageUp: -150, PageDown: 150, Home: -length, End: length }[event.key];
  if (!step)
    return;
  event.preventDefault();
  event.stopPropagation();
  clock.seek(clamp(clock.frame + step, 0, length - 1));
};

// studio/auto.jsx
import { jsx as jsx3, jsxs as jsxs3, Fragment as Fragment2 } from "react/jsx-runtime";
var STEPS = 6;
function stepOf(reel, work, phase) {
  const step = work?.step ?? "";
  if (phase === "fetch")
    return 0;
  if (phase === "transcribe")
    return 1;
  if (!reel.clips.length)
    return reel.sources.some((source) => source.kind === "video" && !source.said && !source.heard) && phase !== "work" ? 1 : 2;
  if (phase !== "work")
    return 2;
  if (step === "sound")
    return 4;
  if (step === "joining")
    return 5;
  return 3;
}
function Steps({ t, now }) {
  return /* @__PURE__ */ jsx3("ol", {
    className: "steps",
    children: Array.from({ length: STEPS }, (_, i) => {
      const state = i < now ? "ok" : i === now ? "on" : "wait";
      return /* @__PURE__ */ jsxs3("li", {
        "data-s": state,
        children: [
          /* @__PURE__ */ jsx3(Icon, {
            name: { ok: "ok", on: "spin", wait: "wait" }[state],
            className: state === "on" ? "spin" : ""
          }),
          /* @__PURE__ */ jsx3("span", {
            children: t(`steps.${i}`)
          })
        ]
      }, i);
    })
  });
}
function readyShots(reel, work, list) {
  const { ready, percent = 0 } = work ?? {};
  return list.filter((shot) => shot.card ? false : ready ? ready.includes(shot.clip) : shot.end <= percent / 90 * reel.footage).length;
}
function Storyboard({ studio, limit, onPick }) {
  const { t, reel, net, clock: clock2, fontReady, lang } = studio;
  const list = useMemo2(() => shots(reel), [contentOf(reel)]);
  const busy = limit != null;
  const shown = busy ? list.slice(0, limit) : list;
  const titles = useMemo2(() => reel.stage && (reel.stage.scenes || reel.stage.frame) ? { ...reel.stage, captions: undefined } : null, [contentOf(reel)]);
  const middles = shown.map((shot) => Math.floor(Math.min(shot.start + 20, (shot.start + shot.end) / 2)));
  const [drawings, offstage] = useDrawings(titles, fontReady, middles);
  const now = useClock(clock2, (at) => list.findIndex((shot) => at.frame >= shot.start && at.frame < shot.end));
  return /* @__PURE__ */ jsxs3(Fragment2, {
    children: [
      offstage,
      /* @__PURE__ */ jsx3("ul", {
        className: "shots",
        children: list.map((shot, i) => {
          if (i >= shown.length)
            return /* @__PURE__ */ jsxs3("li", {
              children: [
                /* @__PURE__ */ jsx3("div", {
                  className: "ghost"
                }),
                /* @__PURE__ */ jsx3("span", {
                  className: "mono",
                  children: " "
                })
              ]
            }, `${shot.id}-${shot.start}`);
          const fresh = busy && i === shown.length - 1;
          const place = shot.card ? null : { ...pictureAt(reel, middles[i]) };
          return /* @__PURE__ */ jsx3("li", {
            "data-cut": shot.cut && !busy ? "" : undefined,
            children: /* @__PURE__ */ jsxs3("button", {
              className: "shot",
              "data-new": fresh ? "" : undefined,
              "aria-pressed": !busy && i === now,
              "aria-label": `${clock(shot.start)}, ${shot.said || nameOf(t, find(reel, shot.id))}`,
              onClick: () => {
                clock2.play(false);
                clock2.seek(middles[i]);
                onPick?.(shot);
              },
              children: [
                /* @__PURE__ */ jsx3(Picture, {
                  net,
                  reel: reel.id,
                  place,
                  stage: reel.stage,
                  drawing: drawings[middles[i]]
                }),
                /* @__PURE__ */ jsx3("span", {
                  className: "mono",
                  children: fresh ? t("fresh") : t("seconds", tenths(shot.end - shot.start, lang))
                }),
                /* @__PURE__ */ jsx3("span", {
                  className: "ph",
                  children: shot.said
                })
              ]
            })
          }, `${shot.id}-${shot.start}`);
        })
      })
    ]
  });
}
function Task({ studio, task, edit }) {
  const { t, reel, clock: clock2, editable, tell, offline, telling } = studio, closed = isClosed(task);
  const kind = task.state === "skipped" ? "off" : task.state === "done" ? closed ? "ok" : "eye" : task.state === "failed" ? "bad" : "wait";
  const waits = task.state === "recheck" ? "recheck" : reel.clips.length ? "unmarked" : "todo";
  const why = task.why || { off: t("notNeeded"), eye: t("checkYourself"), bad: t("failed"), ok: task.agreed ? t("youSaid") : "", wait: t(waits) }[kind];
  const set = (act, facts) => /* @__PURE__ */ jsx3("button", {
    className: "btn sm",
    "data-act": act,
    disabled: !editable,
    onClick: () => edit({ op: "change_task", task: task.id, ...facts }),
    children: t(act)
  });
  return /* @__PURE__ */ jsxs3("li", {
    className: kind,
    "data-task": task.id,
    children: [
      /* @__PURE__ */ jsx3(Icon, {
        name: { ok: "ok", bad: "warn", eye: "eye", wait: "wait", off: "minus" }[kind]
      }),
      /* @__PURE__ */ jsx3("span", {
        className: "t",
        children: task.quote
      }),
      task.at != null && /* @__PURE__ */ jsx3("button", {
        className: "chip",
        onClick: () => clock2.seek(task.at),
        "aria-label": t("goTo", clock(task.at)),
        children: clock(task.at)
      }),
      why && /* @__PURE__ */ jsx3("span", {
        className: "why",
        children: why
      }),
      edit && /* @__PURE__ */ jsx3("div", {
        className: "row acts",
        children: closed ? set("pointBack", { state: "todo" }) : /* @__PURE__ */ jsxs3(Fragment2, {
          children: [
            /* @__PURE__ */ jsx3("button", {
              className: "btn sm",
              "data-act": "finish",
              disabled: offline || telling,
              onClick: () => tell(t("finishPoint", task.quote)),
              children: t("finish")
            }),
            set("pointDone", { state: "done", agreed: true }),
            isOpen(task) && set("pointSkip", { state: "skipped" })
          ]
        })
      })
    ]
  });
}
function FinishAll({ studio: { t, reel, offline, telling, tell } }) {
  const open = reel.brief.tasks.filter(isOpen).map((task) => task.quote);
  return open.length > 0 && /* @__PURE__ */ jsx3("button", {
    className: "btn sm",
    "data-act": "finishAll",
    disabled: offline || telling,
    onClick: () => tell(t("finishPoints", open)),
    children: t("finishAll")
  });
}
function BeforeAfter({ studio }) {
  const { t, reel, net, fontReady } = studio;
  const last = reel.last, moment = last?.frame;
  const frames = useMemo2(() => moment == null ? [] : [moment], [moment]);
  const before = useMemo2(() => last?.before?.stage, [contentOf(reel)]);
  const [old, offstage] = useDrawings(before, fontReady, frames);
  const compare = Boolean(last?.before);
  return /* @__PURE__ */ jsxs3("div", {
    className: `top2 ${compare ? "" : "one"}`,
    children: [
      offstage,
      compare && /* @__PURE__ */ jsx3(Picture, {
        net,
        reel: reel.id,
        place: pictureAt(last.before, moment),
        stage: last.before.stage,
        drawing: old[moment],
        children: /* @__PURE__ */ jsx3("span", {
          className: "tag old",
          children: t("before")
        })
      }),
      /* @__PURE__ */ jsx3(Player, {
        ...studio,
        big: true,
        children: compare && /* @__PURE__ */ jsx3("span", {
          className: "tag",
          children: t("after")
        })
      }),
      /* @__PURE__ */ jsxs3("p", {
        className: "chg",
        children: [
          /* @__PURE__ */ jsx3("span", {
            className: "mono",
            children: t("version", reel.rev)
          }),
          last ? describe(t, last.changes) : t("noChanges")
        ]
      })
    ]
  });
}
function Findings({ studio }) {
  const { t, reel, clock: clock2 } = studio;
  if (!reel.findings?.length)
    return null;
  return /* @__PURE__ */ jsxs3("div", {
    className: "attn",
    "data-findings": "",
    children: [
      /* @__PURE__ */ jsxs3("div", {
        className: "sec",
        children: [
          /* @__PURE__ */ jsx3("h3", {
            children: t("findings")
          }),
          /* @__PURE__ */ jsx3("span", {
            className: "mono",
            children: reel.findings.length
          })
        ]
      }),
      /* @__PURE__ */ jsx3("ul", {
        className: "list",
        children: reel.findings.map((found, i) => /* @__PURE__ */ jsxs3("li", {
          className: "bad",
          children: [
            /* @__PURE__ */ jsx3(Icon, {
              name: "warn"
            }),
            /* @__PURE__ */ jsx3("span", {
              className: "t",
              children: findingOf(t, found)
            }),
            found.at != null && /* @__PURE__ */ jsx3("button", {
              className: "chip",
              onClick: () => {
                clock2.play(false);
                clock2.seek(found.at);
              },
              "aria-label": t("goTo", clock(found.at)),
              children: clock(found.at)
            })
          ]
        }, `${found.code}-${i}`))
      })
    ]
  });
}
function useCover({ reel, net }) {
  const [picture, setPicture] = useState2({ key: "", url: "" });
  const key = reel.cover ? `${reel.id}/${reel.cover.rev}/${reel.cover.size}` : "";
  useEffect2(() => {
    if (!key)
      return;
    let live = true, timer = 0;
    const ask = () => net.cover(reel.id).then((url) => live && setPicture({ key, url }), (error) => {
      if (live && !(error instanceof Refused))
        timer = setTimeout(ask, 1e4);
    });
    ask();
    return () => {
      live = false;
      clearTimeout(timer);
    };
  }, [key, net]);
  return key && picture.key === key ? picture.url : "";
}
function Cover({ studio: { t, reel }, url, aside }) {
  if (!url)
    return null;
  return /* @__PURE__ */ jsxs3("div", {
    className: `cover ${aside ? "aside" : ""}`,
    children: [
      /* @__PURE__ */ jsx3("img", {
        src: url,
        alt: t("cover")
      }),
      /* @__PURE__ */ jsxs3("div", {
        children: [
          /* @__PURE__ */ jsx3("h3", {
            children: t("cover")
          }),
          /* @__PURE__ */ jsx3("p", {
            className: "dim",
            children: t("coverNote")
          }),
          /* @__PURE__ */ jsx3("a", {
            className: "btn sm",
            "data-act": "cover",
            href: url,
            download: `${(reel.title || reel.id).replace(/[\\/:*?"<>|…]+/g, " ").trim()}.jpg`,
            children: t("downloadCover")
          })
        ]
      })
    ]
  });
}
function Auto({ studio, note, onPick, toBrief }) {
  const { t, reel, work, phase, lang, agentBusy } = studio;
  const [done, setDone] = useState2(false), [past, setPast] = useState2(false), cover = useCover(studio);
  if (phase === "setup")
    return /* @__PURE__ */ jsx3("div", {
      className: "auto",
      children: /* @__PURE__ */ jsxs3("div", {
        className: "now",
        role: "status",
        children: [
          /* @__PURE__ */ jsxs3("div", {
            className: "l",
            children: [
              /* @__PURE__ */ jsx3("b", {
                children: t("setupTitle")
              }),
              /* @__PURE__ */ jsx3("span", {
                className: "mono",
                children: t("percent", work.percent ?? 0)
              })
            ]
          }),
          /* @__PURE__ */ jsx3(Bar, {
            value: work.percent ?? 0
          }),
          /* @__PURE__ */ jsx3("p", {
            children: t(work.kind === "font" ? "setupFont" : (work.step ?? "").startsWith("downloading") ? "setupModel" : "setupLibraries")
          }),
          /* @__PURE__ */ jsx3("p", {
            className: "dim",
            children: t("setupNote")
          })
        ]
      })
    });
  const working = phase === "fetch" || phase === "transcribe" || phase === "work" || phase === "waiting" && agentBusy;
  if (working) {
    const now = stepOf(reel, work, phase), percent = work && phase !== "waiting" ? work.percent ?? 0 : 0;
    const list = shots(reel), limit = phase === "work" ? readyShots(reel, work, list) : list.length;
    return /* @__PURE__ */ jsxs3("div", {
      className: "auto",
      children: [
        /* @__PURE__ */ jsxs3("div", {
          className: "now",
          role: "status",
          children: [
            /* @__PURE__ */ jsxs3("div", {
              className: "l",
              children: [
                /* @__PURE__ */ jsx3("b", {
                  children: t(`now.${now}`)
                }),
                /* @__PURE__ */ jsx3("span", {
                  className: "mono",
                  children: t("stepOf", now + 1, STEPS)
                })
              ]
            }),
            /* @__PURE__ */ jsx3(Bar, {
              value: (now + percent / 100) / STEPS * 100
            })
          ]
        }),
        /* @__PURE__ */ jsx3("div", {
          className: "frames",
          children: reel.clips.length ? /* @__PURE__ */ jsx3(Storyboard, {
            studio,
            limit
          }) : /* @__PURE__ */ jsxs3(Fragment2, {
            children: [
              /* @__PURE__ */ jsx3(Materials, {
                studio
              }),
              /* @__PURE__ */ jsx3("p", {
                className: "hint",
                children: t("firstFrames")
              })
            ]
          })
        }),
        /* @__PURE__ */ jsx3(Steps, {
          t,
          now
        })
      ]
    });
  }
  if (!reel.video && !reel.clips.length)
    return /* @__PURE__ */ jsxs3("div", {
      className: "auto",
      children: [
        note && /* @__PURE__ */ jsx3("div", {
          className: "nt",
          children: note
        }),
        /* @__PURE__ */ jsxs3("div", {
          className: "now",
          children: [
            /* @__PURE__ */ jsx3("div", {
              className: "l",
              children: /* @__PURE__ */ jsx3("b", {
                children: t("waitingTitle")
              })
            }),
            /* @__PURE__ */ jsx3("p", {
              className: "dim",
              children: t("waitingText")
            })
          ]
        }),
        /* @__PURE__ */ jsx3("div", {
          className: "frames",
          children: /* @__PURE__ */ jsx3(Materials, {
            studio
          })
        })
      ]
    });
  const ready = reel.brief.tasks.filter(isClosed), need = reel.brief.tasks.filter((task) => !isClosed(task));
  const cut = reel.cuts.reduce((sum, each) => sum + each.n, 0);
  return /* @__PURE__ */ jsxs3("div", {
    className: "auto whole",
    children: [
      /* @__PURE__ */ jsxs3("div", {
        className: "col",
        children: [
          note,
          /* @__PURE__ */ jsx3(BeforeAfter, {
            studio
          }),
          /* @__PURE__ */ jsx3(Findings, {
            studio
          }),
          /* @__PURE__ */ jsx3(Cover, {
            studio,
            url: cover,
            aside: true
          })
        ]
      }),
      /* @__PURE__ */ jsxs3("div", {
        className: "col",
        children: [
          /* @__PURE__ */ jsxs3("div", {
            className: "frames",
            children: [
              /* @__PURE__ */ jsxs3("div", {
                className: "hd",
                children: [
                  /* @__PURE__ */ jsx3("h3", {
                    children: t("frames")
                  }),
                  /* @__PURE__ */ jsx3("span", {
                    className: "mono",
                    children: t("totals", tenths(reel.length, lang), Math.round(cut / 30))
                  })
                ]
              }),
              /* @__PURE__ */ jsx3(Storyboard, {
                studio,
                onPick
              })
            ]
          }),
          /* @__PURE__ */ jsx3(Cover, {
            studio,
            url: cover
          }),
          reel.brief.tasks.length > 0 && /* @__PURE__ */ jsxs3("div", {
            className: "attn",
            children: [
              /* @__PURE__ */ jsxs3("div", {
                className: "sec",
                children: [
                  /* @__PURE__ */ jsx3("h3", {
                    children: t("yourInstruction")
                  }),
                  /* @__PURE__ */ jsx3(Score, {
                    t,
                    brief: reel.brief
                  })
                ]
              }),
              /* @__PURE__ */ jsxs3("ul", {
                className: "list points",
                children: [
                  reel.brief.gaps.map((gap) => /* @__PURE__ */ jsx3(Gap, {
                    t,
                    text: gap
                  }, gap)),
                  need.map((task) => /* @__PURE__ */ jsx3(Task, {
                    studio,
                    task
                  }, task.id)),
                  done && ready.map((task) => /* @__PURE__ */ jsx3(Task, {
                    studio,
                    task
                  }, task.id))
                ]
              }),
              need.length > 0 && /* @__PURE__ */ jsxs3("div", {
                className: "row",
                children: [
                  /* @__PURE__ */ jsx3(FinishAll, {
                    studio
                  }),
                  /* @__PURE__ */ jsx3("button", {
                    className: "link",
                    "data-act": "points",
                    onClick: toBrief,
                    children: t("markYourself")
                  })
                ]
              }),
              ready.length > 0 && /* @__PURE__ */ jsxs3("button", {
                className: "fold",
                onClick: () => setDone(!done),
                "aria-expanded": done,
                children: [
                  /* @__PURE__ */ jsx3(Icon, {
                    name: "right"
                  }),
                  done ? t("hideDone") : t("moreDone", ready.length)
                ]
              })
            ]
          }),
          reel.history.length > 0 && /* @__PURE__ */ jsxs3("div", {
            className: "histo",
            children: [
              /* @__PURE__ */ jsxs3("button", {
                className: "fold",
                onClick: () => setPast(!past),
                "aria-expanded": past,
                children: [
                  /* @__PURE__ */ jsx3(Icon, {
                    name: "right"
                  }),
                  t("history")
                ]
              }),
              past && /* @__PURE__ */ jsx3("ol", {
                className: "steps past",
                children: reel.history.map((each) => /* @__PURE__ */ jsxs3("li", {
                  children: [
                    /* @__PURE__ */ jsx3("span", {
                      className: "mono",
                      children: each.rev
                    }),
                    /* @__PURE__ */ jsx3("span", {
                      children: describe(t, each.changes)
                    }),
                    /* @__PURE__ */ jsx3("span", {
                      className: "mono",
                      children: t(each.by === "person" ? "byPerson" : "byAgent")
                    })
                  ]
                }, each.rev))
              })
            ]
          })
        ]
      })
    ]
  });
}
var Score = ({ t, brief: { tasks, gaps } }) => /* @__PURE__ */ jsxs3("span", {
  className: "mono",
  children: [
    t("doneOf", ...scoreOf(tasks)),
    gaps.length > 0 && ` · ${t("unclear", gaps.length)}`
  ]
});
var Gap = ({ t, text }) => /* @__PURE__ */ jsxs3("li", {
  className: "bad",
  children: [
    /* @__PURE__ */ jsx3(Icon, {
      name: "warn"
    }),
    /* @__PURE__ */ jsxs3("span", {
      className: "t",
      children: [
        "«",
        text.replace(/^[\s.,;:–—-]+|[\s,;:–—-]+$/g, ""),
        "»"
      ]
    }),
    /* @__PURE__ */ jsx3("span", {
      className: "why",
      children: t("notUnderstood")
    })
  ]
});
function Materials({ studio }) {
  const { reel, net, t, lang } = studio;
  return /* @__PURE__ */ jsx3("ul", {
    className: "shots",
    children: reel.sources.filter((source) => source.kind !== "music").map((source) => /* @__PURE__ */ jsx3("li", {
      children: /* @__PURE__ */ jsxs3("div", {
        className: "shot",
        children: [
          /* @__PURE__ */ jsx3(Picture, {
            net,
            reel: reel.id,
            place: { src: source.id, frame: Math.floor((source.frames ?? 0) / 4) }
          }),
          /* @__PURE__ */ jsxs3("span", {
            className: "mono",
            children: [
              source.number,
              source.frames ? ` · ${t("seconds", tenths(source.frames, lang))}` : ""
            ]
          })
        ]
      })
    }, source.id))
  });
}

// studio/chat.js
var OPENS2 = 30000;
var SETTLE = 300;
async function bring(host, chat, settle = SETTLE) {
  const profile = host.state.profile?.get();
  if (chat) {
    const owner = profile && profile !== host.state.gatewayProfile?.get() ? { profile } : {};
    for (const expectHistory of [true, false])
      await host.openSession(chat, { ...owner, intent: "stack", awaitHydration: true, expectHistory, hydrationTimeoutMs: OPENS2 });
  } else
    await Promise.race([host.newChat(profile), wait(OPENS2).then(() => {
      throw new Error("no new chat");
    })]);
  await wait(settle);
  return chat || "new";
}
async function send(host, chat, text, { page = false, settle = SETTLE, tries = 25, pause = 200 } = {}) {
  let stop = () => {};
  try {
    const { busy } = host.state, given = (at) => host.composer.submit(at, text);
    let begun = false;
    const watch = () => {
      stop();
      begun = busy.get();
      stop = busy.listen((now) => {
        begun ||= now;
      });
    };
    watch();
    if (chat || page || !given("new")) {
      const at = await bring(host, chat, settle);
      watch();
      for (let left = tries;!given(at); left--) {
        if (left <= 0)
          return "failed";
        await wait(pause);
      }
    }
    for (let left = tries;!begun && left > 0; left--)
      await wait(pause);
    return begun ? "sent" : "unsure";
  } catch {
    return "failed";
  } finally {
    stop();
  }
}

// studio/manual.jsx
import { useEffect as useEffect3, useLayoutEffect as useLayoutEffect2, useMemo as useMemo4, useRef as useRef3, useState as useState4 } from "react";

// studio/tabs.jsx
import { Fragment as Fragment3, useMemo as useMemo3, useRef as useRef2, useState as useState3 } from "react";
import { jsx as jsx4, jsxs as jsxs4, Fragment as Fragment4 } from "react/jsx-runtime";
function Fix({ t, word, editable, save }) {
  const [text, setText] = useState3(word.text), next = text.trim();
  return /* @__PURE__ */ jsxs4("form", {
    className: "fix",
    onSubmit: (event) => {
      event.preventDefault();
      if (editable && next && next !== word.text)
        save(next);
    },
    children: [
      /* @__PURE__ */ jsx4("input", {
        value: text,
        maxLength: 120,
        disabled: !editable,
        onChange: (event) => setText(event.target.value),
        "aria-label": t("onScreen")
      }),
      /* @__PURE__ */ jsx4("button", {
        className: "btn sm pri",
        "data-act": "saveWord",
        disabled: !editable || !next || next === word.text,
        children: t("save")
      })
    ]
  });
}
function Read({ studio, side, word, setWord, cuts = true, onCut, edit }) {
  const { t, reel, clock: clock2, lang, editable } = studio;
  const now = useClock(clock2, (at) => {
    for (const clip of reel.clips)
      for (const each of clip.words)
        if (at.frame >= each.start && at.frame < each.end)
          return `${clip.clip}/${each.id}`;
    return "";
  });
  const card = cardOf(reel), { video } = studio, spans = useMemo3(() => video ? plan(reel.clips, video.pieces) : [], [reel.clips, video]);
  return /* @__PURE__ */ jsxs4("div", {
    className: "read",
    children: [
      reel.clips.map((clip) => {
        const gone = (at) => (cuts ? reel.cuts.filter((each) => each.at === at && !each.clip) : []).map((each) => /* @__PURE__ */ jsx4("button", {
          className: "gone",
          onClick: () => onCut?.(each.id),
          children: each.text || t("cutPiece", tenths(each.n, lang))
        }, each.id));
        const over = reel.scenes.filter((scene) => !scene.fixed && scene.start >= clip.at && scene.start < clip.at + clip.n);
        const shown = written(clip.words), name = t("clip", reel.clips.indexOf(clip) + 1);
        const picked = word && clip.words.find((each) => `${clip.clip}/${each.id}` === word);
        return /* @__PURE__ */ jsxs4("div", {
          className: "par",
          children: [
            /* @__PURE__ */ jsx4("span", {
              className: "mono",
              children: clock(clip.at)
            }),
            /* @__PURE__ */ jsxs4("div", {
              className: "txt",
              children: [
                clip.at === 0 && gone(0),
                over.map((scene) => /* @__PURE__ */ jsxs4("div", {
                  className: "onscr",
                  children: [
                    nameOf(t, find(reel, scene.id)),
                    ": ",
                    /* @__PURE__ */ jsx4("b", {
                      children: scene.text.replace(/\n/g, " ")
                    })
                  ]
                }, scene.id)),
                !clip.words.length && /* @__PURE__ */ jsxs4("span", {
                  className: "dim silent",
                  children: [
                    name,
                    ", ",
                    t("noWords")
                  ]
                }),
                /* @__PURE__ */ jsx4("span", {
                  children: shown.map((each, i) => {
                    if (each.hidden)
                      return /* @__PURE__ */ jsxs4(Fragment3, {
                        children: [
                          i > 0 && " ",
                          /* @__PURE__ */ jsxs4("span", {
                            className: "dim silent",
                            "data-hidden": "",
                            children: [
                              shown.length < 2 && `${name}, `,
                              t("hiddenHere"),
                              edit && /* @__PURE__ */ jsxs4(Fragment4, {
                                children: [
                                  " ",
                                  /* @__PURE__ */ jsx4("button", {
                                    className: "link",
                                    "data-act": "showAgain",
                                    disabled: !editable,
                                    onClick: () => edit({ op: "caption", clip: clip.clip, words: each.hidden, text: null }),
                                    children: t("showAgain")
                                  })
                                ]
                              })
                            ]
                          })
                        ]
                      }, each.hidden[0]);
                    const key = `${clip.clip}/${each.id}`;
                    return /* @__PURE__ */ jsxs4(Fragment3, {
                      children: [
                        i > 0 && !each.glue && " ",
                        /* @__PURE__ */ jsx4("span", {
                          className: "w",
                          role: "button",
                          tabIndex: side ? -1 : 0,
                          "data-word": key,
                          "data-on": now === key || undefined,
                          "data-doubt": each.doubt,
                          "data-sel": word === key || undefined,
                          onClick: () => {
                            clock2.seek(each.start);
                            setWord?.(word === key ? "" : key);
                          },
                          onKeyDown: (event) => {
                            if (event.key === "Enter" || event.key === " ") {
                              event.preventDefault();
                              clock2.seek(each.start);
                              setWord?.(word === key ? "" : key);
                            }
                          },
                          children: each.text
                        })
                      ]
                    }, key);
                  })
                }),
                gone(clip.at + clip.n)
              ]
            }),
            picked && !side && /* @__PURE__ */ jsxs4("div", {
              className: "pop",
              children: [
                /* @__PURE__ */ jsxs4("b", {
                  children: [
                    "«",
                    picked.text,
                    "»"
                  ]
                }),
                picked.heard && /* @__PURE__ */ jsx4("span", {
                  className: "dim",
                  children: t("heardAs", picked.heard)
                }),
                picked.other ? /* @__PURE__ */ jsx4("span", {
                  className: "dim",
                  children: t("otherwise", picked.other)
                }) : picked.doubt && !picked.maybe && /* @__PURE__ */ jsx4("span", {
                  className: "dim",
                  children: t("unsure")
                }),
                picked.maybe && /* @__PURE__ */ jsx4("span", {
                  children: t("maybeName", picked.maybe, placesOf(reel, picked.maybe))
                }),
                edit && /* @__PURE__ */ jsx4(Fix, {
                  t,
                  word: picked,
                  editable,
                  save: (text) => edit({ op: "caption", clip: clip.clip, words: picked.words ?? [picked.id], text })
                }, `${word}/${picked.text}`),
                /* @__PURE__ */ jsxs4("div", {
                  className: "row",
                  children: [
                    /* @__PURE__ */ jsxs4("button", {
                      className: "btn sm",
                      "data-act": "listen",
                      disabled: !heard(spans, picked),
                      title: heard(spans, picked) ? undefined : t("listenLater"),
                      onClick: () => {
                        clock2.seek(Math.max(0, picked.start - 15));
                        clock2.play(true);
                      },
                      children: [
                        /* @__PURE__ */ jsx4(Icon, {
                          name: "play"
                        }),
                        t("listen")
                      ]
                    }),
                    edit && /* @__PURE__ */ jsx4("button", {
                      className: "btn sm",
                      "data-act": "hideWord",
                      disabled: !editable,
                      onClick: () => edit({ op: "caption", clip: clip.clip, words: picked.words ?? [picked.id], text: "" }),
                      children: t("hideWord")
                    }),
                    picked.maybe && edit && [true, false].map((is) => /* @__PURE__ */ jsx4("button", {
                      className: "btn sm",
                      "data-act": is ? "isName" : "isWord",
                      disabled: !editable,
                      onClick: () => edit({ op: "set", meant: { [picked.maybe]: is } }),
                      children: t(is ? "isName" : "isWord", picked.maybe)
                    }, String(is))),
                    picked.other && edit && /* @__PURE__ */ jsx4("button", {
                      className: "btn sm",
                      "data-act": "takeOther",
                      disabled: !editable,
                      onClick: () => edit({ op: "caption", clip: clip.clip, words: picked.other.words, text: picked.other.other }),
                      children: t("takeOther")
                    }),
                    picked.heard && edit && /* @__PURE__ */ jsx4("button", {
                      className: "btn sm",
                      "data-act": "asHeard",
                      disabled: !editable,
                      onClick: () => edit({ op: "caption", clip: clip.clip, words: picked.words, text: null }),
                      children: t("asHeard")
                    })
                  ]
                })
              ]
            })
          ]
        }, clip.clip);
      }),
      card && /* @__PURE__ */ jsxs4("div", {
        className: "par",
        children: [
          /* @__PURE__ */ jsx4("span", {
            className: "mono",
            children: clock(card.start)
          }),
          /* @__PURE__ */ jsx4("div", {
            className: "txt",
            children: /* @__PURE__ */ jsxs4("div", {
              className: "onscr",
              children: [
                t("card"),
                ": ",
                /* @__PURE__ */ jsx4("b", {
                  children: card.text.replace(/\n/g, " ")
                })
              ]
            })
          })
        ]
      })
    ]
  });
}
function TextTab(props) {
  const { studio, word, setWord } = props, { t, reel, clock } = studio;
  const [cuts, setCuts] = useState3(true), box = useRef2(null);
  const doubts = useMemo3(() => allWords(reel).filter((each) => each.doubt), [reel]);
  if (!reel.clips.length)
    return /* @__PURE__ */ jsx4("p", {
      className: "hint",
      children: t("textLater")
    });
  const next = () => {
    const at = doubts.findIndex((each) => `${each.clip}/${each.id}` === word), found = doubts[(at + 1) % doubts.length], key = `${found.clip}/${found.id}`;
    setWord(key);
    clock.seek(found.start);
    box.current.querySelector(`[data-word="${key}"]`)?.scrollIntoView({ block: "center" });
  };
  return /* @__PURE__ */ jsxs4("div", {
    className: "wrap",
    ref: box,
    children: [
      /* @__PURE__ */ jsx4("div", {
        className: "offstage",
        children: /* @__PURE__ */ jsx4(Player, {
          ...studio
        })
      }),
      /* @__PURE__ */ jsxs4("div", {
        className: "note",
        children: [
          /* @__PURE__ */ jsxs4("span", {
            children: [
              /* @__PURE__ */ jsx4("b", {
                children: t(reel.captions === false ? "noCaptions" : studio.phase === "final" ? "readDone" : "readFirst")
              }),
              " ",
              doubts.length ? t("doubts", doubts.length) : t("noDoubts")
            ]
          }),
          /* @__PURE__ */ jsxs4("div", {
            className: "row",
            children: [
              doubts.length > 0 && /* @__PURE__ */ jsx4("button", {
                className: "btn sm",
                onClick: next,
                children: t("nextDoubt")
              }),
              reel.cuts.length > 0 && /* @__PURE__ */ jsx4("button", {
                className: "link",
                onClick: () => setCuts(!cuts),
                children: t(cuts ? "hideCuts" : "showCuts")
              })
            ]
          })
        ]
      }),
      /* @__PURE__ */ jsx4(Read, {
        ...props,
        cuts
      })
    ]
  });
}
function BriefTab({ studio, edit }) {
  const { t, reel } = studio, { text, tasks, gaps } = reel.brief;
  if (!text)
    return /* @__PURE__ */ jsx4("p", {
      className: "hint",
      children: t("noBrief")
    });
  const pieces = (reel.brief.pieces ?? [[text, false]]).map(([words, missing], i) => missing ? /* @__PURE__ */ jsx4("mark", {
    children: words
  }, i) : words);
  return /* @__PURE__ */ jsxs4("div", {
    className: "wrap",
    children: [
      /* @__PURE__ */ jsx4("p", {
        className: "quote",
        children: pieces
      }),
      tasks.length > 0 && /* @__PURE__ */ jsxs4("div", {
        className: "sec",
        children: [
          /* @__PURE__ */ jsx4("h3", {
            children: t("points")
          }),
          /* @__PURE__ */ jsx4(Score, {
            t,
            brief: reel.brief
          }),
          /* @__PURE__ */ jsx4(FinishAll, {
            studio
          })
        ]
      }),
      /* @__PURE__ */ jsxs4("ul", {
        className: "list",
        children: [
          gaps.map((gap) => /* @__PURE__ */ jsx4(Gap, {
            t,
            text: gap
          }, gap)),
          [...tasks].sort((a, b) => isClosed(a) - isClosed(b)).map((task) => /* @__PURE__ */ jsx4(Task, {
            studio,
            task,
            edit
          }, task.id))
        ]
      })
    ]
  });
}
function Drop({ t, onFiles, children, first }) {
  const input = useRef2(null), [over, setOver] = useState3(false);
  const take = (event) => {
    event.preventDefault();
    event.stopPropagation();
    setOver(false);
    onFiles([...event.dataTransfer?.files ?? []]);
  };
  return /* @__PURE__ */ jsxs4("div", {
    className: "dropz",
    "data-over": over || undefined,
    onDragOver: (event) => {
      event.preventDefault();
      event.stopPropagation();
      setOver(true);
    },
    onDragLeave: () => setOver(false),
    onDrop: take,
    children: [
      /* @__PURE__ */ jsx4(Icon, {
        name: "up"
      }),
      /* @__PURE__ */ jsx4("span", {
        children: t(first ? "dropFirst" : "drop")
      }),
      /* @__PURE__ */ jsx4("button", {
        className: "btn sm",
        onClick: () => input.current.click(),
        children: t("choose")
      }),
      children,
      /* @__PURE__ */ jsx4("input", {
        ref: input,
        type: "file",
        multiple: true,
        hidden: true,
        accept: "video/*,image/*,audio/*,.heic,.heif,.mkv,.mts,.m2ts",
        onChange: (event) => {
          onFiles([...event.target.files]);
          event.target.value = "";
        }
      })
    ]
  });
}
function Thumb({ studio, source }) {
  const url = useStill(studio.net, studio.reel.id, source.kind === "music" ? null : { src: source.id, frame: Math.floor((source.frames ?? 0) / 4) });
  return /* @__PURE__ */ jsx4("span", {
    className: "th",
    children: url ? /* @__PURE__ */ jsx4("img", {
      src: url,
      alt: ""
    }) : /* @__PURE__ */ jsx4(Icon, {
      name: { photo: "image", music: "music" }[source.kind] ?? "film"
    })
  });
}
function Upload({ t, lang, each, control, install }) {
  const total = megabytes(each.size, lang), bad = ["broken", "stumbled", "failed"].includes(each.state);
  const text = each.state === "failed" ? each.why : each.state === "broken" ? t("broken") : each.state === "stumbled" ? t("stumbled") : each.state === "paused" ? t("paused") : each.state === "libraries" ? t(install ? "refused.no_libraries" : "libraries") : each.state === "read" ? t("reading") : each.state === "check" ? t("checking") : each.state === "done" ? each.why : t("uploading", megabytes(each.have, lang), total, each.left == null ? "" : t("minutes", each.left));
  const percent = Math.round(100 * each.have / each.size);
  return /* @__PURE__ */ jsxs4("li", {
    className: bad ? "bad" : "",
    "data-upload": each.state,
    children: [
      /* @__PURE__ */ jsx4("span", {
        className: "mono"
      }),
      /* @__PURE__ */ jsx4("span", {
        className: "th",
        children: /* @__PURE__ */ jsx4(Icon, {
          name: "up"
        })
      }),
      /* @__PURE__ */ jsx4("span", {
        className: "t name",
        title: each.name,
        children: short(each.name)
      }),
      /* @__PURE__ */ jsx4("span", {
        className: "mono",
        children: t("percent", percent)
      }),
      each.state !== "done" && each.state !== "failed" && /* @__PURE__ */ jsx4(Bar, {
        value: percent
      }),
      /* @__PURE__ */ jsx4("span", {
        className: "why",
        role: "status",
        children: text
      }),
      /* @__PURE__ */ jsxs4("div", {
        className: "acts",
        children: [
          each.state === "libraries" && install && /* @__PURE__ */ jsx4("button", {
            className: "btn sm",
            "data-act": "install",
            onClick: install,
            children: t("install")
          }),
          each.state === "paused" ? /* @__PURE__ */ jsx4("button", {
            className: "btn sm",
            onClick: () => control(each, "go"),
            children: t("resume")
          }) : ["go", "broken", "stumbled"].includes(each.state) ? /* @__PURE__ */ jsx4("button", {
            className: "btn sm",
            onClick: () => control(each, "pause"),
            children: t("pauseUpload")
          }) : null,
          each.state !== "check" && /* @__PURE__ */ jsx4("button", {
            className: "btn sm",
            onClick: () => control(each, "drop"),
            children: t(each.state === "done" || each.state === "failed" ? "close" : "drop_it")
          })
        ]
      })
    ]
  });
}
function FilesTab({ studio, uploads, control, onFiles, install, closeLost }) {
  const { t, reel, lang } = studio;
  return /* @__PURE__ */ jsxs4("div", {
    className: "wrap",
    children: [
      /* @__PURE__ */ jsx4(Drop, {
        t,
        onFiles,
        children: /* @__PURE__ */ jsx4("span", {
          className: "dim",
          children: t("bigFiles")
        })
      }),
      /* @__PURE__ */ jsxs4("ul", {
        className: "list files",
        children: [
          uploads.map((each) => /* @__PURE__ */ jsx4(Upload, {
            t,
            lang,
            each,
            control,
            install: studio.phase === "setup" ? null : install
          }, each.key)),
          (reel.lost ?? []).map((each) => /* @__PURE__ */ jsxs4("li", {
            className: "bad",
            "data-lost": each.id,
            children: [
              /* @__PURE__ */ jsx4("span", {
                className: "mono"
              }),
              /* @__PURE__ */ jsx4("span", {
                className: "th",
                children: /* @__PURE__ */ jsx4(Icon, {
                  name: "warn"
                })
              }),
              /* @__PURE__ */ jsx4("span", {
                className: "t name",
                title: each.name,
                children: short(each.name)
              }),
              /* @__PURE__ */ jsxs4("span", {
                className: "why",
                children: [
                  t("linkFailed"),
                  ". ",
                  linkSaid(t, each.code)
                ]
              }),
              /* @__PURE__ */ jsx4("div", {
                className: "acts",
                children: /* @__PURE__ */ jsx4("button", {
                  className: "btn sm",
                  disabled: studio.offline || Boolean(studio.saving),
                  onClick: () => closeLost(each.id),
                  children: t("close")
                })
              })
            ]
          }, each.id)),
          reel.sources.map((source) => /* @__PURE__ */ jsxs4("li", {
            children: [
              /* @__PURE__ */ jsx4("span", {
                className: "mono",
                children: source.number
              }),
              /* @__PURE__ */ jsx4(Thumb, {
                studio,
                source
              }),
              /* @__PURE__ */ jsx4("span", {
                className: "t name",
                title: (source.names ?? []).join(" / ") || undefined,
                children: (source.names ?? []).map(short).join(" / ") || t(source.kind)
              }),
              /* @__PURE__ */ jsx4("span", {
                className: "mono",
                children: [source.frames && t("seconds", tenths(source.frames, lang)), source.size != null && t("mb", megabytes(source.size, lang))].filter(Boolean).join(" · ")
              }),
              (source.said || source.heard) && /* @__PURE__ */ jsx4("span", {
                className: "why",
                children: source.said ? `«${source.said}»` : t(`heard.${source.heard}`)
              })
            ]
          }, source.id))
        ]
      }),
      reel.sources.length > 0 && /* @__PURE__ */ jsx4("p", {
        className: "hint",
        children: t("numbers")
      })
    ]
  });
}

// studio/manual.jsx
import { jsx as jsx5, jsxs as jsxs5, Fragment as Fragment5 } from "react/jsx-runtime";
var TRACKS = [["clips", "film"], ["scenes", "layers"], ["inserts", "image"], ["text", "text"], ["voice", "voice"], ["music", "music"]];
function useWave(reel, video) {
  const [peaks, setPeaks] = useState4(null);
  useEffect3(() => {
    if (!video)
      return;
    let live = true;
    video.blob.arrayBuffer().then((bytes) => new OfflineAudioContext(1, 1, 8000).decodeAudioData(bytes)).then((sound) => {
      if (!live)
        return;
      const samples = sound.getChannelData(0), each = sound.sampleRate / 30, out = [];
      for (let frame = 0;frame * each < samples.length; frame++) {
        let most = 0;
        for (let i = Math.floor(frame * each);i < Math.min(samples.length, (frame + 1) * each); i += 4)
          most = Math.max(most, Math.abs(samples[i]));
        out.push(most);
      }
      setPeaks({ video, loud: out });
    }, () => live && setPeaks(null));
    return () => {
      live = false;
    };
  }, [video]);
  return useMemo4(() => {
    if (!video || peaks?.video !== video)
      return null;
    const { loud } = peaks, spans = plan(reel.clips, video.pieces), top = loud.reduce((most, each) => Math.max(most, each), 0.05), out = [];
    for (let i = 0;i < 220; i++) {
      const from = i / 220 * reel.length, to = (i + 1) / 220 * reel.length;
      let most = 0;
      for (let frame = Math.floor(from);frame < to; frame++) {
        const span = spans.find((each) => frame >= each.at && frame < each.at + each.n);
        if (span?.from != null)
          most = Math.max(most, loud[span.from + frame - span.at] ?? 0);
      }
      const high = Math.max(0.03, most / top) * 48;
      out.push(`M${i + 0.5} ${50 - high}V${50 + high}`);
    }
    return out.join("");
  }, [reel, video, peaks]);
}
function Block({ item, id, from, to, length, label, name, selected, changed, editable, onDown, onKey, onPick, back, children }) {
  const box = useRef3(null), [tight, setTight] = useState4(false);
  useLayoutEffect2(() => {
    const look = () => setTight(box.current.firstChild.offsetWidth + 8 > box.current.clientWidth);
    look();
    const watch = new ResizeObserver(look);
    watch.observe(box.current);
    return () => watch.disconnect();
  }, [label]);
  const left = `${from / length * 100}%`, width = `${(to - from) / length * 100}%`;
  return /* @__PURE__ */ jsxs5("button", {
    className: "blk",
    ref: box,
    "data-id": id,
    "data-sel": selected ? "" : undefined,
    "data-chg": changed ? "" : undefined,
    "data-tight": tight || undefined,
    "aria-pressed": selected,
    "aria-label": `${name}, ${clock(from)}`,
    "data-left": left,
    "data-width": width,
    style: { left, width, ...back },
    onPointerDown: (event) => onDown?.(event, item, id),
    onKeyDown: (event) => onKey?.(event, id),
    onClick: (event) => {
      if (event.detail === 0)
        onPick(id);
    },
    children: [
      /* @__PURE__ */ jsx5("span", {
        children: label
      }),
      children,
      selected && editable && item?.type === "clip" && /* @__PURE__ */ jsxs5(Fragment5, {
        children: [
          /* @__PURE__ */ jsx5("span", {
            className: "grip",
            "data-e": "0"
          }),
          /* @__PURE__ */ jsx5("span", {
            className: "grip",
            "data-e": "1"
          })
        ]
      })
    ]
  });
}
function ClipBlock({ studio, clip, ...rest }) {
  const url = useStill(studio.net, studio.reel.id, { src: clip.src, frame: clip.first + Math.floor(Math.min(20, clip.n / 2)), shade: clip.shade });
  return /* @__PURE__ */ jsx5(Block, {
    ...rest,
    back: url ? { backgroundImage: `url(${url})` } : undefined
  });
}
function Manual({ studio, note, selected, select, zoom, setZoom, edit, mark, goText, dirty }) {
  const { t, reel, clock: clock2, editable, video, lang, phase } = studio;
  const open = useRef3(editable), lanes = useRef3(null), scroll = useRef3(null), head = useRef3(null), focus = useRef3(null);
  const [hint, setHint] = useState4("");
  open.current = editable;
  const wave = useWave(reel, video), length = Math.max(1, reel.length), item = find(reel, selected);
  const changed = useMemo4(() => new Set((dirty ? reel.last?.changes ?? [] : []).map((each) => each.op === "set" ? "music" in (each.fields ?? {}) && "music" : each.clip ?? each.insert ?? each.scene)), [reel, dirty]);
  const seek = useSeekBar(clock2, length), second = useClock(clock2, (now) => Math.floor(now.frame / 30));
  const card = hasCard(reel) && find(reel, reel.scenes.find((scene) => scene.fixed === "end")?.id);
  useEffect3(() => {
    let was = clock2.frame, playing = false, jumps = clock2.jumps;
    const place = () => {
      if (!head.current)
        return;
      head.current.style.left = `${clock2.frame / length * 100}%`;
      const box = scroll.current, at = (frame) => frame / length * box.scrollWidth - box.scrollLeft, seen = (x) => x >= 0 && x < box.clientWidth;
      if (clock2.playing && box.scrollWidth > box.clientWidth && !seen(at(clock2.frame)) && (!playing || jumps !== clock2.jumps || seen(at(was))) && !lanes.current.querySelector("[data-drag]"))
        box.scrollLeft += at(clock2.frame) - box.clientWidth * 0.1;
      was = clock2.frame;
      playing = clock2.playing;
      jumps = clock2.jumps;
    };
    place();
    return clock2.hear(place);
  }, [clock2, length]);
  useLayoutEffect2(() => {
    const box = scroll.current;
    if (box)
      box.scrollLeft = clock2.frame / length * box.scrollWidth - box.clientWidth / 2;
  }, [zoom]);
  useEffect3(() => {
    setHint("");
    const drop = lanes.current?.querySelector(".drop");
    if (drop)
      drop.style.display = "none";
  }, [reel.rev]);
  useEffect3(() => {
    if (focus.current) {
      lanes.current?.querySelector(`.blk[data-id="${focus.current}"]`)?.focus({ preventScroll: true });
      focus.current = null;
    }
  }, [reel.rev]);
  const pick = (id) => {
    select(id);
    const found = find(reel, id);
    if (found) {
      clock2.play(false);
      clock2.seek(found.start);
    }
  };
  const saidIn = (id) => {
    const clip = reel.clips.find((each) => each.clip === id);
    return textOf(clip.words.slice(0, 3)) || nameOf(t, find(reel, id));
  };
  const nudge = (id, step) => {
    const what = find(reel, id);
    return !what || what.fixed ? null : what.type === "clip" ? shiftClip(reel, id, step) : what.type === "music" ? shiftMusic(reel, step * 15).edit : stepOver(reel, what, step);
  };
  const down = (event, what, id) => {
    if (event.button)
      return;
    const box = event.currentTarget, grip = event.target.closest(".grip"), start = event.clientX, perPixel = length / lanes.current.getBoundingClientRect().width;
    const movable = editable && what && !what.fixed;
    let moved = false, plan = null;
    box.setPointerCapture(event.pointerId);
    const drop = lanes.current.querySelector(".drop");
    const move = (each) => {
      const by = each.clientX - start;
      if (!moved && Math.abs(by) < 4)
        return;
      if (!movable)
        return;
      moved = true;
      box.dataset.drag = "";
      if (grip) {
        const edge = +grip.dataset.e;
        plan = trimClip(find(reel, id), edge, Math.round(by * perPixel));
        box.style.width = `${plan.n / length * 100}%`;
        if (!edge)
          box.style.left = `${(what.start + plan.by) / length * 100}%`;
        setHint(t("hintLength", nameOf(t, what), tenths(plan.n, lang)));
        return;
      }
      box.style.transform = `translateX(${by}px)`;
      const at = what.start + by * perPixel;
      if (what.type === "clip") {
        plan = dropClip(reel, id, at + (what.end - what.start) / 2);
        drop.style.left = `${plan.at / length * 100}%`;
        drop.style.display = "block";
        setHint(plan.after === "start" ? t("hintFirst", nameOf(t, what)) : t("hintAfter", nameOf(t, what), saidIn(plan.after)));
      } else if (what.type === "music") {
        plan = shiftMusic(reel, by * perPixel);
        box.style.transform = "";
        box.style.left = `${plan.at / length * 100}%`;
        box.style.width = `${(length - plan.at) / length * 100}%`;
        setHint(t("hintTime", nameOf(t, what), clock(plan.at)));
      } else {
        plan = moveOver(reel, what, at);
        setHint(plan.said ? t("hintWord", nameOf(t, what), plan.said) : t("hintTime", nameOf(t, what), clock(plan.start)));
      }
    };
    const end = async (each) => {
      for (const [name, act] of [["pointermove", move], ["pointerup", end], ["pointercancel", end]])
        box.removeEventListener(name, act);
      drop.style.display = "none";
      if (!moved)
        return pick(id);
      select(id);
      setHint("");
      if (each.type === "pointerup" && plan?.edit && open.current)
        await edit(plan.edit);
      delete box.dataset.drag;
      box.style.transform = "";
      box.style.left = box.dataset.left;
      box.style.width = box.dataset.width;
    };
    box.addEventListener("pointermove", move);
    box.addEventListener("pointerup", end);
    box.addEventListener("pointercancel", end);
  };
  const key = (event, id) => {
    const step = { ArrowLeft: -1, ArrowRight: 1 }[event.key];
    if (!step)
      return;
    event.preventDefault();
    select(id);
    const change = editable && nudge(id, step);
    if (change) {
      focus.current = id;
      edit(change);
    }
  };
  const block = (what, label, more) => ({ item: what, id: what.id, from: what.start, to: what.end, length, label, name: nameOf(t, what), selected: selected === what.id, changed: changed.has(what.id), editable, onDown: down, onKey: key, onPick: pick, ...more });
  const spots = useMemo4(() => {
    const by = new Map;
    for (const cut of reel.cuts)
      by.set(cut.at, [...by.get(cut.at) ?? [], cut]);
    return [...by];
  }, [reel]);
  const lane = {
    clips: /* @__PURE__ */ jsxs5(Fragment5, {
      children: [
        reel.clips.map((clip) => /* @__PURE__ */ jsx5(ClipBlock, {
          studio,
          clip,
          ...block(find(reel, clip.clip), "")
        }, clip.clip)),
        card && /* @__PURE__ */ jsx5(Block, {
          ...block(card, ""),
          back: { background: reel.stage?.brand?.primary ?? "#16181d" }
        }),
        spots.map(([at, list]) => /* @__PURE__ */ jsx5("button", {
          className: "snip",
          "data-id": list[0].id,
          "data-sel": list.some((cut) => cut.id === selected) ? "" : undefined,
          style: { left: `${at / length * 100}%` },
          onClick: () => pick(list[0].id),
          "aria-label": `${t("cutPiece", tenths(list.reduce((sum, cut) => sum + cut.n, 0), lang))}, ${clock(at)}`
        }, at)),
        /* @__PURE__ */ jsx5("i", {
          className: "drop"
        })
      ]
    }),
    scenes: reel.scenes.map((scene) => {
      const what = find(reel, scene.id);
      return /* @__PURE__ */ jsx5(Block, {
        ...block(what, nameOf(t, what))
      }, scene.id);
    }),
    inserts: reel.inserts.map((insert) => {
      const what = find(reel, insert.id);
      return /* @__PURE__ */ jsx5(Block, {
        ...block(what, nameOf(t, what))
      }, insert.id);
    }),
    text: reel.clips.filter((clip) => textOf(clip.words)).map((clip) => /* @__PURE__ */ jsx5("button", {
      className: "blk",
      "data-doubt": clip.words.some((word) => word.doubt) || undefined,
      style: { left: `${clip.at / length * 100}%`, width: `${clip.n / length * 100}%` },
      onClick: () => goText(clip),
      "aria-label": `${t("tabText")}, ${clock(clip.at)}`,
      children: /* @__PURE__ */ jsx5("span", {
        children: textOf(clip.words)
      })
    }, clip.clip)),
    voice: wave && /* @__PURE__ */ jsx5("svg", {
      className: "voice",
      viewBox: "0 0 220 100",
      preserveAspectRatio: "none",
      "aria-hidden": "true",
      children: /* @__PURE__ */ jsx5("path", {
        d: wave,
        stroke: "currentColor",
        strokeWidth: ".55",
        fill: "none"
      })
    }),
    music: reel.music && /* @__PURE__ */ jsx5(Block, {
      ...block(find(reel, "music"), t("music"))
    })
  };
  return /* @__PURE__ */ jsxs5("div", {
    className: `man ${editable ? "" : "lock"}`,
    children: [
      note,
      /* @__PURE__ */ jsxs5("div", {
        className: "man-top",
        children: [
          /* @__PURE__ */ jsx5("div", {
            className: "man-pl",
            children: /* @__PURE__ */ jsx5(Player, {
              ...studio,
              big: true
            })
          }),
          /* @__PURE__ */ jsx5(Inspector, {
            studio,
            item,
            select,
            edit,
            nudge,
            mark
          }),
          /* @__PURE__ */ jsx5("div", {
            className: "man-side",
            children: /* @__PURE__ */ jsx5(Read, {
              studio,
              side: true,
              edit,
              onCut: pick
            })
          })
        ]
      }),
      /* @__PURE__ */ jsxs5("div", {
        className: "trans",
        children: [
          /* @__PURE__ */ jsx5(Transport, {
            studio
          }),
          /* @__PURE__ */ jsx5("span", {
            className: "sp"
          }),
          /* @__PURE__ */ jsx5("button", {
            className: "play",
            onClick: () => setZoom(Math.max(1, zoom / 2)),
            disabled: zoom <= 1,
            "aria-label": t("smaller"),
            children: /* @__PURE__ */ jsx5(Icon, {
              name: "minus"
            })
          }),
          /* @__PURE__ */ jsx5("button", {
            className: "play",
            onClick: () => setZoom(Math.min(8, zoom * 2)),
            disabled: zoom >= 8,
            "aria-label": t("larger"),
            children: /* @__PURE__ */ jsx5(Icon, {
              name: "plus"
            })
          })
        ]
      }),
      /* @__PURE__ */ jsxs5("div", {
        className: "tl",
        children: [
          /* @__PURE__ */ jsxs5("div", {
            className: "ic",
            children: [
              /* @__PURE__ */ jsx5("i", {
                style: { height: 18 }
              }),
              TRACKS.map(([name, icon]) => /* @__PURE__ */ jsxs5("span", {
                "data-l": name,
                title: t(`tracks.${name}`),
                children: [
                  /* @__PURE__ */ jsx5(Icon, {
                    name: icon
                  }),
                  /* @__PURE__ */ jsx5("em", {
                    children: t(`tracks.${name}`)
                  })
                ]
              }, name))
            ]
          }),
          /* @__PURE__ */ jsx5("div", {
            className: "scroll",
            ref: scroll,
            children: /* @__PURE__ */ jsxs5("div", {
              className: "lanes",
              ref: lanes,
              style: { width: `${zoom * 100}%` },
              children: [
                /* @__PURE__ */ jsx5("div", {
                  className: "ruler",
                  role: "slider",
                  tabIndex: 0,
                  "aria-label": t("position"),
                  "aria-valuemin": 0,
                  "aria-valuemax": Math.floor(length / 30),
                  "aria-valuenow": second,
                  "aria-valuetext": clock(second * 30),
                  onPointerDown: seek,
                  onKeyDown: seekKeys(clock2, length),
                  children: marks(length, 5 * zoom).map((at) => /* @__PURE__ */ jsx5("i", {
                    style: { left: `${at / length * 100}%` },
                    children: clock(at)
                  }, at))
                }),
                TRACKS.map(([name]) => /* @__PURE__ */ jsx5("div", {
                  className: "lane",
                  "data-l": name,
                  children: lane[name]
                }, name)),
                /* @__PURE__ */ jsx5("div", {
                  className: "head",
                  ref: head
                })
              ]
            })
          })
        ]
      }),
      /* @__PURE__ */ jsx5("p", {
        className: "hint",
        "data-hint": "",
        role: "status",
        children: hint || (studio.saving ? t("saving") : staleBy(reel) === "edits" && reel.last ? `${describe(t, reel.last.changes)}.` : "")
      })
    ]
  });
}
function Transport({ studio }) {
  const { t, reel, clock: clock2 } = studio, playing = useClock(clock2, (now) => now.playing), time = useClock(clock2, (now) => clock(now.frame));
  return /* @__PURE__ */ jsxs5(Fragment5, {
    children: [
      /* @__PURE__ */ jsx5("button", {
        className: "play",
        onClick: () => clock2.play(!playing),
        disabled: !reel.clips.length,
        "aria-label": t(playing ? "pause" : "play"),
        children: /* @__PURE__ */ jsx5(Icon, {
          name: playing ? "pause" : "play"
        })
      }),
      /* @__PURE__ */ jsxs5("span", {
        className: "mono",
        children: [
          /* @__PURE__ */ jsx5("b", {
            children: time
          }),
          " / ",
          clock(reel.length)
        ]
      })
    ]
  });
}
function Strip({ studio }) {
  const { t, reel, clock } = studio, seek = useSeekBar(clock, reel.length), second = useClock(clock, (now) => Math.floor(now.frame / 30)), head = useRef3(null);
  useEffect3(() => {
    const place = () => {
      if (head.current)
        head.current.style.left = `${clock.frame / Math.max(1, reel.length) * 100}%`;
    };
    place();
    return clock.hear(place);
  }, [clock, reel.length]);
  return /* @__PURE__ */ jsxs5("div", {
    className: "strip",
    role: "slider",
    tabIndex: 0,
    "aria-label": t("position"),
    "aria-valuemin": 0,
    "aria-valuemax": Math.floor(reel.length / 30),
    "aria-valuenow": second,
    onPointerDown: seek,
    onKeyDown: seekKeys(clock, reel.length),
    children: [
      shots(reel).map((shot) => /* @__PURE__ */ jsx5("span", {
        className: "s",
        "data-k": shot.card ? "scene" : reel.inserts.some((insert) => insert.id === shot.id) ? "insert" : "",
        style: { left: `calc(${shot.start / reel.length * 100}% + 1px)`, width: `calc(${(shot.end - shot.start) / reel.length * 100}% - 2px)` }
      }, `${shot.id}-${shot.start}`)),
      /* @__PURE__ */ jsx5("div", {
        className: "head",
        ref: head
      })
    ]
  });
}
function Inspector({ studio, item, select, edit, nudge, mark }) {
  const { t, reel, editable, lang, offline, agentBusy, phase } = studio, [open, setOpen] = useState4(false);
  const colour = /* @__PURE__ */ jsx5(Colour, {
    studio,
    item,
    edit,
    open,
    setOpen,
    whole: () => select(null)
  });
  if (!item)
    return /* @__PURE__ */ jsxs5("div", {
      className: "insp",
      children: [
        reel.clips.length > 0 && colour,
        /* @__PURE__ */ jsx5("h3", {
          children: t(editable ? "move" : "lookOnly")
        }),
        /* @__PURE__ */ jsx5("p", {
          className: "long",
          children: t(editable ? "moveText" : offline ? "lockedOffline" : !reel.clips.length ? "lockedEmpty" : agentBusy && phase !== "work" && phase !== "render" ? "busyAgent" : "lockedWork")
        })
      ]
    });
  const name = nameOf(t, item), long = tenths(item.end - item.start, lang), span = `${clock(item.start)}–${clock(item.end)}, ${t("seconds", long)}`;
  const write = /* @__PURE__ */ jsx5("button", {
    className: "link",
    onClick: () => mark(item.start, item.type === "cut" ? `${t("cutPiece", tenths(item.n, lang))}${item.text ? ` «${item.text}»` : ""}: ` : `${name}: `, true),
    children: t("write")
  });
  const step = (by, label, icon) => {
    const change = nudge(item.id, by);
    return /* @__PURE__ */ jsx5("button", {
      className: "btn sm sq",
      disabled: !editable || !change,
      onClick: () => edit(change),
      "aria-label": t(label),
      children: /* @__PURE__ */ jsx5(Icon, {
        name: icon
      })
    });
  };
  if (item.type === "clip") {
    const edge = (side, label, less, more) => {
      const now = item.trim[side] * (side ? -1 : 1), cut = trimClip(item, side, side ? -6 : 6), back = trimClip(item, side, side ? 6 : -6);
      return /* @__PURE__ */ jsxs5("div", {
        className: "stepper",
        children: [
          /* @__PURE__ */ jsxs5("span", {
            children: [
              t(label),
              /* @__PURE__ */ jsxs5("b", {
                children: [
                  now > 0 ? "−" : now < 0 ? "+" : "",
                  t("seconds", tenths(Math.abs(now), lang))
                ]
              })
            ]
          }),
          /* @__PURE__ */ jsx5("button", {
            className: "btn sm sq",
            "data-e": side,
            disabled: !editable || !cut.edit,
            onClick: () => edit(cut.edit),
            "aria-label": t(less),
            children: /* @__PURE__ */ jsx5(Icon, {
              name: "minus"
            })
          }),
          /* @__PURE__ */ jsx5("button", {
            className: "btn sm sq",
            "data-e": side,
            disabled: !editable || !back.edit,
            onClick: () => edit(back.edit),
            "aria-label": t(more),
            children: /* @__PURE__ */ jsx5(Icon, {
              name: "plus"
            })
          })
        ]
      });
    };
    const only = reel.clips.length < 2;
    return /* @__PURE__ */ jsxs5("div", {
      className: "insp",
      children: [
        /* @__PURE__ */ jsx5("h3", {
          children: name
        }),
        /* @__PURE__ */ jsx5("span", {
          className: "mono",
          children: span
        }),
        item.kind !== "photo" && edge(0, "begin", "startLater", "startEarlier"),
        edge(1, "end", "endEarlier", "endLater"),
        /* @__PURE__ */ jsxs5("div", {
          className: "row",
          children: [
            step(-1, "earlier", "left"),
            step(1, "later", "right"),
            /* @__PURE__ */ jsx5("button", {
              className: "btn sm",
              "data-act": "cut",
              disabled: !editable || only,
              title: only ? t("lastOne") : undefined,
              onClick: () => edit({ op: "cut", clip: item.id }),
              children: t("cut")
            })
          ]
        }),
        colour,
        write
      ]
    });
  }
  if (item.type === "cut")
    return /* @__PURE__ */ jsxs5("div", {
      className: "insp",
      children: [
        reel.cuts.filter((cut) => cut.at === item.at).map((cut) => /* @__PURE__ */ jsxs5("div", {
          className: "piece",
          children: [
            /* @__PURE__ */ jsx5("h3", {
              children: t(cut.clip ? "pausePiece" : "cutPiece", tenths(cut.n, lang))
            }),
            cut.why && /* @__PURE__ */ jsx5("span", {
              className: "mono",
              children: said(t, "why", cut.why)
            }),
            cut.text && /* @__PURE__ */ jsxs5("p", {
              children: [
                "«",
                cut.text,
                "»"
              ]
            }),
            /* @__PURE__ */ jsx5("div", {
              children: /* @__PURE__ */ jsx5("button", {
                className: "btn sm",
                "data-act": "restore",
                disabled: !editable,
                onClick: () => edit(restoring(cut)),
                children: t("restore")
              })
            })
          ]
        }, cut.id)),
        write
      ]
    });
  if (item.type === "music")
    return /* @__PURE__ */ jsxs5("div", {
      className: "insp",
      children: [
        /* @__PURE__ */ jsx5("h3", {
          children: name
        }),
        /* @__PURE__ */ jsx5("span", {
          className: "mono",
          children: [item.number && t("fileNumber", item.number), t("comesIn", clock(item.start))].filter(Boolean).join(" · ")
        }),
        /* @__PURE__ */ jsx5(Level, {
          t,
          level: item.level,
          editable,
          edit
        }),
        /* @__PURE__ */ jsxs5("div", {
          className: "row",
          children: [
            step(-1, "startEarlier", "left"),
            step(1, "startLater", "right"),
            /* @__PURE__ */ jsx5("button", {
              className: "btn sm",
              "data-act": "mute",
              disabled: !editable,
              onClick: () => edit({ op: "set", music: null }),
              children: t("noMusic")
            })
          ]
        }),
        write
      ]
    });
  if (item.fixed)
    return /* @__PURE__ */ jsxs5("div", {
      className: "insp",
      children: [
        /* @__PURE__ */ jsx5("h3", {
          children: name
        }),
        /* @__PURE__ */ jsxs5("span", {
          className: "mono",
          children: [
            t("seconds", long),
            " ",
            item.fixed === "end" ? t("afterReel") : ""
          ]
        }),
        item.text && /* @__PURE__ */ jsxs5("p", {
          children: [
            "«",
            item.text.replace(/\n/g, " "),
            "»"
          ]
        }),
        write
      ]
    });
  const words = textOf(allWords(reel).filter((word) => word.start >= item.start - 1 && word.start < item.end));
  return /* @__PURE__ */ jsxs5("div", {
    className: "insp",
    children: [
      /* @__PURE__ */ jsx5("h3", {
        children: name
      }),
      /* @__PURE__ */ jsx5("span", {
        className: "mono",
        children: span
      }),
      item.text && /* @__PURE__ */ jsxs5("p", {
        children: [
          "«",
          item.text.replace(/\n/g, " "),
          "»"
        ]
      }),
      /* @__PURE__ */ jsx5("p", {
        children: words ? t("holds", words) : t("holdsFrames")
      }),
      /* @__PURE__ */ jsxs5("div", {
        className: "row",
        children: [
          step(-1, "earlier", "left"),
          step(1, "later", "right")
        ]
      }),
      item.type === "insert" && colour,
      write
    ]
  });
}
var TONES = ["warmth", "tint", "saturation", "brightness", "contrast"];
function Colour({ studio, item, edit, open, setOpen, whole }) {
  const { t, reel, editable } = studio, own = (item ?? reel).color ?? {}, under = item ? reel.color ?? {} : {}, now = { ...under, ...own };
  const box = useRef3(null);
  useEffect3(() => {
    if (open)
      box.current.parentElement.scrollTop = box.current.offsetTop - box.current.parentElement.offsetTop;
  }, [open, item?.id]);
  const send = (color) => edit(!item ? { op: "set", color } : item.type === "clip" ? { op: "look", clip: item.id, color } : { op: "change_insert", insert: item.id, color });
  return /* @__PURE__ */ jsxs5("details", {
    className: "colour",
    "data-of": item?.id ?? "reel",
    ref: box,
    open,
    onToggle: (event) => setOpen(event.currentTarget.open),
    children: [
      /* @__PURE__ */ jsxs5("summary", {
        children: [
          t(item ? "colour" : "colourAll"),
          Object.keys(own).length > 0 && /* @__PURE__ */ jsx5("i", {})
        ]
      }),
      /* @__PURE__ */ jsxs5("label", {
        className: "tick",
        children: [
          /* @__PURE__ */ jsx5("input", {
            type: "checkbox",
            checked: Boolean(now.auto),
            disabled: !editable,
            onChange: (event) => send({ auto: toneOf(event.target.checked, under.auto) })
          }),
          t("tones.auto")
        ]
      }),
      TONES.map((name) => /* @__PURE__ */ jsx5(Knob, {
        name: t(`tones.${name}`),
        said: (value) => value > 0 ? `+${value}` : value < 0 ? `−${-value}` : "0",
        min: -100,
        max: 100,
        value: now[name] ?? 0,
        editable,
        send: (value) => send({ [name]: toneOf(value, under[name]) })
      }, `${item?.id}/${name}`)),
      /* @__PURE__ */ jsx5("button", {
        className: "btn sm",
        "data-act": "plain",
        disabled: !editable || !Object.keys(own).length,
        onClick: () => send(null),
        children: t(item && Object.keys(under).length ? "colourAsReel" : "colourAsFilmed")
      }),
      item && /* @__PURE__ */ jsx5("button", {
        className: "link",
        "data-act": "whole",
        onClick: whole,
        children: t("colourAll")
      })
    ]
  });
}
var Level = ({ t, level, editable, edit }) => /* @__PURE__ */ jsx5(Knob, {
  name: t("level"),
  said: (value) => t("db", value),
  min: LOUD[0],
  max: LOUD[1],
  value: level,
  editable,
  send: (value) => edit({ op: "set", music: { level: value } })
});
function Knob({ name, said, min, max, value, editable, send }) {
  const [now, setNow] = useState4(value), timer = useRef3(0), sent = useRef3(false);
  useEffect3(() => setNow(value), [value]);
  const save = async () => {
    clearTimeout(timer.current);
    timer.current = 0;
    if (now === value || sent.current)
      return;
    if (!editable)
      return setNow(value);
    sent.current = true;
    if (!await send(now))
      setNow(value);
    sent.current = false;
  };
  const last = useRef3(save);
  last.current = save;
  const later = () => {
    clearTimeout(timer.current);
    timer.current = setTimeout(() => last.current(), 600);
  };
  useEffect3(() => () => {
    if (timer.current)
      last.current();
  }, []);
  return /* @__PURE__ */ jsxs5("label", {
    children: [
      name,
      ": ",
      said(now),
      /* @__PURE__ */ jsx5("input", {
        type: "range",
        min,
        max,
        value: now,
        disabled: !editable && !sent.current,
        onChange: (event) => setNow(+event.target.value),
        onPointerUp: save,
        onPointerCancel: save,
        onKeyUp: later,
        onBlur: save
      })
    ]
  });
}

// studio/line.jsx
import { useEffect as useEffect4, useRef as useRef4, useSyncExternalStore } from "react";
import { jsx as jsx6, jsxs as jsxs6 } from "react/jsx-runtime";
var NEW = { text: "", mark: "", sending: false };
var lines = {
  all: {},
  heard: new Set,
  get: () => lines.all,
  listen: (each) => {
    lines.heard.add(each);
    return () => lines.heard.delete(each);
  },
  of: (reel) => lines.all[reel] ?? NEW,
  set(reel, facts) {
    lines.all = { ...lines.all, [reel]: { ...lines.of(reel), ...facts } };
    for (const each of lines.heard)
      each();
  }
};
var useLine = (reel) => useSyncExternalStore(lines.listen, lines.get)[reel] ?? NEW;
function withMark({ text, mark }, next) {
  const before = mark.trimEnd();
  return { text: next + (before && text.startsWith(before) ? text.slice(before.length).trimStart() : text), mark: next };
}
function Line({ t, line: { text, mark, sending }, onText, onSend, onChat, offline, touch, focus }) {
  const box = useRef4(null);
  useEffect4(() => {
    if (focus) {
      box.current.focus();
      box.current.setSelectionRange(text.length, text.length);
    }
  }, [focus]);
  const empty = !text.trim() || text.trim() === mark.trim(), off = offline || sending;
  const send = (event) => {
    event.preventDefault();
    if (!empty && !off)
      onSend(text.trim());
  };
  const keys = (event) => {
    if (event.key === "Enter" && !event.shiftKey && !touch && !event.nativeEvent.isComposing)
      send(event);
  };
  return /* @__PURE__ */ jsxs6("form", {
    className: "ask",
    onSubmit: send,
    children: [
      /* @__PURE__ */ jsx6("textarea", {
        ref: box,
        rows: 1,
        value: text,
        readOnly: sending,
        onChange: (event) => onText(event.target.value),
        onKeyDown: keys,
        placeholder: t("whatToFix"),
        "aria-label": t("whatToFix")
      }),
      /* @__PURE__ */ jsx6("button", {
        className: "btn sq pri",
        "data-act": "send",
        disabled: empty || off,
        "aria-label": t(sending ? "sending" : "send"),
        title: t(sending ? "sending" : "send"),
        children: /* @__PURE__ */ jsx6(Icon, {
          name: sending ? "spin" : "send",
          className: sending ? "spin" : ""
        })
      }),
      /* @__PURE__ */ jsxs6("button", {
        className: "btn",
        type: "button",
        "data-act": "chat",
        disabled: off,
        onClick: onChat,
        title: t("openChat"),
        "aria-label": t("openChat"),
        children: [
          /* @__PURE__ */ jsx6(Icon, {
            name: "chat"
          }),
          /* @__PURE__ */ jsx6("span", {
            children: t("chat")
          })
        ]
      })
    ]
  });
}

// studio/studio.jsx
import { jsx as jsx7, jsxs as jsxs7, Fragment as Fragment6 } from "react/jsx-runtime";
var ID = "hermes-reelsmaker";
var BUSY = ["setup", "fetch", "transcribe", "work", "render"];
var QUICK = 1000;
var SLOW = 5000;
var asked = { reel: "", heard: new Set };
function show(reel) {
  asked.reel = reel;
  for (const listener of asked.heard)
    listener(reel);
}
var never = { get: () => false, listen: () => () => {}, subscribe: () => () => {} };
var coarse = typeof matchMedia === "function" ? matchMedia("(pointer: coarse)") : null;
function Studio({ ctx, net, news, aside }) {
  const t = usePluginI18n(ID), { locale } = useI18n(), lang = locale.startsWith("ru") ? "ru" : "en";
  const agentBusy = Boolean(useValue(host.state?.busy ?? never));
  const [id, setId] = useState5(asked.reel || ctx.storage.get("reel", "") || null), [list, setList] = useState5(null), [reel, setReel] = useState5(null), [work, setWork] = useState5(null), [failed, setFailed] = useState5({});
  const [offline, setOffline] = useState5(false), [trouble, setTrouble] = useState5(""), [message, setMessage] = useState5(null);
  const [mode, setMode] = useState5(() => ctx.storage.get("mode", "auto")), [tab, setTab] = useState5("edit"), [menu, setMenu] = useState5(false);
  const [selected, select] = useState5(null), [word, setWord] = useState5(""), [zoom, setZoom] = useState5(1);
  const [video, setVideo] = useState5(null), [loading, setLoading] = useState5(null), [fontReady, setFontReady] = useState5(""), [attempt, setAttempt] = useState5(0), [fontTry, setFontTry] = useState5(0);
  const [saving, setSaving] = useState5(false), [saved, setSaved] = useState5(null), [uploads, setUploads] = useState5([]), [touch, setTouch] = useState5(Boolean(coarse?.matches));
  const line = useLine(id), [pointed, setPointed] = useState5(0);
  const clock2 = useMemo5(() => new Clock, []), box = useRef5(null), opener = useRef5(null), body = useRef5(null), stamp = useRef5(""), look = useRef5(() => {}), controls = useRef5(new Map), leaving = useRef5([]), fontFails = useRef5(0), going = useRef5(null);
  const phase = reel?.phase ?? "empty", say = (text, tone, act) => setMessage({ text, tone, act });
  const fail = (what, is) => setFailed((old) => Boolean(old[what]) === is ? old : { ...old, [what]: is });
  const oops = (error) => error instanceof Refused ? refused(error) : say(t(serverBroke(error) ? "serverNote" : "offline"), "bad");
  useEffect5(() => {
    const change = () => setTouch(coarse.matches);
    coarse?.addEventListener("change", change);
    return () => coarse?.removeEventListener("change", change);
  }, []);
  useEffect5(() => {
    asked.heard.add(setId);
    return () => asked.heard.delete(setId);
  }, []);
  useEffect5(() => {
    mounted.current = true;
    return () => {
      mounted.current = false;
    };
  }, []);
  useEffect5(() => () => {
    for (const control of controls.current.values())
      control.state = "leave";
    for (const stop of leaving.current)
      stop();
  }, []);
  const here = useRef5(id), asking = useRef5(0), latest = useRef5({}), mounted = useRef5(true);
  here.current = id;
  const take = useCallback2((answer, ticket) => {
    const far = (next) => setWork((old) => JSON.stringify(old) === JSON.stringify(next) ? old : next);
    if (answer.same) {
      if (answer.work && ticket === asking.current)
        far(answer.work);
      return;
    }
    if (answer.reel && (answer.reel.id !== here.current || ticket && ticket !== asking.current))
      return;
    if (!ticket && answer.reel && answer.reel.id === latest.current.id && answer.reel.rev < latest.current.rev)
      return;
    stamp.current = answer.stamp ?? "";
    if (answer.reel) {
      latest.current = answer.reel;
      setReel(answer.reel);
      far(answer.reel.work);
    }
  }, []);
  const every = BUSY.includes(phase) || agentBusy ? QUICK : SLOW;
  useEffect5(() => {
    let live = true, timer = 0, fails = 0;
    const again = (ms) => {
      clearTimeout(timer);
      if (live)
        timer = setTimeout(ask, ms);
    };
    async function ask() {
      clearTimeout(timer);
      try {
        if (!id) {
          const found = await net.reels();
          if (!live)
            return;
          setList(found);
          const last = ctx.storage.get("reel", "");
          if (found.length)
            return setId(found.some((each) => each.id === last) ? last : found[0].id);
        } else {
          const ticket = ++asking.current, answer = await net.look(id, stamp.current);
          if (!live)
            return;
          take(answer, ticket);
        }
        fails = 0;
        setOffline(false);
        setTrouble("");
        again(every);
      } catch (error) {
        if (!live)
          return;
        if (error instanceof Refused) {
          if (error.code === "not_found") {
            ctx.storage.remove("reel");
            if (asked.reel !== id && latest.current.id !== id)
              return setId(null);
            if (asked.reel === id)
              asked.reel = "";
            clock2.play(false);
            setReel(null);
            setOffline(false);
            return setTrouble("not_found");
          }
          setTrouble(error.code);
          setOffline(false);
        } else if (serverBroke(error)) {
          if (++fails > 1) {
            setOffline(false);
            setTrouble("server");
          }
        } else if (++fails > 1 || notThere(error)) {
          setOffline(true);
          setTrouble(notThere(error) ? "enable" : "");
        }
        again(fails > 1 ? SLOW : QUICK);
      }
    }
    look.current = ask;
    ask();
    return () => {
      live = false;
      clearTimeout(timer);
    };
  }, [id, every, net, take]);
  useEffect5(() => {
    stamp.current = "";
    setTrouble("");
    setFailed({});
    setReel(null);
    select(null);
    setWord("");
    setMessage(null);
    setVideo(null);
    setPointed(0);
    clock2.play(false);
    clock2.seek(0);
    if (id)
      ctx.storage.set("reel", id);
  }, [id]);
  useEffect5(() => news((facts) => {
    if (!facts?.project || facts.project === id)
      return look.current();
    net.reels().then((found) => {
      setList(found);
      const other = found.find((each) => each.id === facts.project);
      if (other && id)
        say(t("otherReel", other.title || t("reel", other.id)), "", { label: t("show"), run: () => setId(other.id) });
    }, () => {});
  }), [id, net, t]);
  useEffect5(() => {
    if ((reel || trouble) && !list)
      net.reels().then(setList, () => {});
  }, [reel?.id, trouble]);
  const wanted = reel?.video, address = wanted ? `${reel.id}/${wanted.file}/${wanted.size}` : "";
  useEffect5(() => {
    if (!address)
      return;
    const stop = new AbortController;
    let again = 0;
    setLoading(0);
    fail("video", false);
    net.video(reel.id, "base", wanted, setLoading, stop.signal).then((blob) => {
      if (stop.signal.aborted)
        return;
      setVideo({ address, url: URL.createObjectURL(blob), blob, pieces: wanted.pieces, shades: wanted.shades, length: wanted.length, footage: wanted.footage });
      setLoading(null);
    }, (error) => {
      if (stop.signal.aborted)
        return;
      setLoading(null);
      if (error instanceof Refused)
        look.current();
      if (serverBroke(error))
        return fail("video", true);
      again = setTimeout(() => setAttempt((count) => count + 1), SLOW);
    });
    return () => {
      clearTimeout(again);
      stop.abort(new Error("another video"));
    };
  }, [address, net, attempt]);
  useEffect5(() => {
    if (video)
      return () => setTimeout(() => URL.revokeObjectURL(video.url), 2000);
  }, [video]);
  const fonts = [...new Set([reel?.stage, reel?.last?.before?.stage].flatMap((stage) => stage ? Object.values(stage.fonts).flat() : []))].join();
  useEffect5(() => {
    if (!fonts)
      return;
    let live = true;
    fail("fonts", false);
    Promise.all(fonts.split(",").map((name) => net.font(id, name, loadFont))).then(() => {
      fontFails.current = 0;
      if (live)
        setFontReady(fonts);
    }, (error) => {
      if (!live)
        return;
      if (!serverBroke(error) || ++fontFails.current < 5)
        return ctx.setTimeout(() => setFontTry((count) => count + 1), SLOW);
      fontFails.current = 0;
      fail("fonts", true);
    });
    return () => {
      live = false;
    };
  }, [id, fonts, fontTry]);
  useEffect5(() => {
    if (reel?.last?.frame != null && mode === "auto" && !clock2.playing)
      clock2.seek(reel.last.frame);
  }, [reel?.id, reel?.last?.rev, mode]);
  useEffect5(() => {
    if (reel && clock2.frame > reel.length)
      clock2.seek(reel.length - 1);
  }, [reel?.length]);
  useEffect5(() => {
    if (reel && selected && !find(reel, selected))
      select(null);
  }, [reel]);
  const refused = (error) => say(t(`refused.${{ no_libraries: 1, conflict: 1, working: 1, other_work: 1, not_that: 1, busy: 1, no_space: 1, bad_file: 1, gone: 1, refused: 1 }[error.code] ? error.code : "other"}`, error.rev), "bad", error.code === "no_libraries" ? { label: t("install"), run: install } : null);
  const act = async (job, kind = "work") => {
    const about = here.current;
    setSaving(kind);
    setMessage(null);
    try {
      asking.current++;
      const answer = await job();
      asking.current++;
      take(answer);
      return answer;
    } catch (error) {
      if (here.current !== about)
        return;
      if (error instanceof Refused)
        refused(error);
      else
        say(t(serverBroke(error) ? "serverEdit" : "lostAnswer"), "bad");
      stamp.current = "";
      look.current();
    } finally {
      setSaving(false);
    }
  };
  const edit = async (change, rev = reel.rev) => {
    clock2.play(false);
    going.current = { reel: reel.id, answer: act(() => net.edit(reel.id, rev, change), change.op === "undo" ? "undo" : "edit") };
    const answer = await going.current.answer;
    if (!answer)
      return;
    if (change.op !== "change_task")
      setSaved(answer.rev);
    if (change.op === "restore" || change.op === "cut")
      select(null);
    const notes = notesOf(t, answer.notes);
    if (notes)
      say(notes);
    return true;
  };
  const beingSaved = saving === "edit" && going.current.reel === id;
  const undo = async () => {
    const last = beingSaved ? await going.current.answer : reel;
    if (last)
      edit({ op: "undo" }, last.rev);
  };
  const closeLost = (lost) => act(() => net.forgetLost(reel.id, lost));
  const make = (what) => act(() => net.make(reel.id, what, reel.rev));
  const install = () => act(async () => {
    const to = here.current;
    return net.make(to, "setup", (await net.look(to)).reel.rev);
  });
  const mark = (frame, text, tell) => {
    lines.set(id, withMark(lines.of(id), `${clock(frame)} ${text}`));
    if (tell || !touch)
      setPointed((count) => count + 1);
  };
  const toChat = async (act) => {
    const about = id, beside = aside ? "" : host.state.focusedStoredSessionId?.get() ?? "";
    if (lines.of(about).sending)
      return "failed";
    lines.set(about, { sending: true });
    setMessage(null);
    let done = "failed";
    try {
      const chat = await net.chat(about) || beside;
      aside?.(about);
      done = await act(chat);
    } catch {} finally {
      lines.set(about, { sending: false });
    }
    const bad = { failed: "notSent", unsure: "notSure" }[done];
    if (bad)
      mounted.current ? say(t(bad), "bad") : host.notify?.({ kind: "error", message: t(bad) });
    return done;
  };
  const openChat = () => toChat(async (chat) => host.composer.focus(await bring(host, chat)));
  const tell = async (text) => {
    const done = await toChat((chat) => send(host, chat, t("toAgent", id, text), { page: Boolean(aside) }));
    if (done === "sent")
      say(t("sent"), "", { label: t("openChat"), run: openChat });
    return done;
  };
  const sendLine = async (text) => {
    const about = id;
    if (await tell(text) === "sent")
      lines.set(about, { text: "", mark: "" });
  };
  const download = async () => {
    const stop = new AbortController;
    leaving.current.push(() => stop.abort(new Error("closed")));
    setSaved({ percent: 0 });
    try {
      const blob = await net.video(reel.id, "final", reel.final, (percent) => setSaved({ percent }), stop.signal);
      const link = document.createElement("a"), url = URL.createObjectURL(blob);
      link.href = url;
      link.download = `${(reel.title || reel.id).replace(/[\\/:*?"<>|…]+/g, " ").trim()}.mp4`;
      link.click();
      setTimeout(() => URL.revokeObjectURL(url), 60000);
    } catch (error) {
      if (!stop.signal.aborted)
        oops(error);
    }
    setSaved(null);
  };
  const change = (key, facts) => setUploads((all) => all.map((each) => each.key === key ? { ...each, ...facts } : each));
  const control = (each, state) => {
    const found = controls.current.get(each.key);
    if (found)
      found.state = state;
    if (state === "drop")
      controls.current.delete(each.key);
    if (state === "drop")
      setUploads((all) => all.filter((other) => other.key !== each.key));
  };
  const onFiles = async (files) => {
    const nothing = files.find((file) => !file.size);
    if (nothing)
      say(t("emptyFile", nothing.name), "bad");
    files = files.filter((file) => file.size);
    if (!files.length)
      return;
    let into = id;
    try {
      if (!into) {
        into = await net.create();
        if (!mounted.current)
          return;
        setId(into);
      }
    } catch (error) {
      return oops(error);
    }
    setTab("files");
    const rows = files.map((file) => ({ reel: into, key: `${into}/${file.name}/${file.size}/${file.lastModified}`, name: file.name, size: file.size, have: 0, state: "go", file, control: { state: "go" } }));
    const fresh = rows.filter((row) => !controls.current.has(row.key));
    for (const row of fresh)
      controls.current.set(row.key, row.control);
    setUploads((all) => [...all.filter((each) => !fresh.some((row) => row.key === each.key)), ...fresh]);
    for (const row of fresh) {
      if (row.control.state === "leave")
        return;
      try {
        const answer = await net.upload(into, row.file, row.control, (facts) => change(row.key, facts));
        if (answer) {
          look.current();
          const number = answer.reel.sources.find((source) => source.id === answer.source).number;
          change(row.key, { state: "done", have: row.size, why: t(answer.new ? "taken" : "known", number) });
        }
      } catch (error) {
        change(row.key, { state: "failed", why: error.code === "damaged" ? t("damaged") : t(`refused.${["no_space", "bad_file", "not_opened", "unreadable", "slow", "server"].includes(error.code) ? error.code : "other"}`) });
      }
      if (controls.current.get(row.key) === row.control)
        controls.current.delete(row.key);
    }
  };
  const open = Boolean(reel?.clips.length) && !offline && !agentBusy && !BUSY.includes(phase), editable = open && !saving;
  const title = reel ? reel.title || t("reel", reel.id) : t("studio");
  const studio = { t, lang, reel, work, phase, net, clock: clock2, video: video?.address.startsWith(`${id}/`) ? video : null, loading, fontReady: Boolean(fonts) && fontReady === fonts, editable, offline, agentBusy, saving, tell, telling: line.sending };
  const turn = (value) => {
    setMode(value);
    ctx.storage.set("mode", value);
    setTab("edit");
  };
  const turnTo = (value) => {
    setTab(value);
    if (value === "brief" || value === "files")
      clock2.play(false);
    if (body.current)
      body.current.scrollTop = 0;
  };
  const [tone, state, alive] = status(t, { reel, work, phase, offline, trouble, agentBusy, list });
  const versions = reel ? t("versions", reel.rev, reel.video ? reel.video.rev : t("noVideo")) : "";
  const note = reel ? noteOf({ t, lang, reel, work, phase, offline, make, install, saving: saving || agentBusy, retry: () => {
    stamp.current = "";
    look.current();
  }, ask: (text) => mark(clock2.frame, text, true) }) : null;
  const manual = mode === "manual" && tab === "edit";
  let content;
  if (trouble === "enable" || !reel && offline)
    content = /* @__PURE__ */ jsx7(Trouble, {
      t,
      text: t(trouble === "enable" ? "enable" : "offlineNote"),
      head: t("offline"),
      act: { label: t("again"), run: () => look.current() }
    });
  else if (trouble === "not_found")
    content = /* @__PURE__ */ jsx7(Trouble, {
      t,
      text: t("goneText"),
      head: t("errors.not_found"),
      act: { label: t("toOthers"), run: () => setId(null) }
    });
  else if (trouble && !reel)
    content = /* @__PURE__ */ jsx7(Trouble, {
      t,
      head: errorOf(t, trouble),
      text: t({ unknown_schema: "newerText", server: "serverNote" }[trouble] ?? "brokenText"),
      act: { label: t("again"), run: () => look.current() }
    });
  else if (!id && !list)
    content = /* @__PURE__ */ jsx7("p", {
      className: "hint",
      children: t("loading")
    });
  else if (!id || reel && phase === "empty" && tab !== "files")
    content = /* @__PURE__ */ jsxs7("div", {
      className: "empty",
      children: [
        /* @__PURE__ */ jsx7("h2", {
          children: t("emptyTitle")
        }),
        /* @__PURE__ */ jsx7("p", {
          children: t("emptyText")
        }),
        /* @__PURE__ */ jsx7(Drop, {
          t,
          onFiles,
          first: true
        }),
        /* @__PURE__ */ jsx7("p", {
          className: "small",
          children: t("emptyPrivacy")
        })
      ]
    });
  else if (!reel)
    content = /* @__PURE__ */ jsx7("p", {
      className: "hint",
      children: t("loading")
    });
  else if (!reel.sources.length && phase === "error" && tab === "edit")
    content = /* @__PURE__ */ jsxs7("div", {
      className: "wrap",
      children: [
        note,
        /* @__PURE__ */ jsx7(Drop, {
          t,
          onFiles,
          first: true
        }),
        /* @__PURE__ */ jsx7("p", {
          className: "hint",
          children: t(work.kind === "fetch" ? "linkNext" : "noLibrariesNext")
        })
      ]
    });
  else if (tab === "text")
    content = /* @__PURE__ */ jsx7(TextTab, {
      studio,
      edit,
      word,
      setWord,
      onCut: (cut) => {
        turn("manual");
        select(cut);
        clock2.seek(find(reel, cut).start);
      }
    });
  else if (tab === "brief")
    content = /* @__PURE__ */ jsx7(BriefTab, {
      studio,
      edit
    });
  else if (tab === "files")
    content = /* @__PURE__ */ jsx7(FilesTab, {
      studio,
      uploads: uploads.filter((each) => each.reel === reel.id),
      control,
      onFiles,
      install,
      closeLost
    });
  else if (mode === "manual")
    content = /* @__PURE__ */ jsx7(Manual, {
      studio,
      note,
      selected,
      select,
      zoom,
      setZoom,
      edit,
      mark,
      dirty: saved === reel.rev || staleBy(reel) === "edits",
      goText: (clip) => {
        const word = clip.words.find((each) => each.text.trim()), key = `${clip.clip}/${word.id}`;
        setTab("text");
        setWord(key);
        clock2.seek(word.start);
        requestAnimationFrame(() => box.current?.querySelector(`[data-word="${key}"]`)?.scrollIntoView({ block: "center" }));
      }
    });
  else
    content = /* @__PURE__ */ jsx7(Auto, {
      studio,
      note,
      toBrief: () => turnTo("brief"),
      onPick: (shot) => {
        select(shot.id);
        mark(shot.start, `${nameOf(t, find(reel, shot.id))}: `);
      }
    });
  const working = phase === "fetch" || phase === "transcribe" || phase === "work";
  const foot = !reel || phase === "empty" ? null : working || phase === "setup" || phase === "render" ? /* @__PURE__ */ jsx7("button", {
    className: "btn grow",
    disabled: offline || saving,
    onClick: () => act(() => net.stop(reel.id, work?.launch)),
    children: t(phase === "render" ? "cancel" : "stop")
  }) : !reel.clips.length ? null : /* @__PURE__ */ jsxs7(Fragment6, {
    children: [
      tab !== "brief" && /* @__PURE__ */ jsx7("button", {
        className: "btn",
        "data-act": "undo",
        disabled: !(beingSaved ? open : editable && reel.can_undo),
        onClick: undo,
        children: t(phase === "final" ? "undoEdit" : "undo")
      }),
      phase === "final" ? /* @__PURE__ */ jsx7("button", {
        className: "btn pri",
        "data-act": "download",
        disabled: offline || Boolean(saved?.percent != null),
        onClick: download,
        children: saved?.percent != null ? t("downloading", saved.percent) : t("download")
      }) : !reel.video ? /* @__PURE__ */ jsx7("button", {
        className: "btn pri",
        "data-act": "draft",
        disabled: !editable,
        onClick: () => make("draft"),
        children: t("makeDraft")
      }) : /* @__PURE__ */ jsx7("button", {
        className: "btn pri",
        "data-act": "final",
        disabled: !editable,
        onClick: () => make("final"),
        children: t("makeFinal")
      })
    ]
  });
  const tabs = [["edit", t(mode === "auto" ? "tabEdit" : "tabTracks")], ["text", t("tabText")], ["brief", t("tabBrief"), reel?.brief.tasks.length ? scoreOf(reel.brief.tasks).join("/") : ""], ["files", t("tabFiles"), reel ? String(reel.sources.length) : ""]];
  const arrows = (event) => {
    const step = { ArrowLeft: -1, ArrowRight: 1 }[event.key];
    if (!step)
      return;
    event.preventDefault();
    const at = tabs.findIndex((each) => each[0] === tab), next = tabs[(at + step + tabs.length) % tabs.length][0];
    turnTo(next);
    event.currentTarget.querySelector(`[data-tab="${next}"]`)?.focus();
  };
  const close = () => {
    setMenu(false);
    opener.current?.focus();
  };
  const walk = (event) => {
    const step = { ArrowUp: -1, ArrowDown: 1 }[event.key];
    if (event.key === "Tab")
      setMenu(false);
    if (!step)
      return;
    event.preventDefault();
    const rows = [...event.currentTarget.children];
    rows[(rows.indexOf(document.activeElement) + step + rows.length) % rows.length].focus();
  };
  const escape = (event) => {
    if (event.key === "Escape") {
      if (menu)
        return close();
      select(null);
      setWord("");
    }
  };
  return /* @__PURE__ */ jsx7("section", {
    className: "reel-studio",
    lang,
    "data-cyrillic": lang === "ru" || /[а-яё]/i.test(title + (reel?.brief.text ?? "")) || undefined,
    "data-touch": touch || undefined,
    "data-phase": phase,
    "aria-label": t("studio"),
    ref: box,
    onKeyDown: escape,
    children: /* @__PURE__ */ jsxs7("div", {
      className: "studio",
      children: [
        /* @__PURE__ */ jsxs7("header", {
          className: "st-head",
          children: [
            /* @__PURE__ */ jsxs7("button", {
              className: "st-title",
              onClick: () => {
                setMenu(!menu);
                net.reels().then(setList, () => {});
              },
              disabled: !list?.length && !reel,
              "aria-expanded": Boolean(menu && list),
              ref: opener,
              "aria-haspopup": "menu",
              "aria-label": reel ? t("otherReels", title) : title,
              children: [
                /* @__PURE__ */ jsx7("b", {
                  children: title
                }),
                reel && /* @__PURE__ */ jsx7(Icon, {
                  name: "down"
                })
              ]
            }),
            reel && /* @__PURE__ */ jsx7("div", {
              className: "seg",
              role: "group",
              "aria-label": t("who"),
              children: ["auto", "manual"].map((value) => /* @__PURE__ */ jsx7("button", {
                "data-mode": value,
                onClick: () => turn(value),
                "aria-pressed": mode === value,
                children: t(value)
              }, value))
            })
          ]
        }),
        (reel || offline) && /* @__PURE__ */ jsxs7("div", {
          className: "st-status",
          style: { "--c": tone },
          "data-live": alive || undefined,
          children: [
            /* @__PURE__ */ jsx7("span", {
              className: "dot"
            }),
            /* @__PURE__ */ jsx7("span", {
              role: "status",
              children: state
            }),
            /* @__PURE__ */ jsx7("span", {
              className: "mono",
              children: versions
            })
          ]
        }),
        reel && /* @__PURE__ */ jsx7("nav", {
          className: "tabs",
          role: "tablist",
          onKeyDown: arrows,
          children: tabs.map(([name, label, count]) => /* @__PURE__ */ jsxs7("button", {
            role: "tab",
            "data-tab": name,
            "aria-selected": tab === name,
            tabIndex: tab === name ? 0 : -1,
            onClick: () => turnTo(name),
            children: [
              label,
              count && /* @__PURE__ */ jsx7("span", {
                className: "n",
                children: count
              })
            ]
          }, name))
        }),
        message && /* @__PURE__ */ jsxs7("div", {
          className: "say",
          role: "alert",
          "data-tone": message.tone,
          children: [
            /* @__PURE__ */ jsx7("span", {
              children: message.text
            }),
            message.act && /* @__PURE__ */ jsx7("button", {
              className: "link",
              onClick: () => {
                message.act.run();
                setMessage(null);
              },
              children: message.act.label
            }),
            /* @__PURE__ */ jsx7("button", {
              className: "play",
              onClick: () => setMessage(null),
              "aria-label": t("close"),
              children: /* @__PURE__ */ jsx7(Icon, {
                name: "x"
              })
            })
          ]
        }),
        reel?.lost?.length > 0 && reel.sources.length > 0 && tab === "edit" && /* @__PURE__ */ jsxs7("div", {
          className: "say",
          role: "status",
          "data-tone": "bad",
          "data-lost": "",
          children: [
            /* @__PURE__ */ jsx7("span", {
              children: t("linksLost", reel.lost.length)
            }),
            /* @__PURE__ */ jsx7("button", {
              className: "link",
              onClick: () => turnTo("files"),
              children: t("show")
            })
          ]
        }),
        [["video", setAttempt], ["fonts", setFontTry]].map(([what, retry]) => reel && failed[what] && /* @__PURE__ */ jsxs7("div", {
          className: "say",
          role: "alert",
          "data-tone": "bad",
          "data-failed": what,
          children: [
            /* @__PURE__ */ jsx7("span", {
              children: t(`${what}Failed`)
            }),
            /* @__PURE__ */ jsx7("button", {
              className: "link",
              onClick: () => retry((count) => count + 1),
              children: t("again")
            })
          ]
        }, what)),
        /* @__PURE__ */ jsx7("div", {
          className: "st-body",
          ref: body,
          "data-tab": tab,
          children: content
        }),
        reel?.clips.length > 0 && !working && phase !== "setup" && !manual && (tab === "edit" || tab === "text") && /* @__PURE__ */ jsxs7("div", {
          className: "trans",
          children: [
            /* @__PURE__ */ jsx7(Transport, {
              studio
            }),
            /* @__PURE__ */ jsx7(Strip, {
              studio
            })
          ]
        }),
        reel && phase !== "empty" && /* @__PURE__ */ jsx7(Line, {
          t,
          line,
          onText: (text) => lines.set(id, { text }),
          onSend: sendLine,
          onChat: openChat,
          offline,
          touch,
          focus: pointed
        }),
        foot && /* @__PURE__ */ jsx7("footer", {
          className: "st-foot",
          children: foot
        }),
        menu && list && /* @__PURE__ */ jsxs7(Fragment6, {
          children: [
            /* @__PURE__ */ jsx7("div", {
              className: "veil",
              onClick: close
            }),
            /* @__PURE__ */ jsx7("div", {
              className: "menu",
              role: "menu",
              ref: (into) => {
                if (into && !into.contains(document.activeElement))
                  (into.querySelector("[aria-current]") ?? into.firstChild)?.focus();
              },
              onKeyDown: walk,
              children: list.map((each) => /* @__PURE__ */ jsxs7("button", {
                role: "menuitem",
                "aria-current": each.id === id || undefined,
                onClick: () => {
                  setId(each.id);
                  close();
                },
                children: [
                  /* @__PURE__ */ jsx7("span", {
                    className: "cut",
                    children: each.title || t("reel", each.id)
                  }),
                  /* @__PURE__ */ jsx7("span", {
                    className: "mono",
                    children: t(`phases.${each.phase}`)
                  })
                ]
              }, each.id))
            })
          ]
        })
      ]
    })
  });
}
var errorOf = (t, code) => {
  const own = t(`errors.${code}`);
  return own === `errors.${code}` ? t("error") : own;
};
var reasonOf = (t, work) => work.kind === "fetch" ? linkSaid(t, work.code) : "";
var headOf = (t, work) => work.kind === "fetch" ? t("linkFailed") : errorOf(t, work.code);
function status(t, { reel, work, phase, offline, trouble, agentBusy, list }) {
  const blue = "var(--portal-text-brand)", green = "var(--portal-status-online)", amber = "var(--portal-status-attention)", red = "var(--portal-text-danger)", grey = "var(--portal-text-quaternary)";
  if (offline)
    return [grey, t("offline")];
  if (trouble)
    return [red, errorOf(t, trouble)];
  if (!reel)
    return [grey, list ? t("empty") : t("loading")];
  if (phase === "render")
    return [blue, t(work.kind === "final" ? "renderFinal" : "renderDraft"), true];
  if (phase === "setup" || phase === "fetch" || phase === "transcribe" || phase === "work")
    return [blue, t(phase), true];
  if (agentBusy)
    return [blue, t("thinking"), true];
  if (phase === "empty")
    return [grey, t("noFiles")];
  if (phase === "waiting")
    return [grey, t(reel.clips.length ? "assembled" : "waiting")];
  return [{ draft: green, final: green, stale: amber, error: red }[phase] ?? grey, t(staleBy(reel) === "font" ? "newFont" : phase)];
}
function noteOf({ t, lang, reel, work, phase, offline, make, install, saving, retry, ask }) {
  if (offline)
    return /* @__PURE__ */ jsxs7("div", {
      className: "note",
      role: "alert",
      children: [
        /* @__PURE__ */ jsx7("b", {
          children: t("offline")
        }),
        /* @__PURE__ */ jsx7("span", {
          className: "dim",
          children: t("offlineNote")
        }),
        /* @__PURE__ */ jsx7("div", {
          className: "row",
          children: /* @__PURE__ */ jsx7("button", {
            className: "btn sm",
            onClick: retry,
            children: t("reconnect")
          })
        })
      ]
    });
  if (phase === "render")
    return /* @__PURE__ */ jsxs7("div", {
      className: "note",
      role: "status",
      children: [
        /* @__PURE__ */ jsxs7("b", {
          children: [
            t(work.kind === "final" ? "renderFinal" : "renderDraft"),
            ": ",
            t("percent", work.percent ?? 0)
          ]
        }),
        /* @__PURE__ */ jsx7(Bar, {
          value: work.percent ?? 0
        }),
        /* @__PURE__ */ jsx7("span", {
          className: "dim",
          children: t("renderNote")
        })
      ]
    });
  if (phase === "final")
    return /* @__PURE__ */ jsxs7("div", {
      className: "note",
      role: "status",
      children: [
        /* @__PURE__ */ jsx7("b", {
          children: t("final")
        }),
        /* @__PURE__ */ jsx7("span", {
          className: "mono",
          children: t("finalSize", t("seconds", Math.round(reel.length / 30)), t("mb", megabytes(reel.final.size, lang)))
        }),
        /* @__PURE__ */ jsx7("span", {
          className: "dim",
          children: t("finalNote")
        })
      ]
    });
  if (phase === "error")
    return /* @__PURE__ */ jsxs7("div", {
      className: "note",
      "data-tone": "bad",
      role: "alert",
      children: [
        /* @__PURE__ */ jsx7("b", {
          children: headOf(t, work)
        }),
        work.kind === "setup" && /* @__PURE__ */ jsx7("span", {
          children: t("refused.no_libraries")
        }),
        work.code === "little_memory" ? /* @__PURE__ */ jsx7("span", {
          children: t("littleMemory")
        }) : reasonOf(t, work) ? /* @__PURE__ */ jsx7("span", {
          children: reasonOf(t, work)
        }) : work.error && /* @__PURE__ */ jsx7("span", {
          className: "why",
          lang: "en",
          children: work.error
        }),
        /* @__PURE__ */ jsxs7("div", {
          className: "row",
          children: [
            work.kind === "setup" && /* @__PURE__ */ jsx7("button", {
              className: "btn sm",
              "data-act": "install",
              disabled: saving,
              onClick: install,
              children: t("install")
            }),
            ["draft", "final"].includes(work.kind) && /* @__PURE__ */ jsx7("button", {
              className: "btn sm",
              "data-act": "retry",
              disabled: saving,
              onClick: () => make(work.kind),
              children: t("again")
            }),
            /* @__PURE__ */ jsx7("button", {
              className: "link",
              onClick: () => ask(`${headOf(t, work)}. `),
              children: t("askAgent")
            })
          ]
        })
      ]
    });
  if (phase === "stale")
    return /* @__PURE__ */ jsxs7("div", {
      className: "note",
      role: "status",
      children: [
        /* @__PURE__ */ jsx7("span", {
          children: t(staleBy(reel) === "font" ? "newFontNote" : "staleNote")
        }),
        /* @__PURE__ */ jsx7("div", {
          className: "row",
          children: /* @__PURE__ */ jsx7("button", {
            className: "btn sm",
            "data-act": "update",
            disabled: saving,
            onClick: () => make("draft"),
            children: t("update")
          })
        })
      ]
    });
  if (phase === "waiting" && reel.clips.length)
    return /* @__PURE__ */ jsx7("div", {
      className: "note",
      role: "status",
      children: /* @__PURE__ */ jsx7("span", {
        children: t("assembledText")
      })
    });
  return null;
}
var Trouble = ({ head, text, act }) => /* @__PURE__ */ jsxs7("div", {
  className: "empty",
  role: "alert",
  children: [
    /* @__PURE__ */ jsx7("h2", {
      children: head
    }),
    /* @__PURE__ */ jsx7("p", {
      children: text
    }),
    /* @__PURE__ */ jsx7("button", {
      className: "btn",
      onClick: act.run,
      children: act.label
    })
  ]
});

// studio/card.jsx
import { jsx as jsx8, jsxs as jsxs8 } from "react/jsx-runtime";
var facts = (result) => {
  try {
    return (typeof result === "string" ? JSON.parse(result) : result) ?? {};
  } catch {
    return {};
  }
};
function Card({ file, result, fallback, open }) {
  const t = usePluginI18n2(ID), [src, setSrc] = useState6(null);
  useEffect6(() => {
    let live = true;
    file.resolveUrl().then((url) => live && setSrc(url), () => live && setSrc(""));
    return () => {
      live = false;
    };
  }, [file.path]);
  const { project, rev, work } = facts(result);
  if (file.kind !== "video" || src === "" || !project)
    return fallback;
  return /* @__PURE__ */ jsx8("div", {
    className: "reel-studio reel-card",
    children: /* @__PURE__ */ jsxs8("div", {
      className: "rcard",
      children: [
        src ? /* @__PURE__ */ jsx8("video", {
          src,
          controls: true,
          playsInline: true,
          preload: "metadata"
        }) : /* @__PURE__ */ jsx8("div", {
          className: "ghost"
        }),
        /* @__PURE__ */ jsxs8("div", {
          className: "rc-b",
          children: [
            /* @__PURE__ */ jsx8("b", {
              children: t(work?.kind === "final" ? "final" : "draftReel")
            }),
            (work?.rev ?? rev) != null && /* @__PURE__ */ jsx8("span", {
              className: "mono",
              children: t("version", work?.rev ?? rev)
            }),
            /* @__PURE__ */ jsx8("div", {
              className: "rc-a",
              children: /* @__PURE__ */ jsx8("button", {
                className: "btn pri",
                onClick: () => open(project),
                children: t("open")
              })
            })
          ]
        })
      ]
    })
  });
}

// studio/strings.js
var STRINGS = {
  en: {
    studio: "Reel Studio",
    reel: (id) => `Reel ${id}`,
    otherReels: (name) => `${name}, other reels`,
    who: "Who edits",
    auto: "Auto",
    manual: "By hand",
    tabEdit: "Progress",
    tabTracks: "Tracks",
    tabText: "Captions",
    tabBrief: "Instruction",
    tabFiles: "Files",
    versions: (project, video) => `project ${project} · video ${video}`,
    noVideo: "–",
    version: (rev) => `version ${rev}`,
    open: "Open in the Studio",
    draftReel: "Draft",
    empty: "No reels yet",
    noFiles: "Waiting for files",
    waiting: "Waiting for the instruction",
    assembled: "Cut chosen, no draft yet",
    fetch: "Downloading by the link",
    transcribe: "Listening to the speech",
    work: "The agent is editing",
    thinking: "The agent is working",
    draft: "Draft is ready",
    stale: "Edits newer than the video",
    newFont: "The draft is without the new font",
    renderFinal: "Making the final",
    renderDraft: "Updating the draft",
    final: "Final is ready",
    error: "The work has stopped",
    offline: "No connection to the agent",
    loading: "Opening…",
    emptyTitle: "Send videos, get a reel",
    emptyText: "Several videos, photos and a few words on how to edit. Frames appear here as soon as the work starts.",
    emptyPrivacy: "The transcript and the frames shown are read by the model you connected to Hermes.",
    waitingTitle: "The files are here",
    waitingText: "Write in the chat what the reel should be: what goes first, what to cut, how long.",
    assembledText: "The agent has chosen the clips. The draft shows them with captions and sound.",
    makeDraft: "Make the draft",
    renderNote: "You can close the Studio, the work goes on.",
    finalNote: "If you change something, the final has to be made again.",
    finalSize: (length, size) => `1080×1920 · ${length} · ${size}`,
    staleNote: "Captions, titles and the order of clips are already new. Inserts, camera and sound change after an update. A new colour shows on a pause, and in motion after an update.",
    newFontNote: "The font is here. The draft was made before it: update it, and every letter will be there.",
    update: "Update the draft",
    offlineNote: "Showing the last thing that came. If something was being made, it goes on at the agent. Connecting again…",
    reconnect: "Connect now",
    enable: "Turn the plugin on for this agent, then open the Studio again.",
    again: "Try again",
    askAgent: "Ask the agent",
    errors: { not_found: "This reel has been deleted", server: "An error on the agent’s side", no_model: "A speech model is needed", not_yet: "This version cannot draw that yet", bad_file: "The file cannot be read", broken: "The project cannot be read", unknown_schema: "Hermes has to be restarted", no_libraries: "The media libraries are not here yet", little_memory: "Too little free memory" },
    setup: "Installing the libraries",
    setupTitle: "Getting ready to work with video",
    setupLibraries: "Media libraries, about 450 MB.",
    setupModel: "The model that turns Russian and English speech into words, 40 MB, and one that finds faces, 0.2 MB. Another language needs a larger one: the agent asks about it when it meets one.",
    setupFont: "Noto Sans, a font for the characters that the reel has and Inter lacks.",
    setupNote: "This happens once. You can close the Studio.",
    install: "Install",
    newerText: "The plugin was updated, and Hermes still runs the old one. The reel is whole.",
    brokenText: "Its versions are kept. Ask the agent to recover the reel.",
    phases: { empty: "waits for files", setup: "in work", fetch: "in work", waiting: "waits", transcribe: "in work", work: "in work", render: "in work", draft: "draft", stale: "draft", final: "final", error: "stopped", broken: "damaged", newer: "restart Hermes" },
    stepOf: (n, of) => `step ${n} of ${of}`,
    steps: { ...["Files taken", "Speech to text", "Choosing the cut", "Drawing the picture", "Sound", "Draft"] },
    now: { ...["Taking the files", "Listening to the speech", "Choosing what stays", "Drawing the picture", "Levelling the sound", "Finishing the draft"] },
    firstFrames: "The first frames appear when the speech is read.",
    fresh: "new",
    seconds: (n) => `${n} s`,
    percent: (n) => `${n} %`,
    before: "before",
    after: "after",
    frames: "Frames",
    totals: (length, cut) => `${length} s, cut out ${cut} s`,
    yourInstruction: "Your instruction",
    doneOf: (a, b) => `${a} of ${b}`,
    unclear: (n) => `not understood: ${n}`,
    points: "Tasks",
    moreDone: (n) => `Closed: ${n} more`,
    hideDone: "Hide what is closed",
    history: "Versions",
    byAgent: "agent",
    byPerson: "you",
    play: "Play",
    pause: "Pause",
    position: "Place in the reel",
    goTo: (time) => `Go to ${time}`,
    videoLoading: (n) => `Video ${n} %`,
    findings: "Look before you show it",
    cover: "Cover",
    coverNote: "A separate picture for the feed.",
    downloadCover: "Download the cover",
    littleMemory: "There is too little free memory for the speech model. Close other programs, a browser first, or ask the agent what else can be done.",
    found: {
      number: (what) => `The number ${what} is on the screen, and neither the speech nor the instruction says it.`,
      twice: (what) => `“${what}” is said twice in a row where two clips meet.`,
      too_short: () => "The text leaves before it can be read.",
      on_face: () => "A text lies on a face.",
      under_buttons: () => "A text goes under the buttons of the app.",
      pale: () => "The text is hard to read: its colour is too close to the plate.",
      no_letter: (what) => `The font has no ${what}: these letters look different.`,
      other_writing: (what) => `The font has no ${what}: they are drawn with whatever font that machine has. A fitting one can be downloaded, ask in the chat.`,
      no_face: () => "No face was found, the camera moves to the middle.",
      no_sound: () => "The sound was asked for here, and the film has none.",
      people: (what) => `${what} people in the picture: the camera keeps all of them.`,
      one_of_two: () => "Two people do not fit into the picture together: the larger one is shown. Tell the agent who speaks where.",
      no_face_model: () => "Faces were not looked for: check that no title covers one.",
      forbidden: (what) => `“${what}”: the brand does not say this.`,
      brand: () => "The brand cannot be read, the reel is drawn without it.",
      music_again: () => "The music is shorter than the reel and begins anew.",
      music_late: () => "The music begins after the end of the reel.",
      dark: () => "The picture is dark. If it is not meant so, make it brighter under Colour.",
      yellow: () => "The picture is very yellow. If it is not meant so, make it colder under Colour.",
      green: () => "The picture is green. Move the tint to pink under Colour.",
      pink: () => "The picture is pink. Move the tint to green under Colour.",
      no_light: () => "The colour of this film could not be measured, so Auto does nothing there. The knobs work.",
      auto_nothing: () => "Auto has found nothing to correct. It leaves a blue light alone: add warmth by the slider."
    },
    noChanges: "First version",
    stop: "Stop",
    cancel: "Cancel",
    undo: "Undo",
    undoEdit: "Undo the edit",
    makeFinal: "Make the final",
    download: "Download the reel",
    downloading: (n) => `Downloading ${n} %`,
    tracks: { clips: "Clips", scenes: "Titles", inserts: "Inserts", text: "Captions", voice: "Sound", music: "Music" },
    clip: (n) => `Clip ${n}`,
    insert: (n) => `Insert ${n}`,
    card: "Final card",
    scenes: { hook: "Hook", cta: "Card", title: "Title" },
    scene: "Title",
    music: "Music",
    cutPiece: (n) => `Cut out ${n} s`,
    pausePiece: (n) => `Pause ${n} s`,
    move: "Edit it yourself",
    moveText: "Drag clips and inserts along the tracks. Press one to trim or cut it. A dotted line with a point: something was cut here and can be returned.",
    lookOnly: "View only",
    lockedWork: "While work goes on, the tracks only show the reel.",
    lockedOffline: "Without the agent you can look, but not edit.",
    lockedEmpty: "The tracks fill when the agent has chosen the clips.",
    begin: "Beginning",
    end: "End",
    startLater: "Start later",
    startEarlier: "Start earlier",
    endEarlier: "End earlier",
    endLater: "End later",
    earlier: "Move earlier",
    later: "Move later",
    colour: "Colour",
    colourAll: "Colour of the whole reel",
    colourAsFilmed: "As filmed",
    colourAsReel: "As the whole reel",
    tones: { auto: "Auto", warmth: "Warmth", tint: "Tint, green to pink", saturation: "Saturation", brightness: "Brightness", contrast: "Contrast" },
    cut: "Cut out",
    restore: "Return",
    level: "Level",
    db: (n) => `${n} dB`,
    holds: (said) => `Holds on to the words “${said}”`,
    holdsFrames: "Holds on to a silent shot",
    afterReel: "after the last clip",
    write: "Write to the agent",
    smaller: "Smaller",
    larger: "Larger",
    lastOne: "The only clip cannot be cut out.",
    hintAfter: (name, said) => `${name}: after “${said}”`,
    hintFirst: (name) => `${name}: to the beginning`,
    hintLength: (name, n) => `${name}: ${n} s`,
    hintWord: (name, said) => `${name}: on the word “${said}”`,
    hintTime: (name, time) => `${name}: from ${time}`,
    fileNumber: (n) => `file ${n}`,
    comesIn: (time) => `from ${time}`,
    noMusic: "Take out",
    why: { retake: "first take", pause: "pause", words: "spare words" },
    saving: "Saving…",
    did: {
      cut: (said) => said ? `Cut out “${said}”` : "A clip cut out",
      restore: (said) => said ? `Returned “${said}”` : "A clip returned",
      join: () => "A pause returned",
      tighten: () => "Pauses shortened",
      move: () => "A clip moved",
      trim: () => "An edge trimmed",
      look: () => "Camera or look of a clip changed",
      add_clip: () => "A clip added",
      caption: (said) => `Captions: “${said}”`,
      add_scene: (said) => `Title added: “${said}”`,
      change_scene: (said) => `Title changed: “${said}”`,
      remove_scene: () => "Title removed",
      add_insert: () => "Insert added",
      change_insert: () => "Insert changed",
      remove_insert: () => "Insert removed",
      set: () => "Settings of the reel changed",
      undo: (said) => `Undone, as in version ${said}`
    },
    captionsHidden: "Captions hidden",
    captionsHeard: "Captions as they were heard again",
    musicFrom: (time) => `Music from ${time}`,
    musicAdded: "Music added",
    musicGone: "Music taken out",
    coverChanged: "Cover changed",
    colourOfReel: "Colour of the reel changed",
    colourOfOne: "Colour of one piece changed",
    colourGone: "Colour of the reel as filmed",
    markOn: "The spoken word is marked",
    markOff: "The spoken word is not marked",
    accentOn: "Accent in the hook is on",
    accentOff: "Accent in the hook is off",
    namesOwn: "Names are written as their owners write them",
    namesRussian: "Names are written in Russian letters",
    namesHeard: "Names are written as they were heard",
    brandChanged: "Look of the reel changed",
    musicLevel: (n) => `Music: ${n} dB`,
    notes: {
      left: () => "What stood on this place left the reel with it and returns with it.",
      returned: () => "What stood on this place is in the reel again.",
      shorter: () => "What stands on this phrase got shorter.",
      longer: () => "What stands on this phrase got longer.",
      word_clipped: (said) => `The edge cuts into the words “${said}”.`,
      word_let_in: (said) => `The edge lets in other words: “${said}”.`,
      caption_lost: () => "A caption fix was removed: its words are on both sides of the cut.",
      also_in: () => "The same words are still said in another place.",
      empty: () => "The reel is empty now.",
      own_color: () => "Clips and inserts with a colour of their own keep it."
    },
    refused: {
      not_opened: () => "The file came whole but does not open: it is damaged, or there is no picture and no sound in it. Check whether it plays on your computer.",
      conflict: (rev) => `The reel has changed meanwhile, here is version ${rev}. Your edit was not made: repeat it if it still makes sense.`,
      working: () => "Work on the reel is going on, the edit was not made.",
      other_work: () => "Other work on this reel has just begun. Press once more when it is over.",
      not_that: () => "That work has just ended, and another one has begun. Press once more to stop that one too.",
      busy: () => "The reel is being saved by someone else, try once more.",
      no_libraries: () => "Video needs its libraries, about 450 MB from pypi.org, and two models: one turns Russian and English speech into words, 40 MB from raw.githubusercontent.com, the other finds faces, 0.2 MB from media.githubusercontent.com. All once.",
      no_space: () => "There is not enough free space where the agent works.",
      slow: () => "The file has come whole, but the agent’s machine had no time to take it in. Choose it again later: it will not be sent anew.",
      server: () => "An error happened on the agent’s side. What was sent is kept: choose the file again, and it goes on from there.",
      unreadable: () => "The file cannot be read from the disk any more. Choose it again.",
      bad_file: () => "This file does not fit: a video, a photo or music is needed.",
      gone: () => "The file is no longer there, opening the new one.",
      refused: () => "The edit cannot be made there. The reel is as it was.",
      other: () => "It did not work. The reel is as it was."
    },
    linksLost: (n) => `Files that did not download by their links: ${n}.`,
    linkFailed: "The file did not download",
    linkNext: "Send another link in the chat, or add the file here.",
    noLibrariesNext: "Files can be added right away: they wait for the libraries.",
    emptyFile: (name) => `The file “${name}” is empty, there is nothing in it. Choose another copy.`,
    links: {
      missing: "There is nothing under this link: the file was deleted or the access was closed.",
      private: "The disk does not give this file. Open the access for everybody who has the link.",
      folder: "The link leads to a folder. Share the file itself.",
      address: "The plugin cannot use this address.",
      page: "The disk gives a web page instead of the file. Try another disk.",
      quota: "The disk has given this file too often and lets nobody have it for now. Upload another copy or use another disk.",
      too_big: "The file is too large to take by a link.",
      no_space: "There is not enough space on the disk where the agent works.",
      size: "The file came damaged or not whole.",
      bad_file: "What is under the link does not open as a video, a photo or music.",
      stale: "The disk has cut the download off, and its address is no longer valid.",
      lost: "The connection with the disk keeps breaking. What has come is kept."
    },
    stumbled: "The agent’s side broke over a piece of the file. It is tried again.",
    serverNote: "The agent is there, but an error happened on its side. If it does not pass, restart Hermes.",
    serverEdit: "The agent is there, but an error happened on its side. Look on the screen whether the edit was made.",
    videoFailed: "The video did not load: an error happened on the agent’s side.",
    fontsFailed: "The fonts did not load: an error happened on the agent’s side. Captions and titles are not drawn.",
    goneText: "It was deleted together with its copies of the files. Your own files are safe.",
    toOthers: "Show the other reels",
    lostAnswer: "The connection broke during the edit. Check on the screen whether it was made.",
    otherReel: (name) => `The agent is working on another reel: ${name}`,
    show: "Show",
    close: "Close",
    notSent: "The chat did not open, and nothing was sent. Try once more.",
    notSure: "It may not have reached the chat. Look there before you send it again.",
    sending: "Sending…",
    sent: "Sent. The agent answers in the chat.",
    whatToFix: "What to change?",
    send: "Send",
    chat: "Chat",
    openChat: "Open the chat",
    toAgent: (id, text) => `Reel ${id}: ${text}`,
    busyAgent: "The agent is answering in the chat, the tracks are closed meanwhile.",
    readFirst: "Read it before the final.",
    noCaptions: "This reel is made without captions. Here is what is said in it.",
    listenLater: "The sound of this place comes with a new draft.",
    readDone: "The final has these captions.",
    doubts: (n) => `Underlined are the words to check first: ${n}. There may be mistakes in others too.`,
    noDoubts: "No word is marked, and there may still be mistakes: check names and numbers.",
    nextDoubt: "Show the next one",
    hideCuts: "Hide what was cut",
    showCuts: "Show what was cut",
    maybeName: (name, n) => `Is this the name ${name}?${n > 1 ? ` The answer is for all ${n} places.` : ""}`,
    isName: (name) => `Yes, ${name}`,
    isWord: "No, an ordinary word",
    namesAsked: "Words that may be names are asked about again",
    nameMeant: (name) => `Settled: this is the name ${name}`,
    nameOrdinary: (name) => `Settled: an ordinary word and not ${name}`,
    unsure: "This may be another word. Listen to it.",
    otherwise: (said) => `Instead of “${said.heard}” a second model heard “${said.other}”. Listen who is right.`,
    takeOther: "Take the second one",
    listen: "Listen",
    onScreen: "On the screen",
    save: "Save",
    hideWord: "Hide",
    noWords: "no words",
    hiddenHere: "captions hidden",
    showAgain: "Show them again",
    textLater: "The text appears when the speech is read.",
    heardAs: (said) => `Heard: “${said}”.`,
    asHeard: "As it was heard",
    noBrief: "There is no instruction yet. Write in the chat what the reel should be.",
    notUnderstood: "It is not a part of any task. Write below what is meant.",
    checkYourself: "Code cannot check this, look yourself.",
    recheck: "The reel has changed since, and the agent has not checked it again.",
    todo: "Not done yet.",
    unmarked: "The agent has not marked whether it is done.",
    notNeeded: "Not needed.",
    youSaid: "Marked by you.",
    finish: "Finish",
    pointDone: "Done",
    pointSkip: "Not needed",
    pointBack: "Open again",
    finishAll: "Finish everything",
    markYourself: "Mark them yourself",
    finishPoint: (quote) => `check this point of the instruction: “${quote}”. Finish it if it is not done, then mark it.`,
    finishPoints: (quotes) => `check these points of the instruction: ${quotes.map((quote) => `“${quote}”`).join("; ")}. Finish what is not done, then mark each of them.`,
    failed: "It did not work out.",
    drop: "Drop videos, photos and music here",
    choose: "Choose files",
    bigFiles: "Large files are fine. Or send a link to a cloud in the chat.",
    numbers: "The numbers do not change: “the third one first” works in the chat.",
    heard: { silence: "No speech in it.", unclear: "Somebody speaks, but not a word was made out. Say in the chat what is said there, or which language it is." },
    video: "Video",
    photo: "Photo",
    dropFirst: "Drop files here or attach them in the chat",
    uploading: (have, size, left) => `${have} of ${size} MB${left ? `, ${left} left` : ""}`,
    minutes: (n) => n < 1 ? "less than a minute" : `about ${Math.round(n)} min`,
    broken: "The connection broke. It goes on from this place by itself.",
    paused: "Paused. It goes on from this place.",
    reading: "Reading the file",
    libraries: "Waits until the libraries are installed, then goes by itself.",
    checking: "Checking that the file came whole",
    pauseUpload: "Pause",
    resume: "Go on",
    drop_it: "Do not upload",
    taken: (n) => `Taken as number ${n}. Write in the chat what to do with it.`,
    known: (n) => `This file is here already, number ${n}.`,
    damaged: "The file came damaged. Send it again.",
    mb: (n) => `${n} MB`
  },
  ru: {
    studio: "Студия",
    reel: (id) => `Ролик ${id}`,
    otherReels: (name) => `${name}, другие ролики`,
    who: "Кто монтирует",
    auto: "Авто",
    manual: "Вручную",
    tabEdit: "Ход",
    tabTracks: "Дорожки",
    tabText: "Субтитры",
    tabBrief: "Инструкция",
    tabFiles: "Файлы",
    versions: (project, video) => `проект ${project} · видео ${video}`,
    noVideo: "–",
    version: (rev) => `версия ${rev}`,
    open: "Открыть в Студии",
    draftReel: "Черновик",
    empty: "Роликов пока нет",
    noFiles: "Жду файлы",
    waiting: "Жду инструкцию",
    assembled: "Монтаж выбран, черновика ещё нет",
    fetch: "Скачиваю по ссылке",
    transcribe: "Расшифровываю речь",
    work: "Агент монтирует",
    thinking: "Агент работает",
    draft: "Черновик готов",
    stale: "Правки новее видео",
    newFont: "Черновик ещё без нового шрифта",
    renderFinal: "Собираю финал",
    renderDraft: "Обновляю черновик",
    final: "Финал готов",
    error: "Работа остановилась",
    offline: "Нет связи с агентом",
    loading: "Открываю…",
    emptyTitle: "Пришли видео, соберу ролик",
    emptyText: "Можно несколько видео, фото и пару слов, как монтировать. Кадры появятся здесь сразу, как только начну.",
    emptyPrivacy: "Расшифровку и показанные кадры читает модель, которую ты подключил к Hermes.",
    waitingTitle: "Файлы на месте",
    waitingText: "Напиши в чате, каким должен быть ролик: что поставить первым, что убрать, какой длины.",
    assembledText: "Агент выбрал куски. Черновик покажет их с субтитрами и звуком.",
    makeDraft: "Собрать черновик",
    renderNote: "Студию можно закрыть, сборка не остановится.",
    finalNote: "Если что-то поменяешь, финал нужно будет собрать заново.",
    finalSize: (length, size) => `1080×1920 · ${length} · ${size}`,
    staleNote: "Субтитры, титры и порядок кусков уже новые. Вставки, камера и звук обновятся после пересборки. Новый цвет виден на паузе, а в движении — после обновления.",
    newFontNote: "Шрифт загружен, а черновик собран до него. Обнови черновик, и все буквы встанут на место.",
    update: "Обновить черновик",
    offlineNote: "Показываю последнее, что успел загрузить. Если шла сборка, она продолжается у агента. Подключаюсь снова…",
    reconnect: "Подключиться сейчас",
    enable: "Включи плагин для этого агента и открой Студию снова.",
    again: "Повторить",
    askAgent: "Спросить агента",
    errors: { not_found: "Этот ролик удалён", server: "Ошибка на стороне агента", no_model: "Нужна модель для расшифровки речи", not_yet: "Такое эта версия рисовать ещё не умеет", bad_file: "Файл не читается", broken: "Проект не читается", unknown_schema: "Нужно перезапустить Hermes", no_libraries: "Нет библиотек для видео", little_memory: "Мало свободной памяти" },
    setup: "Ставлю библиотеки",
    setupTitle: "Готовлюсь работать с видео",
    setupLibraries: "Библиотеки для видео, около 450 МБ.",
    setupModel: "Модель, которая превращает русскую и английскую речь в текст, 40 МБ, и модель, которая находит лица, 0,2 МБ. Для другого языка нужна модель побольше: агент спросит, когда встретит его.",
    setupFont: "Шрифт Noto Sans для знаков, которые есть в ролике и которых нет в Inter.",
    setupNote: "Это делается один раз. Студию можно закрыть.",
    install: "Поставить",
    phases: { empty: "ждёт файлы", setup: "в работе", fetch: "в работе", waiting: "ждёт", transcribe: "в работе", work: "в работе", render: "в работе", draft: "черновик", stale: "черновик", final: "финал", error: "остановлен", broken: "повреждён", newer: "перезапусти Hermes" },
    newerText: "Плагин обновился, а Hermes ещё работает со старым. С роликом всё в порядке.",
    brokenText: "Его версии сохранены. Попроси агента восстановить ролик.",
    stepOf: (n, of) => `шаг ${n} из ${of}`,
    steps: { ...["Файлы приняты", "Речь в текст", "Выбор кусков", "Картинка", "Звук", "Черновик"] },
    now: { ...["Принимаю файлы", "Расшифровываю речь", "Выбираю, что оставить", "Рисую картинку", "Выравниваю звук", "Заканчиваю черновик"] },
    firstFrames: "Первые кадры появятся, когда закончу расшифровку.",
    fresh: "новый",
    seconds: (n) => `${n} с`,
    percent: (n) => `${n} %`,
    before: "было",
    after: "стало",
    frames: "Кадры",
    totals: (length, cut) => `${length} с, вырезано ${cut} с`,
    yourInstruction: "Твоя инструкция",
    doneOf: (a, b) => `${a} из ${b}`,
    unclear: (n) => `не понято: ${n}`,
    points: "Пункты",
    moreDone: (n) => `Закрыто ещё ${n}`,
    hideDone: "Свернуть закрытое",
    history: "Версии",
    byAgent: "агент",
    byPerson: "ты",
    play: "Играть",
    pause: "Пауза",
    position: "Место в ролике",
    goTo: (time) => `Перейти к ${time}`,
    videoLoading: (n) => `Видео ${n} %`,
    findings: "Проверь до показа",
    cover: "Обложка",
    coverNote: "Отдельная картинка для ленты.",
    downloadCover: "Скачать обложку",
    littleMemory: "Для модели речи мало свободной памяти. Закрой другие программы, браузер первым, или спроси агента, что ещё можно сделать.",
    found: {
      number: (what) => `На экране число ${what}, а в речи и в инструкции его нет.`,
      twice: (what) => `На стыке кусков дважды подряд звучит «${what}».`,
      too_short: () => "Текст уходит раньше, чем его успеют прочитать.",
      on_face: () => "Текст лежит на лице.",
      under_buttons: () => "Текст уходит под кнопки приложения.",
      pale: () => "Текст плохо видно: его цвет слишком близок к плашке.",
      no_letter: (what) => `В шрифте нет ${what}: эти знаки выглядят иначе.`,
      other_writing: (what) => `В шрифте нет ${what}: их рисует случайный шрифт того компьютера. Подходящий можно скачать, спроси в чате.`,
      no_face: () => "Лицо не нашлось, камера наезжает на середину.",
      no_sound: () => "Здесь включён звук, но в самом видео его нет.",
      people: (what) => `В кадре людей: ${what}, камера держит всех.`,
      one_of_two: () => "Двое не помещаются в кадр вместе, показан тот, кто крупнее. Напиши агенту, кто где говорит.",
      no_face_model: () => "Лица не искали: проверь, не закрывает ли их текст.",
      forbidden: (what) => `«${what}»: бренд так не говорит.`,
      brand: () => "Бренд не читается, ролик нарисован без него.",
      music_again: () => "Музыка короче ролика и начинается заново.",
      music_late: () => "Музыка вступает после конца ролика.",
      dark: () => "Картинка тёмная. Если так не задумано, добавь яркости в блоке «Цвет».",
      yellow: () => "Картинка сильно жёлтая. Если так не задумано, убавь теплоту в блоке «Цвет».",
      green: () => "Картинка зелёная. Сдвинь оттенок к розовому в блоке «Цвет».",
      pink: () => "Картинка розовая. Сдвинь оттенок к зелёному в блоке «Цвет».",
      no_light: () => "Цвет этого видео измерить не удалось, «Авто» на нём не работает. Ползунки работают.",
      auto_nothing: () => "«Авто» не нашло, что исправить. Синий свет оно не трогает: добавь теплоты ползунком."
    },
    noChanges: "Первая версия",
    stop: "Остановить",
    cancel: "Отменить сборку",
    undo: "Отменить",
    undoEdit: "Отменить правку",
    makeFinal: "Сделать финал",
    download: "Скачать ролик",
    downloading: (n) => `Скачиваю ${n} %`,
    tracks: { clips: "Куски", scenes: "Сцены", inserts: "Вставки", text: "Субтитры", voice: "Звук", music: "Музыка" },
    clip: (n) => `Кусок ${n}`,
    insert: (n) => `Вставка ${n}`,
    card: "Финальная карточка",
    scenes: { hook: "Хук", cta: "Карточка", title: "Подпись" },
    scene: "Сцена",
    music: "Музыка",
    cutPiece: (n) => `Вырезано ${n} с`,
    pausePiece: (n) => `Пауза ${n} с`,
    move: "Двигай сам",
    moveText: "Тяни куски и вставки по дорожкам. Нажми на любой, чтобы подрезать или вырезать. Точка с пунктиром: здесь вырезано, можно вернуть.",
    lookOnly: "Только просмотр",
    lockedWork: "Пока идёт работа, дорожки только показывают монтаж.",
    lockedOffline: "Без связи с агентом править нельзя, но посмотреть можно.",
    lockedEmpty: "Дорожки заполнятся, когда агент выберет куски.",
    begin: "Начало",
    end: "Конец",
    startLater: "Начать позже",
    startEarlier: "Начать раньше",
    endEarlier: "Закончить раньше",
    endLater: "Закончить позже",
    earlier: "Переставить раньше",
    later: "Переставить позже",
    colour: "Цвет",
    colourAll: "Цвет всего ролика",
    colourAsFilmed: "Как снято",
    colourAsReel: "Как у всего ролика",
    tones: { auto: "Авто", warmth: "Теплота", tint: "Оттенок, зелёный — розовый", saturation: "Насыщенность", brightness: "Яркость", contrast: "Контраст" },
    cut: "Вырезать",
    restore: "Вернуть",
    level: "Громкость",
    db: (n) => `${n} дБ`,
    holds: (said) => `Держится за слова «${said}»`,
    holdsFrames: "Держится за кадр без речи",
    afterReel: "после последнего куска",
    write: "Написать агенту",
    smaller: "Мельче",
    larger: "Крупнее",
    lastOne: "Единственный кусок вырезать нельзя.",
    hintAfter: (name, said) => `${name} встанет после «${said}»`,
    hintFirst: (name) => `${name} встанет в начало`,
    hintLength: (name, n) => `${name}: ${n} с`,
    hintWord: (name, said) => `${name} встанет на слово «${said}»`,
    hintTime: (name, time) => `${name} встанет на ${time}`,
    fileNumber: (n) => `файл ${n}`,
    comesIn: (time) => `с ${time}`,
    noMusic: "Убрать",
    why: { retake: "дубль", pause: "пауза", words: "лишние слова" },
    saving: "Сохраняю…",
    did: {
      cut: (said) => said ? `Вырезано «${said}»` : "Вырезан кусок",
      restore: (said) => said ? `Возвращено «${said}»` : "Кусок возвращён",
      join: () => "Пауза возвращена",
      tighten: () => "Паузы сокращены",
      move: () => "Кусок переставлен",
      trim: () => "Край подрезан",
      look: () => "Изменена камера или вид куска",
      add_clip: () => "Добавлен кусок",
      caption: (said) => `Субтитры: «${said}»`,
      add_scene: (said) => `Добавлен титр «${said}»`,
      change_scene: (said) => `Изменён титр «${said}»`,
      remove_scene: () => "Титр убран",
      add_insert: () => "Добавлена вставка",
      change_insert: () => "Вставка изменена",
      remove_insert: () => "Вставка убрана",
      set: () => "Изменены настройки ролика",
      undo: (said) => `Отменено, снова как в версии ${said}`
    },
    captionsHidden: "Субтитры убраны",
    captionsHeard: "Субтитры снова как услышаны",
    musicFrom: (time) => `Музыка с ${time}`,
    musicAdded: "Добавлена музыка",
    musicGone: "Музыка убрана",
    coverChanged: "Изменена обложка",
    colourOfReel: "Изменён цвет ролика",
    colourOfOne: "Изменён цвет куска",
    colourGone: "Цвет ролика снова как снято",
    markOn: "Подсветка слова включена",
    markOff: "Подсветка слова выключена",
    accentOn: "Акцент в хуке включён",
    accentOff: "Акцент в хуке выключен",
    namesOwn: "Названия пишутся официально",
    namesRussian: "Названия пишутся по-русски",
    namesHeard: "Названия пишутся как услышаны",
    brandChanged: "Изменён вид ролика",
    musicLevel: (n) => `Музыка: ${n} дБ`,
    notes: {
      left: () => "То, что стояло на этом месте, ушло вместе с ним и вернётся вместе с ним.",
      returned: () => "То, что стояло на этом месте, снова в ролике.",
      shorter: () => "То, что держится за эту фразу, стало короче.",
      longer: () => "То, что держится за эту фразу, стало длиннее.",
      word_clipped: (said) => `Край задевает слова «${said}».`,
      word_let_in: (said) => `Край впускает чужие слова: «${said}».`,
      caption_lost: () => "Правка субтитров снята: её слова оказались по обе стороны разреза.",
      also_in: () => "Те же слова ещё звучат в другом месте.",
      empty: () => "Ролик теперь пустой.",
      own_color: () => "Куски и вставки со своим цветом остались при нём."
    },
    refused: {
      not_opened: () => "Файл дошёл целиком, но не открывается: он повреждён или в нём нет ни картинки, ни звука. Проверь, играет ли он у тебя.",
      conflict: (rev) => `Ролик успел измениться, показываю версию ${rev}. Твоя правка не сделана: повтори её, если она ещё нужна.`,
      working: () => "Идёт работа над роликом, правка не сделана.",
      other_work: () => "Над роликом только что началась другая работа. Нажми ещё раз, когда она закончится.",
      not_that: () => "Та работа как раз закончилась, и началась другая. Нажми ещё раз, если остановить и её.",
      busy: () => "Ролик сейчас сохраняет кто-то ещё, попробуй ещё раз.",
      no_libraries: () => "Сначала нужны библиотеки для видео, около 450 МБ с pypi.org, и две модели: одна превращает русскую и английскую речь в текст, 40 МБ с raw.githubusercontent.com, другая находит лица, 0,2 МБ с media.githubusercontent.com. Всё это один раз.",
      no_space: () => "Там, где работает агент, не хватает места на диске.",
      slow: () => "Файл дошёл целиком, но компьютер агента не успел его принять. Выбери его ещё раз позже: заново он не отправится.",
      server: () => "Ошибка на стороне агента. Отправленное сохранено: выбери файл ещё раз, и загрузка пойдёт дальше.",
      unreadable: () => "Файл больше не читается с диска. Выбери его ещё раз.",
      bad_file: () => "Такой файл не подходит: нужно видео, фото или музыка.",
      gone: () => "Этого файла уже нет, открываю новый.",
      refused: () => "Сюда так не поставить. Ролик остался как был.",
      other: () => "Не получилось. Ролик остался как был."
    },
    linksLost: (n) => `По ссылкам не скачалось файлов: ${n}.`,
    linkFailed: "Файл по ссылке не скачался",
    linkNext: "Пришли в чат другую ссылку или добавь файл здесь.",
    noLibrariesNext: "Файлы можно добавить сразу: они подождут библиотеки.",
    emptyFile: (name) => `Файл «${name}» пустой, в нём ничего нет. Выбери другую копию.`,
    links: {
      missing: "По этой ссылке ничего нет: файл удалён или доступ закрыт.",
      private: "Диск не отдаёт этот файл. Открой доступ всем, у кого есть ссылка.",
      folder: "Ссылка ведёт на папку. Поделись самим файлом.",
      address: "Такой адрес плагин открыть не может.",
      page: "Диск отдаёт страницу вместо файла. Попробуй другой диск.",
      quota: "Этот файл скачивали слишком часто, и диск пока никому его не отдаёт. Загрузи другую копию или возьми другой диск.",
      too_big: "Файл слишком большой, чтобы брать его по ссылке.",
      no_space: "Там, где работает агент, не хватает места на диске.",
      size: "Файл дошёл повреждённым или не целиком.",
      bad_file: "То, что лежит по ссылке, не открывается как видео, фото или музыка.",
      stale: "Диск прервал скачивание, и адрес файла больше не действует.",
      lost: "Связь с диском всё время рвётся. Что успело прийти, сохранено."
    },
    stumbled: "У агента произошла ошибка на куске файла. Пробую ещё раз.",
    serverNote: "Агент на связи, но у него произошла ошибка. Если не пройдёт, перезапусти Hermes.",
    serverEdit: "Агент на связи, но у него произошла ошибка. Проверь на экране, сделана ли правка.",
    videoFailed: "Видео не загрузилось: ошибка на стороне агента.",
    fontsFailed: "Шрифты не загрузились: ошибка на стороне агента. Субтитры и титры не нарисованы.",
    goneText: "Он удалён вместе с копиями файлов. Твои исходники целы.",
    toOthers: "Показать другие ролики",
    lostAnswer: "Связь прервалась во время правки. Проверь на экране, сделана ли она.",
    otherReel: (name) => `Агент работает над другим роликом: ${name}`,
    show: "Показать",
    close: "Закрыть",
    notSent: "Чат не открылся, сообщение не отправлено. Попробуй ещё раз.",
    notSure: "Не видно, дошло ли сообщение. Посмотри в чате, прежде чем отправлять ещё раз.",
    sending: "Отправляю…",
    sent: "Отправлено. Агент ответит в чате.",
    whatToFix: "Что поправить?",
    send: "Отправить",
    chat: "Чат",
    openChat: "Открыть чат",
    toAgent: (id, text) => `Ролик ${id}: ${text}`,
    busyAgent: "Агент отвечает в чате, дорожки пока закрыты.",
    readFirst: "Прочитай до финала.",
    noCaptions: "Этот ролик собирается без субтитров. Здесь видно, что в нём говорят.",
    listenLater: "Звук этого места появится в новом черновике.",
    readDone: "Финал собран с этими субтитрами.",
    doubts: (n) => `Подчёркнуты слова, которые стоит проверить первыми: ${n}. Ошибки могут быть и в других.`,
    noDoubts: "Ни одно слово не отмечено, но ошибки всё равно могут быть: проверь имена и числа.",
    nextDoubt: "Показать следующее",
    hideCuts: "Скрыть вырезанное",
    showCuts: "Показать вырезанное",
    maybeName: (name, n) => `Это название ${name}?${n > 1 ? ` Ответ сразу для всех мест, их ${n}.` : ""}`,
    isName: (name) => `Да, ${name}`,
    isWord: "Нет, обычное слово",
    namesAsked: "Слова, похожие на названия, снова под вопросом",
    nameMeant: (name) => `Решено: это название ${name}`,
    nameOrdinary: (name) => `Решено: обычное слово, а не ${name}`,
    unsure: "Возможно, здесь другое слово. Послушай.",
    otherwise: (said) => `Вместо «${said.heard}» вторая модель услышала «${said.other}». Послушай, кто прав.`,
    takeOther: "Взять второе",
    listen: "Послушать",
    onScreen: "На экране",
    save: "Сохранить",
    hideWord: "Не показывать",
    noWords: "без слов",
    hiddenHere: "субтитры убраны",
    showAgain: "Вернуть субтитры",
    textLater: "Текст появится, когда закончу расшифровку.",
    heardAs: (said) => `Услышано: «${said}».`,
    asHeard: "Как услышано",
    noBrief: "Инструкции пока нет. Напиши в чате, каким должен быть ролик.",
    notUnderstood: "Не попало ни в один пункт. Напиши ниже, что имелось в виду.",
    checkYourself: "Кодом это не проверить, посмотри сам.",
    recheck: "Ролик с тех пор изменился, агент ещё не перепроверил.",
    todo: "Ещё не сделано.",
    unmarked: "Агент не отметил, сделано ли это.",
    notNeeded: "Не нужно.",
    youSaid: "Отметил ты.",
    finish: "Доделать",
    pointDone: "Готово",
    pointSkip: "Не нужно",
    pointBack: "Вернуть",
    finishAll: "Доделать всё",
    markYourself: "Отметить самому",
    finishPoint: (quote) => `проверь пункт инструкции «${quote}». Если он не готов, доделай, потом отметь его.`,
    finishPoints: (quotes) => `проверь пункты инструкции: ${quotes.map((quote) => `«${quote}»`).join("; ")}. Что не готово, доделай, потом отметь каждый.`,
    failed: "Не вышло.",
    drop: "Перетащи сюда видео, фото и музыку",
    choose: "Выбрать файлы",
    bigFiles: "Большие файлы тоже можно. Или пришли в чат ссылку на облако.",
    numbers: "Номера не меняются: в чате можно писать «третье в начало».",
    heard: { silence: "Без речи.", unclear: "Кто-то говорит, но ни слова не разобрать. Напиши в чате, что там сказано или на каком языке." },
    video: "Видео",
    photo: "Фото",
    dropFirst: "Перетащи файлы сюда или прикрепи в чате",
    uploading: (have, size, left) => `${have} из ${size} МБ${left ? `, осталось ${left}` : ""}`,
    minutes: (n) => n < 1 ? "меньше минуты" : `около ${Math.round(n)} мин`,
    broken: "Связь прервалась. Продолжу с этого места сам.",
    paused: "Остановлено. Продолжу с этого места.",
    reading: "Читаю файл",
    libraries: "Ждёт установки библиотек, потом пойдёт сам.",
    checking: "Проверяю, что файл дошёл целиком",
    pauseUpload: "Приостановить",
    resume: "Продолжить",
    drop_it: "Не загружать",
    taken: (n) => `Принят под номером ${n}. Напиши в чате, что с ним сделать.`,
    known: (n) => `Такой файл уже есть, номер ${n}.`,
    damaged: "Файл дошёл повреждённым. Пришли его ещё раз.",
    mb: (n) => `${n} МБ`
  }
};

// studio/studio.css
var studio_default = `/* The Studio. The colours, faces and corners are the roles of the Hermes theme (--portal-*); its own
   are three, for the tracks. The layout goes by the width of the Studio itself, not of the window.
   Everything is inside @scope: a class of ours never touches the app, whatever its name is. */
.reel-studio{--st-scene:#6d28d9;--st-insert:#00696b;--st-sound:#086b36;--st-tint:13%;--st-text:500}
.reel-studio:not(.reel-card){height:100%;min-width:0}
:root.dark .reel-studio{--st-scene:#b79cff;--st-insert:#00f2f2;--st-sound:#3fd68a;--st-tint:22%}
/* Mona Sans of Hermes has no Cyrillic. Segoe UI draws it, has no weight 500 and takes its 600, so in
   one line the Russian letters are bolder than the Latin ones. At 555 the stems of both are the same.
   A font that the person has chosen in Hermes is left alone: it may have only 400 and 700. */
@container not style(--dt-font-chosen){:root[data-shell=portal] .reel-studio[data-cyrillic]{--st-text:555}}
/* the classic interface of Hermes has no --portal-* roles */
:root:not([data-shell=portal]) .reel-studio{
  --portal-surface-stage:var(--background);--portal-surface-floating:var(--popover,var(--background));--portal-surface-card:var(--ui-bg-tertiary);--portal-surface-control:var(--ui-bg-tertiary);
  --portal-surface-control-hover:var(--ui-bg-secondary);--portal-surface-control-pressed:var(--ui-bg-secondary);--portal-surface-field:var(--ui-bg-tertiary);--portal-surface-selected:var(--ui-bg-secondary);
  --portal-surface-row-hover:var(--ui-bg-tertiary);--portal-surface-skeleton:var(--ui-bg-tertiary);--portal-surface-brand:var(--primary);--portal-surface-brand-hover:var(--primary);--portal-text-on-brand:var(--primary-foreground);
  --portal-text-brand:var(--ui-accent);--portal-surface-brand-selected:color-mix(in srgb,var(--ui-accent) 14%,transparent);--portal-text-primary:var(--ui-text-primary);--portal-text-secondary:var(--ui-text-secondary);
  --portal-text-tertiary:var(--ui-text-tertiary);--portal-text-quaternary:var(--ui-text-quaternary);--portal-stroke-hairline:var(--ui-stroke-tertiary);--portal-stroke-control:var(--ui-stroke-secondary);
  --portal-stroke-field:var(--ui-stroke-secondary);--portal-stroke-strong:var(--ui-stroke-secondary);--portal-text-danger:var(--destructive);--portal-surface-danger:color-mix(in srgb,var(--destructive) 9%,transparent);
  --portal-stroke-danger:color-mix(in srgb,var(--destructive) 50%,transparent);--portal-status-online:var(--st-sound);--portal-status-attention:color-mix(in srgb,#b35c00 75%,var(--ui-text-primary));
  --portal-font-display:inherit;--portal-font-body:inherit;--portal-font-mono:ui-monospace,Consolas,monospace;--portal-radius-chip:3px;--portal-radius-control:4px;--portal-radius-card:6px;--portal-radius-surface:8px;
  --portal-radius-floating:8px;--portal-ease:cubic-bezier(.2,.8,.2,1)}
@keyframes reel-pulse{50%{opacity:.35}}
@keyframes reel-spin{to{rotate:1turn}}
@keyframes reel-arrive{from{opacity:0;transform:translateY(8px) scale(.97)}}

@scope (.reel-studio){
.studio,.studio *{box-sizing:border-box;margin:0}
.studio{container:studio/inline-size;position:relative;display:flex;flex-direction:column;height:100%;min-width:0;overflow:hidden;
  background:var(--portal-surface-stage);color:var(--portal-text-primary);
  font:var(--st-text) 14px/1.4 var(--portal-font-body);-webkit-font-smoothing:antialiased;overflow-wrap:break-word}
:where(.studio) button{font:inherit;color:inherit;background:none;border:0;padding:0;cursor:pointer;text-align:inherit}
:where(.studio) button:disabled{cursor:default}
.studio :focus-visible{outline:2px solid var(--portal-text-brand);outline-offset:1px}
.studio svg.i{width:16px;height:16px;flex:none;fill:none;stroke:currentColor;stroke-width:1.7;stroke-linecap:round;stroke-linejoin:round}
.mono{font:400 12px/1.35 var(--portal-font-mono);font-variant-numeric:tabular-nums;color:var(--portal-text-tertiary);letter-spacing:-.01em}
.dim{color:var(--portal-text-tertiary)}
.studio h3{font-size:13px;font-weight:600;line-height:1.3}

/* кнопки: Button default / secondary / text из Hermes */
.studio .btn{display:inline-flex;align-items:center;justify-content:center;gap:6px;min-height:32px;padding:0 12px;border-radius:var(--portal-radius-control);
  font-size:13px;font-weight:600;white-space:nowrap;background:var(--portal-surface-control);box-shadow:inset 0 0 0 1px var(--portal-stroke-control)}
.studio .btn:hover{background:var(--portal-surface-control-hover)}
.studio .btn:active{background:var(--portal-surface-control-pressed)}
.studio .btn.pri{background:var(--portal-surface-brand);color:var(--portal-text-on-brand);box-shadow:none}
.studio .btn.pri:hover{background:var(--portal-surface-brand-hover)}
.studio .btn:disabled,.studio .btn.pri:disabled{background:var(--portal-surface-control);color:var(--portal-text-quaternary);box-shadow:inset 0 0 0 1px var(--portal-stroke-hairline)}
.studio .btn.sm{min-height:28px;padding:0 9px;font-size:12.5px}
.studio .btn.sq{padding:0;width:28px}
.studio .link{color:var(--portal-text-brand);font-weight:600;font-size:13px}
.studio .link:disabled{color:var(--portal-text-quaternary)}
.studio .link:not(:disabled):hover{text-decoration:underline;text-underline-offset:3px}

/* шапка */
.st-head{display:flex;align-items:center;gap:10px;padding:10px 16px 0}
.st-title{display:flex;align-items:center;gap:4px;min-width:0;min-height:32px}
.st-title b{font:400 23px/1.3 var(--portal-font-display);letter-spacing:-.3px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.st-title .i{color:var(--portal-text-tertiary)}
.seg{margin-left:auto;display:inline-grid;grid-auto-flow:column;grid-auto-columns:1fr;gap:2px;padding:2px;border-radius:var(--portal-radius-control);
  background:var(--portal-surface-field);box-shadow:inset 0 0 0 1px var(--portal-stroke-field)}
.seg button{min-height:26px;padding:0 10px;border-radius:var(--portal-radius-chip);font-size:13px;color:var(--portal-text-secondary);text-align:center;white-space:nowrap}
.seg button:hover{background:var(--portal-surface-control-hover);color:var(--portal-text-primary)}
.seg button[aria-pressed=true]{background:var(--portal-surface-brand);color:var(--portal-text-on-brand);font-weight:600}
.st-status{display:flex;align-items:center;gap:7px;padding:3px 16px 0;font-size:13px;min-height:22px}
.st-status .dot{width:7px;height:7px;border-radius:50%;background:var(--c,var(--portal-text-quaternary));flex:none}
.st-status .mono{margin-left:auto;white-space:nowrap}
.st-status[data-live] .dot{animation:reel-pulse 1.6s ease-in-out infinite}

.tabs{display:flex;gap:16px;padding:0 16px;margin-top:6px;border-bottom:1px solid var(--portal-stroke-hairline);overflow-x:auto;scrollbar-width:none;flex:none}
.tabs button{position:relative;flex:none;min-width:28px;min-height:36px;font-size:13px;color:var(--portal-text-secondary);white-space:nowrap}
.tabs button:hover{color:var(--portal-text-primary)}
.tabs button[aria-selected=true]{color:var(--portal-text-primary);font-weight:600}
.tabs button[aria-selected=true]::after{content:"";position:absolute;inset:auto 0 0;height:2px;background:var(--portal-text-brand)}
.tabs .n{font:400 12px/1 var(--portal-font-mono);color:var(--portal-text-tertiary);margin-left:4px}
.tabs .n.warn{color:var(--portal-status-attention)}

.st-body{container:body/size;flex:1;min-height:0;overflow-y:auto;overflow-x:hidden;padding:12px 16px 16px;scrollbar-width:thin;scrollbar-color:var(--portal-stroke-control) transparent}
.st-foot{display:flex;gap:8px;padding:10px 16px;border-top:1px solid var(--portal-stroke-hairline);flex:none}
.st-foot .pri,.st-foot .grow{flex:1}
/* строка «Что поправить?» */
.ask{display:flex;align-items:end;gap:8px;padding:10px 16px;border-top:1px solid var(--portal-stroke-hairline);flex:none}
.ask+.st-foot{border-top:0;padding-top:0}
.studio textarea,.fix input{font:inherit;color:inherit;flex:1;min-width:0;border:0;border-radius:var(--portal-radius-control);background:var(--portal-surface-field);box-shadow:inset 0 0 0 1px var(--portal-stroke-field)}
.studio textarea{display:block;resize:none;field-sizing:content;min-height:32px;max-height:96px;padding:6px 10px;scrollbar-width:thin}
.studio textarea::placeholder{color:var(--portal-text-tertiary);opacity:1}
.ask .btn.sq{width:32px;flex:none}

/* сообщение о состоянии */
.note{display:grid;gap:8px;padding:12px;margin-bottom:12px;border-radius:var(--portal-radius-card);background:var(--portal-surface-field);box-shadow:inset 0 0 0 1px var(--portal-stroke-hairline);font-size:13px}
.note b{font-size:14px;font-weight:600}
.note[data-tone=bad]{background:var(--portal-surface-danger);box-shadow:inset 0 0 0 1px var(--portal-stroke-danger)}
.note[data-tone=bad] b{color:var(--portal-text-danger)}
.note .row{display:flex;gap:8px;align-items:center;flex-wrap:wrap}
.bar{height:5px;border-radius:9px;background:var(--portal-surface-brand-selected);overflow:hidden}
.bar i{display:block;height:100%;background:var(--portal-surface-brand);border-radius:9px;transition:width .4s var(--portal-ease)}
:root.dark :scope .bar i{background:var(--portal-text-brand)}

/* кадр ролика: внутри будет настоящий код предпросмотра, здесь заглушка */
.pl{container-type:inline-size;position:relative;aspect-ratio:9/16;border-radius:var(--portal-radius-surface);overflow:hidden;background:#15151b;isolation:isolate}
.pl::after{content:"";position:absolute;inset:0;border-radius:inherit;box-shadow:inset 0 0 0 1px rgb(0 0 0/.1);pointer-events:none}
:root.dark :scope .pl::after{box-shadow:inset 0 0 0 1px rgb(255 255 255/.1)}
.pl>img{position:absolute;inset:0;width:100%;height:100%;object-fit:cover;display:block}
.pl .g{position:absolute;left:6%;right:6%;text-align:center;color:#fff;text-shadow:0 .02em .22em rgb(0 0 0/.55)}
.pl .hook{top:7%;font:600 14.5cqi/1.08 var(--portal-font-display);text-wrap:balance}
.pl .hook.old{top:44%;font-size:13cqi}
.pl .lab{top:64%;font:600 11cqi/1.1 var(--portal-font-display)}
.pl .cap{bottom:12%}
.pl .cap span{display:inline;font:600 6.6cqi/1.5 var(--portal-font-body);background:rgb(12 12 16/.72);padding:.12em .45em;border-radius:.25em;box-decoration-break:clone;-webkit-box-decoration-break:clone;text-shadow:none}
.pl .endcard{position:absolute;inset:0;display:grid;place-items:center;background:#1d3a2c;color:#f6efe2;font:500 17cqi/1.1 var(--portal-font-display);text-align:center;padding:12%}
.pl .tag{position:absolute;left:6px;bottom:6px;z-index:2;font:400 12px/1 var(--portal-font-mono);padding:4px 6px;border-radius:var(--portal-radius-chip);background:var(--portal-surface-brand);color:var(--portal-text-on-brand)}
.pl .tag.old{background:rgb(20 20 26/.78);color:#fff}
.pl .big{position:absolute;inset:0;display:grid;place-items:center;z-index:2;width:100%}
.pl .big span{display:grid;place-items:center;width:44px;height:44px;border-radius:50%;background:rgb(12 12 16/.62);color:#fff;transition:scale .12s,background .12s}
.pl .big:hover span{background:rgb(12 12 16/.82);scale:1.05}
.pl .big .i{width:20px;height:20px;translate:1px 0}
.pl[data-playing] .big span{opacity:0}

/* Авто */
.auto{display:grid;gap:14px;align-content:start}
/* The cover stands in both columns, and one of them is shown: in one column it goes after the frames,
   on the screen as well as for the keys and a screen reader. */
.whole .cover.aside{display:none}
.whole>.col{display:contents}
.now{display:grid;gap:7px}
.now .l{display:flex;gap:10px;align-items:baseline}
.now b{font-size:15px;font-weight:600;line-height:1.3;text-wrap:balance}
.now .mono{margin-left:auto;white-space:nowrap}
.top2{display:grid;grid-template-columns:1fr 1fr;gap:8px}
.chg{grid-column:1/-1;font-size:14px;font-weight:600;line-height:1.35}
.top2.one .chg{grid-column:2;align-self:start;padding:2px 4px}
.chg .mono{display:block;margin-bottom:1px}
.steps{display:grid;align-content:start;gap:1px;list-style:none;padding:0}
.steps li{display:grid;grid-template-columns:18px minmax(0,1fr) auto;gap:0 7px;align-items:baseline;font-size:13px;line-height:1.35;padding:5px 6px 5px 4px;border-radius:var(--portal-radius-control)}
.steps li>.i{align-self:center;color:var(--portal-status-online)}
.steps li .mono{font-size:12px}
.steps li[data-s=on]{background:var(--portal-surface-brand-selected);font-weight:600}
.steps li[data-s=on]>.i{color:var(--portal-text-brand)}
.steps li[data-s=wait]{color:var(--portal-text-tertiary)}
.steps li[data-s=wait]>.i{color:var(--portal-text-quaternary)}
.spin{animation:reel-spin 1.2s linear infinite}

.frames{display:grid;align-content:start;gap:8px;min-width:0}
.frames .hd,.sec{display:flex;align-items:baseline;gap:8px}
.frames .hd .mono,.sec .mono{margin-left:auto}
.shots{display:grid;grid-template-columns:repeat(5,minmax(0,1fr));gap:10px 6px;list-style:none;padding:0}
.shot{position:relative;display:block;width:100%;min-width:0}
.shot .pl{border-radius:var(--portal-radius-card)}
.shot .pl .cap{display:none}
.shot .mono{display:block;margin-top:4px;font-size:12px;white-space:nowrap}
.shot .ph{display:none}
.shots li{position:relative;min-width:0}
.shots li[data-cut]::after{content:"";position:absolute;right:-4px;top:4px;height:calc(100% - 26px);border-right:1px dashed var(--portal-stroke-strong)}
.shot:hover .pl{outline:1.5px solid var(--portal-stroke-strong);outline-offset:1px}
.shot[aria-pressed=true] .pl,.shot[data-new] .pl{outline:2px solid var(--portal-text-brand);outline-offset:1px}
.shot[data-new] .pl{animation:reel-arrive .32s var(--portal-ease)}

.ghost{aspect-ratio:9/16;border-radius:var(--portal-radius-card);background:repeating-linear-gradient(135deg,var(--portal-surface-skeleton) 0 1px,transparent 1px 7px),var(--portal-surface-field);box-shadow:inset 0 0 0 1px var(--portal-stroke-hairline)}

.list{display:grid;list-style:none;padding:0}
.list li{display:grid;grid-template-columns:20px minmax(0,1fr) auto;gap:2px 9px;padding:9px 0;border-top:1px solid var(--portal-stroke-hairline);align-items:start}
.list li:first-child{border-top:0}
.list li>.i{margin-top:2px;color:var(--c)}
.list .t{font-weight:var(--st-text);line-height:1.35}
.list .why{grid-column:2/-1;font-size:13px;color:var(--portal-text-secondary)}
.list .chip{align-self:start}
.chip{display:inline-flex;align-items:center;gap:5px;min-height:22px;padding:0 6px;border-radius:var(--portal-radius-chip);font:400 12px/1 var(--portal-font-mono);background:var(--portal-surface-selected);color:var(--portal-text-secondary);white-space:nowrap}
button.chip:hover{background:var(--portal-surface-brand-selected);color:var(--portal-text-primary)}
.ok{--c:var(--portal-status-online)}.bad{--c:var(--portal-status-attention)}.eye{--c:var(--portal-text-brand)}
.fold{display:flex;align-items:center;gap:6px;width:100%;min-height:32px;font-size:13px;color:var(--portal-text-secondary)}
.fold:hover{color:var(--portal-text-primary)}
.fold .i{transition:rotate .15s}.fold[aria-expanded=true] .i{rotate:90deg}

/* нижняя полоса ролика */
.trans{display:flex;align-items:center;gap:9px;padding:6px 16px;border-top:1px solid var(--portal-stroke-hairline);flex:none}
.play{display:grid;place-items:center;width:32px;height:32px;flex:none;border-radius:var(--portal-radius-control)}
.play:hover{background:var(--portal-surface-control-hover)}
.trans .mono{white-space:nowrap}.trans .mono b{font-weight:400;color:var(--portal-text-primary)}
.strip{position:relative;flex:1;height:28px;min-width:0;cursor:pointer;touch-action:none}
.strip .s{position:absolute;top:10px;height:8px;border-radius:2px;background:var(--portal-surface-selected)}
.strip .s[data-k=scene]{background:color-mix(in srgb,var(--st-scene) 60%,transparent)}
.strip .s[data-k=insert]{background:color-mix(in srgb,var(--st-insert) 60%,transparent)}
.strip .s[data-k=wait]{background:none;box-shadow:inset 0 0 0 1px var(--portal-stroke-control)}
.head{position:absolute;top:3px;bottom:3px;width:2px;margin-left:-1px;background:var(--portal-text-brand);border-radius:2px;pointer-events:none;z-index:4}

/* Вручную */
.man{display:flex;flex-direction:column;gap:8px;min-height:100%}
.man-top{display:flex;gap:14px;flex:none;height:clamp(176px,calc(100cqh - 270px),300px)}
.man-pl{height:100%;aspect-ratio:9/16;flex:none}
.man:has(.note) .man-top{height:clamp(176px,calc(100cqh - 400px),300px)}
.man-top .insp{flex:1;overflow-y:auto;scrollbar-width:none}
.man-pl .pl{height:100%;width:100%}
.insp{display:grid;align-content:start;gap:8px;min-width:0;font-size:13px}
.insp h3{font-size:15px}
.insp p{line-height:1.4;color:var(--portal-text-secondary);display:-webkit-box;-webkit-line-clamp:3;-webkit-box-orient:vertical;overflow:hidden}
.stepper{display:grid;grid-template-columns:1fr 28px 28px;gap:4px;align-items:center}
.stepper span b{display:block;font:400 12px/1.2 var(--portal-font-mono)}
.colour summary{cursor:pointer;min-height:28px;display:flex;align-items:center;gap:6px}
.colour summary::before{content:'';width:6px;height:6px;border:solid currentColor;border-width:0 1.5px 1.5px 0;transform:rotate(-45deg)}
.colour[open] summary::before{transform:rotate(45deg)}
.colour summary i{width:6px;height:6px;border-radius:50%;background:var(--portal-text-brand)}
.colour .tick{display:flex;align-items:center;gap:8px;min-height:28px}
.insp input[type=range]{width:100%;accent-color:var(--portal-text-brand);height:24px;margin:0}
.man .trans{padding:0;border:0}
.man .trans .sp{flex:1}
.tl{--hc:42px;--hs:24px;--ht:20px;--hv:22px;position:relative;display:grid;grid-template-columns:22px minmax(0,1fr);gap:0 6px;user-select:none}
.tl .ic{display:grid;align-content:start}
.tl .ic span{display:flex;align-items:center;gap:8px;color:var(--portal-text-tertiary);font-size:13px;height:var(--h);margin-bottom:4px}
.tl .ic span em{display:none;font-style:normal;color:var(--portal-text-secondary)}
.scroll{overscroll-behavior-x:contain;overflow-x:auto;overflow-y:hidden;scrollbar-width:thin;scrollbar-color:var(--portal-stroke-control) transparent}
.lanes{position:relative;min-width:100%;touch-action:pan-x pan-y}
.ruler{position:relative;height:18px;cursor:ew-resize;touch-action:none}
.ruler i{position:absolute;top:0;font:400 12px/1 var(--portal-font-mono);color:var(--portal-text-tertiary);font-style:normal;translate:-50% 0}
.ruler i:first-child{translate:0 0}.ruler i:last-child{translate:-100% 0}
.lane{position:relative;margin-bottom:4px;border-radius:var(--portal-radius-control)}
.lane{height:var(--h)}.lane[data-l=music]{margin-bottom:0}
.tl [data-l=clips]{--h:var(--hc)}.tl [data-l=scenes],.tl [data-l=inserts],.tl [data-l=music]{--h:var(--hs)}.tl [data-l=text]{--h:var(--ht)}.tl [data-l=voice]{--h:var(--hv)}
.lane:not([data-l=clips],[data-l=voice]){background:var(--portal-surface-field)}
.blk{position:absolute;top:0;bottom:0;border-radius:var(--portal-radius-control);overflow:hidden;font-size:12px;line-height:var(--h);font-weight:600;white-space:nowrap;padding:0 5px;cursor:grab;touch-action:none;text-align:left}
.blk:active{cursor:grabbing}
/* what a hand cannot move leaves the finger to the scrolling */
.lane[data-l=text] .blk,.lock .blk{touch-action:pan-x pan-y}
.lane[data-l=clips] .blk{background-size:auto 100%;background-color:#333;margin-right:1px;box-shadow:inset 0 0 0 1px rgb(0 0 0/.12)}
.lane[data-l=scenes] .blk{color:var(--st-scene);background:color-mix(in srgb,var(--st-scene) var(--st-tint),var(--portal-surface-stage))}
.lane[data-l=inserts] .blk{color:var(--st-insert);background:color-mix(in srgb,var(--st-insert) var(--st-tint),var(--portal-surface-stage))}
.lane[data-l=music] .blk{color:var(--st-sound);background:color-mix(in srgb,var(--st-sound) var(--st-tint),var(--portal-surface-stage))}
.lane[data-l=text] .blk{font-weight:var(--st-text);font-size:12px;color:var(--portal-text-secondary);background:var(--portal-surface-selected);cursor:pointer;border-right:1px solid var(--portal-surface-stage)}
.lane[data-l=text] .blk>span{display:block;overflow:hidden;mask-image:linear-gradient(90deg,#000 calc(100% - 14px),transparent)}
.blk[data-tight]>span:first-child{visibility:hidden}
.lane[data-l=text] .blk[data-doubt]{box-shadow:inset 0 -2px 0 var(--portal-status-attention)}
.blk[data-sel]{outline:2px solid var(--portal-text-brand);outline-offset:0;z-index:3;overflow:visible}
.blk[data-chg]:not([data-sel])::before{content:"";position:absolute;right:3px;top:3px;width:6px;height:6px;border-radius:50%;background:var(--portal-text-brand)}
.blk[data-drag]{opacity:.82;z-index:6;box-shadow:0 8px 24px rgb(0 0 0/.28)}
.grip{position:absolute;top:0;bottom:0;width:12px;z-index:4;cursor:ew-resize;touch-action:none}
.grip::after{content:"";position:absolute;top:0;bottom:0;width:5px;background:var(--portal-text-brand)}
.grip[data-e="0"]{left:-6px}.grip[data-e="0"]::after{left:3px;border-radius:3px 0 0 3px}
.grip[data-e="1"]{right:-6px}.grip[data-e="1"]::after{right:3px;border-radius:0 3px 3px 0}
.snip{position:absolute;top:-3px;bottom:-3px;width:14px;margin-left:-7px;z-index:2;cursor:pointer}
.snip::before{content:"";position:absolute;left:6px;top:0;bottom:0;border-left:2px dashed var(--portal-text-primary)}
.snip::after{content:"";position:absolute;left:3px;top:-3px;width:8px;height:8px;border-radius:50%;background:var(--portal-text-primary);box-shadow:0 0 0 2px var(--portal-surface-stage)}
.snip[data-sel]::after,.snip:hover::after{background:var(--portal-text-brand)}
.drop{position:absolute;top:-4px;bottom:-4px;width:3px;margin-left:-2px;border-radius:3px;background:var(--portal-text-brand);z-index:7;pointer-events:none}
.tl .head{top:14px;bottom:0}
.tl .head::before{content:"";position:absolute;left:-5px;top:-3px;width:12px;height:9px;border-radius:2px 2px 6px 6px;background:var(--portal-text-brand)}
.voice{display:block;width:100%;height:100%;color:var(--st-sound)}
.hint{font-size:13px;color:var(--portal-text-secondary);min-height:18px}
.lock .blk,.lock .grip{cursor:default}

/* Субтитры */
.read{display:grid;gap:12px}
.read .par{display:grid;grid-template-columns:44px minmax(0,1fr);gap:0 8px}
.read .par>.mono{padding-top:6px}
.read .txt{font-size:17px;line-height:1.62;font-weight:var(--st-text);text-wrap:pretty}
.w{border-radius:3px;padding:1px 0;cursor:pointer}
.w:hover{background:var(--portal-surface-row-hover)}
.w[data-on]{background:var(--portal-surface-brand);color:var(--portal-text-on-brand);box-shadow:0 0 0 2px var(--portal-surface-brand)}
.w[data-doubt]{text-decoration:underline wavy var(--portal-status-attention) 1.5px;text-underline-offset:5px;text-decoration-skip-ink:none}
.w[data-sel]{background:var(--portal-surface-brand-selected);color:inherit}
.gone{color:var(--portal-text-quaternary);text-decoration:line-through;font-size:15px;cursor:pointer}
.gone:hover{color:var(--portal-text-primary)}
.onscr{display:flex;gap:6px;align-items:baseline;font-size:13px;line-height:1.35;color:var(--st-scene);margin-bottom:3px}
.onscr b{font-weight:600}
.pop{display:grid;gap:8px;padding:10px 12px;margin:6px 0;border-radius:var(--portal-radius-card);background:var(--portal-surface-floating);box-shadow:0 0 0 1px var(--portal-stroke-hairline),0 8px 24px rgb(0 0 0/.12);font-size:13px;line-height:1.4;grid-column:2}
.pop .row,.list .acts,.attn>.row{display:flex;gap:6px 8px;flex-wrap:wrap;align-items:center}
.fix{display:flex;gap:6px;flex-wrap:wrap}
.fix input{flex:1 1 9rem;min-height:28px;padding:0 9px;font-size:14px}
.list .acts{grid-column:2/-1;margin-top:5px}.attn>.row{margin-top:8px}
.list .off .t{color:var(--portal-text-tertiary);text-decoration:line-through}

/* Инструкция, Файлы */
.quote{white-space:pre-line;font-size:14px;line-height:1.55;padding:0 0 12px;border-bottom:1px solid var(--portal-stroke-hairline);margin-bottom:2px}
.quote mark{background:none;color:inherit;box-shadow:inset 0 -2px 0 var(--portal-status-attention)}
.dropz{display:grid;justify-items:center;gap:8px;text-align:center;padding:18px 14px;border-radius:var(--portal-radius-card);border:1px dashed var(--portal-stroke-strong);font-size:13px;margin-bottom:8px}
.files li{grid-template-columns:18px 34px minmax(0,1fr) auto;align-items:center;gap:3px 9px}
.files .th{width:34px;height:46px;border-radius:3px;overflow:hidden;background:var(--portal-surface-selected);display:grid;place-items:center;color:var(--portal-text-tertiary)}
.files .th img{width:100%;height:100%;object-fit:cover}
.files .name{overflow-wrap:anywhere}
.files .why{grid-column:3/-1}
.files .bar{grid-column:3/-1}
.empty{display:grid;justify-items:center;align-content:center;gap:12px;text-align:center;min-height:100%;padding:12px 8px;font-size:14px}
.empty h2{font:400 26px/1.15 var(--portal-font-display);letter-spacing:-.3px;text-wrap:balance}
.empty .dropz{width:100%;max-width:420px}
.empty p{max-width:40ch;color:var(--portal-text-secondary);text-wrap:pretty}

.menu{position:absolute;z-index:20;left:12px;top:46px;width:min(300px,calc(100% - 24px));padding:5px;border-radius:var(--portal-radius-floating);background:var(--portal-surface-floating);box-shadow:0 8px 24px rgb(0 0 0/.22),0 0 0 1px var(--portal-stroke-hairline)}
.menu button{display:flex;gap:10px;align-items:baseline;width:100%;min-height:36px;padding:8px;border-radius:var(--portal-radius-control)}
.menu button:hover,.menu button[aria-current=true]{background:var(--portal-surface-row-hover)}
.menu .mono{margin-left:auto}

/* средняя и широкая Студия */
@container studio (width<24rem){.tabs{gap:8px}}
@container studio (min-width:30rem){
  .top2{grid-template-columns:repeat(2,minmax(0,200px))}
}
@container studio (min-width:46rem){
  .whole .cover{display:none}.whole .cover.aside{display:flex}
  .st-head{padding:22px 28px 0}.st-title b{font-size:38px;letter-spacing:-1px}.st-status,.tabs{padding-inline:28px}.tabs{gap:24px;margin-top:10px}.tabs button{font-size:14px;min-height:42px}
  .seg button{min-height:30px;padding:0 16px;font-size:14px}
  .st-body{padding:20px 28px 28px}.trans,.ask{padding-inline:28px}.st-foot{padding:12px 28px;justify-content:flex-end}
  .st-foot .pri,.st-foot .grow{flex:none}.studio .btn{min-height:36px;padding:0 16px;font-size:14px}.studio .btn.sm{min-height:30px;padding:0 10px;font-size:13px}.studio .btn.sq{padding:0;width:30px}
  .auto{grid-template-columns:19rem minmax(0,1fr);gap:20px 32px;grid-template-rows:auto auto 1fr}
  .auto>.now{grid-column:1/-1}.auto>.steps{grid-column:1;grid-row:2}.now b{font-size:22px;font-weight:500;font-family:var(--portal-font-display);letter-spacing:-.2px}
  .auto>.frames{grid-column:2;grid-row:1/span 5}.auto>.now~.frames{grid-row:2/span 4}
  .auto.whole{grid-template-rows:none}.whole>.col{display:grid;gap:20px;align-content:start;min-width:0}.whole .note{margin:0}
  .points{display:block;margin-top:6px;columns:22rem;column-gap:32px}.points li{break-inside:avoid}.points li:first-child{border-top:1px solid var(--portal-stroke-hairline)}.histo{max-width:44rem}
  .top2{grid-template-columns:1fr 1fr}
  .shots{grid-template-columns:repeat(auto-fill,minmax(118px,1fr));gap:18px 14px}
  .shots li[data-cut]::after{right:-8px;height:calc(100% - 50px)}
  .shot .ph{display:block;font-size:13px;line-height:1.35;margin-top:1px}
  .shot .mono{font-size:12px}
  .shot .pl .hook{font-size:14.5cqi}
  .stepper{grid-template-columns:1fr 30px 30px}
  .man{gap:14px}.man .trans{padding:0}
  .man-top{gap:28px;height:clamp(200px,calc(100cqh - 350px),560px)}.man-top .insp{flex:0 0 15rem}
  .man-side{min-width:0;overflow:auto;flex:1;scrollbar-width:thin}.man-side .read .txt{font-size:16px}.man-side .gone{font-size:14px}.man-side .read{gap:8px}.trans>.play:first-child{margin-left:-8px}
  .tl{grid-template-columns:116px minmax(0,1fr)}.tl .ic span em{display:inline}
  .tl{--hc:60px;--hs:32px;--ht:26px;--hv:34px}.blk{padding:0 9px;font-size:13px}.lane[data-l=text] .blk{font-size:12.5px}
  .read,.wrap{max-width:44rem;margin-inline:auto}.read .par{grid-template-columns:64px minmax(0,1fr)}.read .txt{font-size:20px}.gone{font-size:17px}
}
.man-side{display:none}
@container studio (min-width:62rem){.man-side{display:block}}
/* between them the instruction goes under both columns: beside the frames it would be a narrow strip */
@container studio (46rem<=width<62rem){
  /* the last row takes what the frames are longer by: the blocks beside them stay together */
  .auto.whole{gap:0 32px;grid-template-rows:repeat(4,auto) 1fr}.whole>.col{display:contents}.whole>.col>*{margin-bottom:20px}.whole>.col:first-child>*{grid-column:1}
  .whole .shots:has(li:nth-child(13)){grid-template-columns:repeat(auto-fill,minmax(88px,1fr));row-gap:12px}.whole .shots:has(li:nth-child(13)) .ph{display:-webkit-box;-webkit-line-clamp:2;-webkit-box-orient:vertical;overflow:hidden}
  .whole .frames{grid-column:2;grid-row:1/span 5}.whole .attn:not([data-findings]),.whole .histo{grid-column:1/-1}
}

/* палец: телефон */
:scope[data-touch] .btn,:scope[data-touch] .btn.sm{min-height:44px;font-size:14px}:scope[data-touch] .btn.sq{width:44px}
:scope[data-touch] .seg button{min-height:44px;padding:0 13px;font-size:14px}:scope[data-touch] .tabs button{min-width:44px;text-align:center;min-height:46px;font-size:14px}:scope[data-touch] .st-status,:scope[data-touch] .steps li,:scope[data-touch] .insp,:scope[data-touch] .hint,:scope[data-touch] .note{font-size:14px}
:scope[data-touch] .play{width:44px;height:44px}:scope[data-touch] .st-title{min-height:44px}:scope[data-touch] button.chip{position:relative;min-height:32px;padding:0 9px}:scope[data-touch] button.chip::after{content:"";position:absolute;inset:-6px -4px}:scope[data-touch] .fold{min-height:44px;font-size:14px}
:scope[data-touch] .strip{height:44px}:scope[data-touch] .strip .s{top:18px}:scope[data-touch] .stepper{grid-template-columns:1fr 44px 44px}:scope[data-touch] .menu button{min-height:44px}
:scope[data-touch] .tl{--hc:52px;--hs:36px;--ht:28px;--hv:26px}:scope[data-touch] .man-top{height:clamp(250px,calc(100cqh - 340px),320px)}
:scope[data-touch] .grip{width:24px}:scope[data-touch] .grip[data-e="0"]{left:-14px}:scope[data-touch] .grip[data-e="0"]::after{left:11px}:scope[data-touch] .grip[data-e="1"]{right:-14px}:scope[data-touch] .grip[data-e="1"]::after{right:11px}
:scope[data-touch] .auto:not(:has(>.now)) .shots{grid-template-columns:repeat(4,minmax(0,1fr))}:scope[data-touch] .st-body{padding-bottom:20px}
:scope[data-touch] .link{min-height:32px}
:scope[data-touch] textarea,:scope[data-touch] .fix input{min-height:44px;font-size:16px}:scope[data-touch] textarea{padding-block:10px}:scope[data-touch] .ask .btn.sq{width:44px}
@media (prefers-reduced-motion:reduce){*{animation:none!important;transition:none!important}}
/* what the mock-up did not have */
.offstage{position:absolute;left:0;top:0;width:0;height:0;overflow:hidden;visibility:hidden}
.pl video{position:absolute;inset:0;width:100%;height:100%;object-fit:cover}
.pl .gr{position:absolute;left:0;top:0;width:1080px;height:1920px;transform-origin:0 0;pointer-events:none;overflow:hidden}
.shot .pl .tag{display:none}
.st-title:disabled .i{display:none}
.say{display:flex;align-items:center;gap:8px;margin:8px 16px 0;padding:6px 4px 6px 12px;border-radius:var(--portal-radius-card);background:var(--portal-surface-brand-selected);font-size:13px;line-height:1.4}
.say>span{flex:1;min-width:0}
.say[data-tone=bad]{background:var(--portal-surface-danger);box-shadow:inset 0 0 0 1px var(--portal-stroke-danger)}
.note .why{color:var(--portal-text-secondary);overflow-wrap:anywhere}
.insp .row{display:flex;gap:4px}
.insp .long{-webkit-line-clamp:9}
.insp .piece{display:grid;gap:6px;padding-bottom:8px}
.insp label{display:block}
.steps.past li{grid-template-columns:28px minmax(0,1fr) auto}
.wrap>.sec{margin-top:12px}
.cover{display:flex;gap:14px;align-items:flex-start}
.cover img{width:108px;aspect-ratio:9/16;object-fit:cover;border-radius:var(--portal-radius-surface);display:block}
.cover>div{display:grid;gap:8px;justify-items:start}
.blk[data-drag]{pointer-events:none}
.drop{display:none}
.gone{display:inline;margin-inline:4px;text-align:left}
.silent{font-size:14px}
.dropz[data-over]{border-color:var(--portal-text-brand);background:var(--portal-surface-brand-selected)}
.files .acts{grid-column:3/-1;display:flex;gap:8px;flex-wrap:wrap}
.files .acts:empty{display:none}
.empty .small{font-size:13px}
.veil{position:absolute;inset:0;z-index:19}
.menu{max-height:min(420px,70%);overflow-y:auto}
.menu .cut{overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.rcard{display:grid;grid-template-columns:104px minmax(0,1fr);gap:16px;max-width:420px;padding:12px;border-radius:var(--portal-radius-surface);background:var(--portal-surface-card)}
.rcard video,.rcard .ghost{width:104px;aspect-ratio:9/16;border-radius:var(--portal-radius-card);background:#15151b;object-fit:cover}
.rc-b{display:flex;flex-direction:column;gap:3px;align-self:center}.rc-b b{font-size:16px;font-weight:600}.rc-a{margin-top:10px}
.rcard .btn{display:inline-flex;align-items:center;min-height:36px;padding:0 14px;border:0;border-radius:var(--portal-radius-control);font:600 14px/1 var(--portal-font-body);cursor:pointer;background:var(--portal-surface-brand);color:var(--portal-text-on-brand)}
:scope[data-touch] .rcard .btn{min-height:44px}
@media (prefers-reduced-motion:reduce){*{animation:none!important;transition:none!important}}
}
`;

// studio/plugin.jsx
import { jsx as jsx9 } from "react/jsx-runtime";
var PATH = "/reel-studio";
var plugin_default = {
  id: ID,
  name: "Reel Studio",
  register(ctx) {
    ctx.i18n.register(STRINGS);
    const sheet = document.createElement("style");
    sheet.textContent = studio_default;
    document.head.append(sheet);
    ctx.onDispose(() => sheet.remove());
    const net = connect(ctx), heard = new Set;
    const news = (listener) => {
      heard.add(listener);
      return () => heard.delete(listener);
    };
    ctx.onEvent(`plugin.${ID}.changed`, (event) => {
      for (const listener of heard)
        listener(event?.payload);
    });
    const render = () => /* @__PURE__ */ jsx9(Studio, {
      ctx,
      net,
      news
    });
    const page = () => /* @__PURE__ */ jsx9(Studio, {
      ctx,
      net,
      news,
      aside: openReel
    });
    let closePanel;
    const openPanel = () => {
      closePanel = host2.openWorkspace(ID, { surface: "tool-panel", title: ctx.i18n.t("studio"), minWidth: "22rem", render });
    };
    ctx.onDispose(() => closePanel?.());
    const openReel = (reel) => {
      show(reel);
      openPanel();
    };
    ctx.registerMany([
      { id: "page", area: ROUTES_AREA, data: { path: PATH }, render: page },
      { id: "card", area: TOOL_MEDIA_RENDERER_AREA, data: { tools: ["reelsmaker_open", "reelsmaker_make"], render: (props) => /* @__PURE__ */ jsx9(Card, {
        ...props,
        open: openReel
      }) } }
    ]);
    const words = () => {
      const label = ctx.i18n.t("studio");
      return ctx.registerMany([
        { id: "nav", area: SIDEBAR_NAV_AREA, data: { path: PATH, label, codicon: "device-camera-video" } },
        { id: "open", area: PALETTE_AREA, data: { id: `${ID}.open`, label, keywords: ["reel", "studio", "video", "студия", "ролик", "монтаж"], run: openPanel } }
      ]);
    };
    let remove = words();
    ctx.i18n.onLocaleChange(() => {
      remove();
      remove = words();
    });
  }
};
export {
  plugin_default as default
};
