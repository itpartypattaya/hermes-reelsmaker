# ruff: noqa: E501  the scripts for the page are kept in one piece
"""The Studio in a real browser, on the page of `server.py`.

    python studio/mock/check.py ADDRESS light|dark|hand|trouble|calm|settle|life [--shots FOLDER]

light, dark: every state, mode and tab at five sizes: nothing sticks out, no small text or
buttons. The light run is in Russian, the dark one in English.
hand: what a person does with the mouse, the keys and files, read back from the project.
trouble: a bad link and bad files, somebody else's edit, a lost connection, a closed screen, a
busy agent.
calm: the player while a render goes on, a slow video, errors of the server, a deleted reel.
settle: a name settled for all its places, files that did not come by their links, "Undo" right
after a slider, "Cancel" of a work that has just ended, the first look at a busy machine.
life: what real reels are like: a long instruction with a list and a link, hidden captions, long
names, one clip and thirty; every tab at six sizes, light in Russian and dark in English.
Playwright with Chrome is needed.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

from playwright.sync_api import TimeoutError as Late
from playwright.sync_api import sync_playwright

LAYOUT = """()=>{const s=document.querySelector('.reel-studio .studio'),R=s.getBoundingClientRect(),out=[]
const vis=e=>{const r=e.getBoundingClientRect();return r.width&&r.height&&getComputedStyle(e).visibility!=='hidden'}
for(const e of s.querySelectorAll('.insp'))if(e.scrollWidth>e.clientWidth+1)out.push('insp overflow '+e.scrollWidth+'>'+e.clientWidth)
if(document.documentElement.scrollWidth>innerWidth+1)out.push('page overflow')
const body=s.querySelector('.st-body');if(body.scrollWidth>body.clientWidth+1)out.push('body overflow '+body.scrollWidth+'>'+body.clientWidth)
const tabs=s.querySelector('.tabs');if(tabs&&tabs.scrollWidth>tabs.clientWidth+1)out.push('tabs overflow '+tabs.scrollWidth+'>'+tabs.clientWidth)
for(const e of s.querySelectorAll('button,.mono,h3,.t,.why,p,label')){if(!vis(e)||e.closest('.scroll,.pl,.shot'))continue
 const r=e.getBoundingClientRect();if(r.right>R.right+1||r.left<R.left-1)out.push('outside: '+(e.textContent||e.ariaLabel).slice(0,30))
 if(e.scrollWidth>e.clientWidth+2&&getComputedStyle(e).display!=='inline'&&!e.closest('.st-title')&&!e.matches('.play,.sq,.big,.chip'))out.push('clipped: '+e.className+' '+e.textContent.slice(0,30)+' '+e.scrollWidth+'>'+e.clientWidth)}
const w=document.createTreeWalker(s,4);while(w.nextNode()){const t=w.currentNode;if(!t.data.trim()||t.parentElement.closest('.pl,.offstage'))continue
 const f=parseFloat(getComputedStyle(t.parentElement).fontSize);if(f<12)out.push('small '+f+' '+t.data.slice(0,20))}
const min=document.querySelector('[data-touch]')?44:24;for(const b of s.querySelectorAll('button')){if(!vis(b)||b.closest('.scroll')||b.matches('.link,.chip,.gone'))continue
 const r=b.getBoundingClientRect();if(r.height<min-.5||r.width<min-.5)out.push('target '+Math.round(r.width)+'x'+Math.round(r.height)+' '+(b.ariaLabel||b.textContent).slice(0,24))}
if(/\\b(did|notes|refused|errors|links|steps|now|why|scenes|phases)\\.|undefined|NaN|\\[object/.test(s.innerText))out.push('raw text: '+s.innerText.match(/.{0,20}(\\b(did|notes|refused|errors|links|steps|now|why|scenes|phases)\\.|undefined|NaN|\\[object).{0,20}/)[0])
return [...new Set(out)]}"""
# the frame number that the picture carries as 12 blocks, read from the video itself
SHOWN = """()=>{const v=document.querySelector('.pl[data-live] video');if(!v||getComputedStyle(v).visibility==='hidden')return null
const c=document.createElement('canvas');c.width=270;c.height=480;const x=c.getContext('2d');x.drawImage(v,0,0,270,480);let n=0
for(let i=0;i<12;i++)n=n*2+(x.getImageData(45+i*15+7,447,1,1).data[1]>128?1:0);return n}"""

# the logo on the final card (top, bottom, left, width) and the words there (top, bottom)
CARD = """()=>{const g=document.querySelector('.pl[data-live] .gr'),r=e=>e.getBoundingClientRect()
const l=r(g.querySelector('img')),w=document.createTreeWalker(g,4),t=[];while(w.nextNode())if(/Сохрани|рецепт/.test(w.currentNode.data))t.push(r(w.currentNode.parentElement))
return [[l.top,l.bottom,l.left,l.width],[Math.min(...t.map(b=>b.top)),Math.max(...t.map(b=>b.bottom))]]}"""

# how well the text of an element stands out from what is really behind it: 1 is not at all, 21 most
CONTRAST = """q=>{const x=document.createElement('canvas').getContext('2d',{willReadFrequently:true}),all=[]
let e=document.querySelector(q);const text=getComputedStyle(e).color
for(;e;e=e.parentElement)all.unshift(getComputedStyle(e).backgroundColor)
const lum=()=>[...x.getImageData(0,0,1,1).data].slice(0,3).map(v=>(v/=255)<=.04045?v/12.92:((v+.055)/1.055)**2.4).reduce((s,v,i)=>s+v*[.2126,.7152,.0722][i],0)
const put=c=>{x.fillStyle=c;x.fillRect(0,0,1,1)};['white',...all].forEach(put);const back=lum();put(text);const front=lum()
return (Math.max(back,front)+.05)/(Math.min(back,front)+.05)}"""

ASK = ".ask textarea"

failed: list[str] = []


def ok(name: str, good, info="") -> None:
    print("OK  " if good else "FAIL", name, info if not good or info else "", flush=True)
    if not good:
        failed.append(name)


class Bench:
    def __init__(self, address: str, browser, shots: Path | None):
        self.address, self.browser, self.shots, self.errors = address, browser, shots, []

    def ask(self, path: str, body=None):
        data = None if body is None else json.dumps(body).encode()
        head = {"content-type": "application/json"}
        with urllib.request.urlopen(
            urllib.request.Request(self.address + path, data, head), timeout=60
        ) as answer:
            return json.load(answer)

    def reel(self, base: bool = True) -> str:
        return self.ask(f"/mock/demo?base={str(base).lower()}", {})["id"]

    def look(self, reel: str) -> dict:
        return self.ask(f"/api/plugins/hermes-reelsmaker/reel/{reel}")["reel"]

    def page(
        self,
        reel: str = "",
        view="panel",
        size=(1304, 825),
        more="",
        touch=False,
        held="",
        seen=True,
    ):
        """`held`: what comes only after eight seconds."""
        context = self.browser.new_context(
            viewport={"width": size[0], "height": size[1]}, has_touch=touch, is_mobile=touch
        )
        if held:
            wait = "setTimeout(()=>real(...all).then(done,fail),8000)"
            held = f"/api/plugins/hermes-reelsmaker{held}"
            context.add_init_script(
                "const real=window.fetch.bind(window);window.fetch=(...all)=>all[0]==="
                f"{json.dumps(held)}?new Promise((done,fail)=>{wait}):real(...all)"
            )
        page = context.new_page()
        page.set_default_timeout(5000)
        page.on("pageerror", lambda error: self.errors.append(str(error)[:300]))
        page.goto(f"{self.address}/?view={view}&reel={reel}{more}")
        if seen:
            page.wait_for_selector(".reel-studio")
        return page

    def shot(self, page, name: str) -> None:
        if self.shots:
            page.screenshot(path=str(self.shots / f"{name}.png"))


def poke(page) -> None:
    """The event that Hermes brings after a change: the screen looks at once."""
    page.evaluate("mock.events['plugin.hermes-reelsmaker.changed']?.({payload:{}})")


def open_reel(bench: Bench, page, reel: str) -> None:
    if page.evaluate("JSON.parse(localStorage['hermes.plugin.hermes-reelsmaker.reel'])") == reel:
        return
    page.click(".st-title")
    page.wait_for_timeout(300)  # the list is read again when it opens
    reels = bench.ask("/api/plugins/hermes-reelsmaker/reels")["reels"]
    page.locator(".menu button").nth([row["id"] for row in reels].index(reel)).click()


def layout(bench: Bench, theme: str) -> None:
    whole, bare = bench.reel(), bench.reel(base=False)
    empty = bench.ask("/api/plugins/hermes-reelsmaker/reels", {})["id"]
    working = {"state": "run", "percent": 40, "step": "picture"}
    states = {
        "empty": (empty, {}),
        "waiting": (bare, {}),
        "setup": (bare, {**working, "kind": "setup", "step": "downloading the speech model"}),
        "fetch": (bare, {**working, "kind": "fetch", "step": "downloading"}),
        "transcribe": (bare, {**working, "kind": "prepare", "step": "listening"}),
        "work": (bare, {**working, "kind": "draft", "ready": ["c6", "c1"]}),
        "draft": (whole, {}),
        "render": (whole, {**working, "kind": "final"}),
        "error": (whole, {"kind": "final", "state": "failed", "code": "error", "error": "x " * 90}),
        "stale": (whole, {}),
        "final": (whole, {}),
    }
    sizes = (
        ("panel", 1304, 825),
        ("panel", 1366, 700),
        ("page", 1440, 900),
        ("page", 800, 900),
        ("phone", 390, 664),
    )
    seen = bad = 0
    tongue = {"light": "ru", "dark": "en"}[theme]
    pages = [
        (
            f"{view}{w}x{h}",
            bench.page(whole, view, (w, h), f"&theme={theme}&lang={tongue}", touch=view == "phone"),
        )
        for view, w, h in sizes
    ]
    for phase, (reel, facts) in states.items():
        if phase == "stale":
            bench.ask(f"/mock/agent/{whole}", [{"op": "move", "clip": "c6", "after": "end"}])
        if phase == "final":
            bench.ask(f"/mock/base/{whole}/final", {})
        bench.ask(f"/mock/state/{reel}", facts)
        for name, page in pages:
            open_reel(bench, page, reel)
            poke(page)
            page.wait_for_selector(f".reel-studio[data-phase={phase}]")
            tabs = [("auto", "edit"), ("manual", "edit")]
            if phase in ("draft", "transcribe"):
                tabs += [("auto", tab) for tab in ("text", "brief", "files")]
            if phase == "empty":
                tabs = [("auto", "edit"), ("auto", "files")]
            for mode, tab in tabs:
                page.click(f"[data-mode={mode}]")
                page.click(f"[data-tab={tab}]")
                picks = [None]
                if phase == "draft" and mode == "manual":
                    picks += ["c1", "c6", "c2", "g1", "g2", "i1", "music"]
                for pick in picks:
                    if pick:
                        page.evaluate("id=>document.querySelector(`[data-id=${id}]`).click()", pick)
                    page.wait_for_timeout(60)
                    found = page.evaluate(LAYOUT)
                    seen += 1
                    if found:
                        bad += 1
                        print(f"     {name} {phase}/{mode}/{tab}/{pick}:", found[:5])
                    bench.shot(page, f"{theme}-{name}-{phase}-{mode}-{tab}-{pick or ''}")
    for _, page in pages:
        page.context.close()
    ok(f"{seen} screens stand well", not bad, f"{bad} with remarks")


def drag(page, selector: str, dx: float, at: float = 0.5, hold=None) -> str:
    page.locator(selector).first.scroll_into_view_if_needed()
    box = page.locator(selector).first.bounding_box()
    x, y = box["x"] + box["width"] * at, box["y"] + box["height"] / 2
    page.mouse.move(x, y)
    page.mouse.down()
    page.mouse.move(x + dx / 2, y, steps=4)
    page.mouse.move(x + dx, y, steps=4)
    said = page.locator("[data-hint]").inner_text()
    if hold:
        hold()
    page.mouse.up()
    page.wait_for_timeout(350)
    return said


def hand(bench: Bench) -> None:
    tracks(bench)
    reel = bench.reel()
    raw = lambda name: bench.ask(f"/mock/file/{reel}/{name}")  # noqa: E731
    order = lambda: [clip["id"] for clip in raw("clips")]  # noqa: E731
    page = bench.page(reel, "page", (1440, 900))
    page.wait_for_selector(".pl[data-live] video")
    page.click("[data-mode=manual]")
    before, rev = order(), raw("rev")
    said = drag(page, ".lane[data-l=clips] .blk[data-id=c3]", -700)
    ok(
        "a clip is moved by the mouse",
        order() != before and raw("rev") == rev + 1,
        f"{order()} | {said}",
    )
    ok("the hint names the place", "встанет" in said, said)
    ok(
        "the state says that the video is older",
        page.get_attribute(".reel-studio", "data-phase") == "stale",
    )
    bench.shot(page, "hand-moved")
    page.click("[data-act=undo]")
    page.wait_for_timeout(300)
    ok("one button undoes it, the version goes on", order() == before and raw("rev") == rev + 2)

    page.click(".blk[data-id=c1]")
    drag(page, ".blk[data-id=c1] .grip[data-e='1']", -20)
    trim = next(clip["trim"] for clip in raw("clips") if clip["id"] == "c1")
    ok("an edge is trimmed by the mouse", trim[0] == 0 and trim[1] < 0, str(trim))
    page.click(".insp [data-e='1'][aria-label='Закончить позже']")
    page.wait_for_timeout(300)
    again = next(clip["trim"] for clip in raw("clips") if clip["id"] == "c1")
    ok("and moved back by a button", again[1] == trim[1] + 6, str(again))

    was = raw("inserts")[0]["at"]
    said = drag(page, ".lane[data-l=inserts] .blk", 160)
    ok("an insert goes to another word", raw("inserts")[0]["at"] != was and "слово" in said, said)
    was = raw("scenes")[0]["at"]
    drag(page, ".lane[data-l=scenes] .blk[data-id=g1]", 200)
    ok("a title goes to another word", raw("scenes")[0]["at"] != was, str(raw("scenes")[0]["at"]))

    page.locator(".blk[data-id=music]").click(position={"x": 20, "y": 10})
    page.locator(".insp input[type=range]").focus()
    for _ in range(3):
        page.keyboard.press("ArrowLeft")
    rev = raw("rev")
    page.wait_for_timeout(1100)
    now = raw("music")["level"]
    ok("the music is quieter, by one edit", now == -25 and raw("rev") == rev + 1, str(now))

    bench.ask(f"/mock/agent/{reel}", [{"op": "set", "music": {"level": -50}}])
    page.wait_for_function(  # a page at rest asks for news every few seconds
        "document.querySelector('.insp input[type=range]').value === '-50'", timeout=15000
    )
    page.locator(".insp input[type=range]").focus()
    page.keyboard.press("ArrowRight")
    page.wait_for_timeout(1100)
    now = raw("music")["level"]
    ok("very quiet music goes on from where it is", now == -49, str(now))

    said = drag(page, ".lane[data-l=music] .blk", 160, at=0.02)
    began = raw("music").get("at", 0)
    ok(
        "the music comes in where it was dragged to",
        began > 0 and "0:" in said,
        f"{began} | {said}",
    )
    page.click(".insp [data-act=mute]")
    page.wait_for_timeout(300)
    ok("the music is taken out", not bench.look(reel)["music"])
    page.click("[data-act=undo]")
    page.wait_for_timeout(300)
    ok("and is back with its place", raw("music").get("at") == began, str(raw("music")))

    ruler = page.locator(".ruler").bounding_box()
    page.mouse.click(ruler["x"] + ruler["width"] * 0.985, ruler["y"] + 6)
    page.wait_for_timeout(300)
    logo, words = page.evaluate(CARD)
    ok(
        "on the card the logo stands above the words",
        logo[3] and logo[1] <= words[0],
        f"{logo} {words}",
    )

    page.click(".snip[data-id=c2]")
    page.click("[data-act=restore]")
    page.wait_for_timeout(300)
    ok("a cut piece returns", all(piece["id"] != "c2" for piece in raw("dropped")))
    count = len(order())
    page.click(".lane[data-l=clips] .blk[data-id=c6]")
    page.click("[data-act=cut]")
    page.wait_for_timeout(300)
    ok("a clip is cut out", len(order()) == count - 1)

    was, first = order(), order()[0]
    page.locator(f".blk[data-id={first}]").focus()
    page.keyboard.press("ArrowRight")
    page.wait_for_timeout(400)
    focus = page.evaluate("document.activeElement.dataset.id")
    ok(
        "the keys move a clip and stay on it",
        order() != was and focus == first,
        f"{order()} {focus}",
    )
    authors = {row["by"] for row in bench.look(reel)["history"][:6]}
    ok("the versions are signed by the person", authors == {"person"}, str(authors))
    ok("nothing sticks out after the edits", not page.evaluate(LAYOUT), str(page.evaluate(LAYOUT)))

    # the old video in the new order: the frame seen is the frame of the source the project names
    good, tried = 0, 0
    now = bench.look(reel)
    for part in (0.1, 0.35, 0.6, 0.85, 0.2):
        ruler = page.locator(".ruler").bounding_box()
        page.mouse.click(ruler["x"] + ruler["width"] * part, ruler["y"] + 6)
        page.wait_for_timeout(350)
        shown = page.evaluate(SHOWN)
        length = now["length"]
        frame = round(part * (length - 1))
        piece = next((p for p in now["clips"] if p["at"] <= frame < p["at"] + p["n"]), None)
        if piece is None:
            continue
        source = piece["first"] + frame - piece["at"]
        had = any(
            old["src"] == piece["src"] and old["first"] + 3 <= source < old["first"] + old["n"] - 3
            for old in now["video"]["pieces"]
        )
        gap = page.locator(".pl[data-live] img").count() == 1
        tried += 1
        good += abs(shown - source) <= 2 if had and shown is not None else not had and gap
    ok(
        "before the update the player shows the frames of the new order",
        tried == 5 and good == tried,
        f"{good} of {tried}",
    )

    page.click(".trans .play")
    start = page.locator(".trans .mono b").inner_text()
    page.wait_for_timeout(1500)
    ok("it plays", page.locator(".trans .mono b").inner_text() != start)
    page.click(".trans .play")

    page.click("[data-tab=text]")
    page.locator(".w").nth(2).click()  # chosen, and said now: the player goes there
    page.wait_for_selector(".w[data-sel][data-on]")
    contrast = page.evaluate(CONTRAST, ".w[data-sel][data-on]")
    ok("the chosen word is readable", contrast > 4.5, f"{contrast:.1f}")
    page.click(".note .btn")
    ok("the next doubtful word is shown", page.locator(".w[data-sel][data-doubt]").count() == 1)
    page.click(".pop [data-act=listen]")
    page.wait_for_timeout(1200)
    at = page.evaluate("[...document.querySelectorAll('video')].map(v=>[v.paused,v.currentTime])")
    ok("the word can be listened to", at and not at[0][0] and at[0][1] > 0.5, str(at))
    page.click(".trans .play")
    ok("the captions stand well", not page.evaluate(LAYOUT), str(page.evaluate(LAYOUT)))

    page.click("[data-mode=manual]")
    page.click("[data-act=update]")
    page.wait_for_selector(".reel-studio[data-phase=render]")
    page.wait_for_selector(".reel-studio[data-phase=draft]", timeout=20000)
    ok("the draft is updated", bench.look(reel)["video"]["current"])
    page.click("[data-act=final]")
    page.wait_for_selector(".reel-studio[data-phase=final]", timeout=20000)
    page.hover("[data-act=download]")
    page.evaluate("document.querySelector('[data-act=download]').disabled=true")
    contrast = page.evaluate(CONTRAST, "[data-act=download]")
    page.evaluate("document.querySelector('[data-act=download]').disabled=false")
    ok("a busy button is readable under the mouse", contrast > 4.5, f"{contrast:.1f}")
    with page.expect_download() as given:
        page.click("[data-act=download]")
    size = bench.look(reel)["final"]["size"]
    got = Path(given.value.path()).stat().st_size
    ok("the reel is downloaded whole", got == size, f"{given.value.suggested_filename} {got}")

    page.click("[data-tab=files]")
    bench.ask("/mock/lacks", {"text": "about 450 MB from pypi.org"})
    content = hashlib.sha256(b"x").digest() * 80_000
    with tempfile.TemporaryDirectory() as folder:
        file = Path(folder) / "второй дубль.mp4"
        file.write_bytes(content)
        page.set_input_files("input[type=file]", str(file))
        page.wait_for_selector("[data-upload=libraries]")
        said = page.locator("[data-upload=libraries]").inner_text()
        page.click("[data-upload=libraries] [data-act=install]")
        page.wait_for_selector(".reel-studio[data-phase=setup]")
        page.wait_for_selector("[data-upload=done]", timeout=20000)
    ok(
        "without the libraries it is said what is missing, then all goes by itself",
        "450 МБ" in said,
    )
    source = bench.look(reel)["sources"][-1]
    ok(
        "a file is uploaded and numbered",
        source["number"] == 4 and source["size"] == len(content),
        str(source),
    )
    bench.shot(page, "hand-files")
    page.context.close()

    captions = bench.reel()
    page = bench.page(captions, "panel")
    page.wait_for_selector(".pl[data-live] video")
    # A word after the hook: under a hook there are no captions.
    clips = bench.look(captions)["clips"]
    clip = next(c["clip"] for c in clips if any(w["id"] == "w12" for w in c["words"]))
    fix = [{"op": "caption", "clip": clip, "words": ["w12"], "text": "Раз:"}]
    bench.ask(f"/mock/agent/{captions}", fix)
    poke(page)
    page.click("[data-mode=manual]")
    # The news brings a note above the tracks: measured before it, the press would hit "Play".
    page.wait_for_selector(".reel-studio[data-phase=stale] .man .note")
    ruler, now = page.locator(".ruler").bounding_box(), bench.look(captions)
    word = next(w for c in now["clips"] for w in c["words"] if w["id"] == "w12")
    there = ruler["x"] + ruler["width"] * (word["start"] + 3) / now["length"]
    page.mouse.click(there, ruler["y"] + 6)
    page.click("[data-mode=auto]")
    page.wait_for_timeout(500)
    seen = page.evaluate("[...document.querySelectorAll('.top2 .pl')].map(e=>e.innerText)")
    ok("a caption before and after", "Первая:" in seen[0] and "Раз:" in seen[1], str(seen))
    page.context.close()

    page = bench.page(bench.reel(), "panel")
    page.wait_for_selector(".shot img")
    page.click("[data-mode=manual]")
    page.locator(".ruler").click(position={"x": 2, "y": 6})
    page.click("[data-mode=auto]")
    page.wait_for_timeout(200)
    titles = page.evaluate("[...document.querySelectorAll('.top2 .pl')].map(e=>e.innerText)")
    old, new = "Почему ваш кофе", "Почему кофе"
    ok("before and after show one moment", old in titles[0] and new in titles[1], str(titles))
    page.locator(".shot").nth(1).click()
    page.wait_for_timeout(200)
    mark = page.input_value(ASK)
    page.keyboard.type("короче")
    page.locator(".shot").nth(2).click()
    page.wait_for_timeout(200)
    second = page.input_value(ASK)
    ok(
        "a press on a frame puts its mark into the line to the agent",
        mark[:2] == "0:" and mark[-1] == " ",
        mark,
    )
    ok(
        "the next mark replaces the first, the words stay",
        second.endswith("короче") and mark not in second,
        second,
    )
    page.evaluate(
        "([reel])=>mock.card({file:{path:'x',kind:'video',resolveUrl:async()=>''+'/none.mp4'},result:JSON.stringify({project:reel,work:{kind:'final',rev:3}}),fallback:'plain'})",
        [bench.reel(base=False)],
    )
    page.click(".rcard .btn")
    page.wait_for_selector(".reel-studio[data-phase=waiting]")
    ok("the card in the chat opens its own reel", True)
    page.context.close()


def talk(bench: Bench) -> None:
    """What is done without leaving the Studio: points, words of the captions, words to the agent."""
    reel = bench.reel()
    agent = lambda *edits: bench.ask(f"/mock/agent/{reel}", list(edits))  # noqa: E731
    agent({"op": "add_brief", "text": "Хук покороче. Музыка потише. Логотип в конце. До 40 секунд"})
    agent(
        {"op": "add_task", "quote": "Хук покороче", "check": "look"},
        {"op": "add_task", "quote": "Музыка потише", "check": "look", "state": "done"},
        {"op": "add_task", "quote": "Логотип в конце", "check": "look"},
        {"op": "add_task", "quote": "До 40 секунд", "check": "code", "state": "done"},
    )
    before = [task["id"] for task in bench.look(reel)["brief"]["tasks"][:-4]]
    agent(*({"op": "change_task", "task": name, "state": "skipped"} for name in before))
    b1, b2, b3, _ = (task["id"] for task in bench.look(reel)["brief"]["tasks"][-4:])
    page = bench.page(reel, "panel")
    points = lambda: bench.look(reel)["brief"]["tasks"][-4:]  # noqa: E731
    given = lambda: page.evaluate("mock.chats.given")  # noqa: E731
    row = lambda name: page.locator(f".list [data-task={name}]")  # noqa: E731
    score = lambda: page.locator("[data-tab=brief] .n").inner_text()  # noqa: E731

    def press(where, act: str) -> None:
        rev = bench.look(reel)["rev"]
        where.locator(f"[data-act={act}]").click()
        page.wait_for_function(
            "rev=>document.querySelector('.st-status').innerText.includes(`проект ${rev}`)",
            arg=rev + 1,
        )

    page.wait_for_selector("[data-act=points]")
    ok("the score counts the points", score() == "2/4", score())
    ok("a point without a mark is told so", "Агент не отметил" in row(b1).inner_text())
    page.click("[data-act=points]")
    page.wait_for_selector("[data-act=pointSkip]")
    # A mark is no edit of the reel: "Undo" below it would take back the last cut instead.
    ok("no Undo stands under the points", not page.locator("[data-act=undo]").count())
    bench.shot(page, "talk-points")
    press(row(b1), "pointDone")
    press(row(b2), "pointDone")
    press(row(b3), "pointSkip")
    told = [(task["state"], task.get("agreed")) for task in points()]
    ok(
        "the person marks the points",
        told == [("done", True), ("done", True), ("skipped", None), ("done", None)],
        str(told),
    )
    ok("what is not needed is not counted", score() == "3/3", score())
    ok("nothing is left to finish", not page.locator("[data-act=finishAll]").count())
    bench.shot(page, "talk-closed")
    press(row(b3), "pointBack")
    ok("a point can be opened again", points()[2]["state"] == "todo")

    row(b3).locator("[data-act=finish]").click()
    page.wait_for_function("mock.chats.given.length==1")
    page.click("[data-act=finishAll]")
    page.wait_for_function("mock.chats.given.length==2")
    first, second = (text for _, text in given())
    ok("the agent hears which point of which reel", reel in first and "«Логотип" in first, first)
    ok(
        "and that all the open ones are meant",
        reel in second and "«Логотип в конце»" in second,
        second,
    )

    page.click("[data-tab=text]")
    word = page.locator(".read .w").nth(1)
    old, key = word.inner_text(), word.get_attribute("data-word")
    word.click()
    page.fill(".fix input", "«Эспрессо»,")
    bench.shot(page, "talk-word")
    press(page.locator(".pop"), "saveWord")
    now = page.locator(f"[data-word='{key}']").inner_text()
    ok("a word is written anew in its place", now == "«Эспрессо»,", f"{old} > {now}")
    press(page.locator(".pop"), "hideWord")
    ok("and taken off the screen", not page.locator(f"[data-word='{key}']").count())
    page.click("[data-act=undo]")
    page.wait_for_selector(f"[data-word='{key}']")
    page.click("[data-act=undo]")
    page.wait_for_function(
        "([k,w])=>document.querySelector(`[data-word='${k}']`)?.innerText===w", arg=[key, old]
    )
    ok("two undos bring the word back", True)

    page.fill(ASK, "сделай музыку тише")
    page.press(ASK, "Shift+Enter")
    page.keyboard.type("и хук короче")
    ok("Shift and Enter begin a new line", len(given()) == 2)
    page.press(ASK, "Enter")
    page.wait_for_function("mock.chats.given.length==3")
    chat, text = given()[-1]
    ok(
        "a line goes to the chat beside, with the reel named",
        chat == "first" and text == f"Ролик {reel}: сделай музыку тише\nи хук короче",
        text,
    )
    page.wait_for_function(f"document.querySelector('{ASK}').value===''")
    said = page.locator(".say").inner_text()
    ok("it is told that it was sent", "Отправлено" in said, said)

    chats = lambda facts: page.evaluate("facts=>Object.assign(mock.chats,facts)", facts)  # noqa: E731
    idle = lambda: page.wait_for_function("!mock.busy.get()")  # noqa: E731

    def write(text: str) -> None:
        idle()
        page.fill(ASK, text)
        page.press(ASK, "Enter")

    chats({"broken": True})
    write("громче")
    page.wait_for_selector(".say[data-tone=bad]")
    told = page.locator(".say").inner_text()
    ok("a chat that does not open leaves the words in the line", page.input_value(ASK) == "громче")
    ok("and it is told that nothing was sent", "не отправлено" in told and len(given()) == 3, told)
    chats({"broken": False, "slow": 700})
    page.press(ASK, "Enter")
    page.wait_for_selector("[data-act=send][aria-label='Отправляю…']")
    page.press(ASK, "Enter")
    page.wait_for_function(f"document.querySelector('{ASK}').value===''")
    ok("two presses send it once", len(given()) == 4, str(given()[3:]))
    chats({"slow": 0, "seen": None})
    write("без чата")
    page.wait_for_function("mock.chats.given.length==5")
    ok("without a chat on the screen a new one is begun", given()[-1][0] == "", str(given()[-1]))
    page.evaluate(
        "mock.give=path=>path.endsWith('/chat')?{chat:'own'}:null;mock.chats.seen='first'"
    )
    write("в свой чат")
    page.wait_for_function("mock.chats.given.length==6")
    ok("the chat of the reel goes before the one beside", given()[-1][0] == "own")
    page.evaluate("mock.give=null")

    other = bench.reel()
    idle()
    page.locator("[data-tab=edit]").click()
    page.locator(".shot").nth(1).click()
    page.keyboard.type("недописано")
    first = page.input_value(ASK)
    open_reel(bench, page, other)
    page.wait_for_function(f"document.querySelector('{ASK}')?.value===''")
    open_reel(bench, page, reel)
    page.wait_for_function(f"document.querySelector('{ASK}')?.value.endsWith('недописано')")
    page.locator(".shot").nth(2).click()
    second = page.input_value(ASK)
    ok(
        "every reel keeps its unsent line, and a place in it gives way to the next",
        second.endswith("недописано") and second != first and second.count(":") == 2,
        second,
    )
    page.evaluate("mock.busy.set(true)")
    page.press(ASK, "Enter")
    page.wait_for_function("mock.chats.given.length==7")
    ok("the agent at work hears it too", given()[-1][1].endswith("недописано"))
    page.evaluate("mock.busy.set(false)")
    page.wait_for_function(f"document.querySelector('{ASK}').value===''")
    # A chat that is on the screen says yes before it listens: nobody is at work afterwards.
    page.evaluate("mock.chats.seen='';mock.chats.deaf=true")
    write("в пустоту")
    page.wait_for_selector(".say[data-tone=bad]", timeout=9000)
    told = page.locator(".say").inner_text()
    ok(
        "words that vanish on their way are kept, and it is told",
        "Не видно" in told and page.input_value(ASK) == "в пустоту",
        told,
    )
    page.context.close()

    page = bench.page(reel, "page", (1440, 900))
    page.evaluate("Object.assign(mock.chats,{seen:'',slow:2500})")
    page.fill(ASK, "с отдельной страницы")
    page.press(ASK, "Enter")
    page.wait_for_selector("#panel [data-act=send]", state="attached")
    going = page.evaluate("document.querySelector('#panel [data-act=send]').ariaLabel")
    ok("the panel knows that the words are on their way", going == "Отправляю…", going)
    page.wait_for_function("mock.chats.given.length==1")
    page.wait_for_function(f"document.querySelector('#panel {ASK}').value===''")
    left = page.evaluate("[mock.chats.panels,document.querySelectorAll('.reel-studio').length]")
    ok("from the page the Studio goes on beside the chat", left == [1, 1], str(left))
    page.context.close()

    page = bench.page(reel, "page", (1440, 900))
    page.evaluate("Object.assign(mock.chats,{seen:'',broken:true})")
    page.fill(ASK, "не дошло")
    page.press(ASK, "Enter")
    page.wait_for_selector(".say[data-tone=bad]")
    ok("on the page the words are kept as well", page.input_value(ASK) == "не дошло")
    page.context.close()


def words_under(reel: dict, scene: str) -> list[str]:
    item = next(each for each in reel["scenes"] if each["id"] == scene)
    words = [word for clip in reel["clips"] for word in clip["words"]]
    return [word["id"] for word in words if item["start"] <= word["start"] < item["end"]]


def tracks(bench: Bench) -> None:
    """A phone: a title keeps its words on the way, the finger moves the tracks, the cursor is seen."""
    reel = bench.reel()
    page = bench.page(reel, "panel", (390, 844), touch=True)
    page.wait_for_selector(".pl[data-live] video")
    page.click("[data-mode=manual]")
    held = [words_under(bench.look(reel), "g1")]
    page.locator(".blk[data-id=g1]").focus()
    for key in ["ArrowRight"] * 5 + ["ArrowLeft"] * 5:
        rev = bench.look(reel)["rev"]
        page.keyboard.press(key)
        page.wait_for_function(
            "rev=>document.querySelector('.st-status').innerText.includes(`проект ${rev}`)",
            arg=rev + 1,
        )
        held.append(words_under(bench.look(reel), "g1"))
    ok(
        "a title goes over a cut and back with all its words",
        {len(words) for words in held} == {5} and held[0] == held[-1] and held[5][0] == "w6",
        str(held),
    )
    drag(page, ".blk[data-id=g1]", 330)
    held = words_under(bench.look(reel), "g1")
    ok("a title dropped at the very end stops where all of it fits", len(held) == 5, str(held))

    for _ in range(2):
        page.click("[aria-label=Крупнее]")
    left = "document.querySelector('.scroll').scrollLeft"
    finger = page.context.new_cdp_session(page)
    for lane in ("voice", "text", "music"):
        page.locator(f".lane[data-l={lane}]").evaluate("e=>e.scrollIntoView({block:'center'})")
        page.evaluate(f"void ({left}=200)")
        box, view = (
            page.locator(f".lane[data-l={lane}]").bounding_box(),
            page.locator(".scroll").bounding_box(),
        )
        # the music fills its track from the beginning to the end: a block goes with the finger
        x, y = view["x"] + view["width"] / 2, box["y"] + box["height"] / 2
        touches = [("touchStart", 0), *(("touchMove", 10 * i) for i in range(1, 13))]
        for kind, by in touches:
            points = [{"x": x - by, "y": y}]
            finger.send("Input.dispatchTouchEvent", {"type": kind, "touchPoints": points})
            page.wait_for_timeout(16)
        finger.send("Input.dispatchTouchEvent", {"type": "touchEnd", "touchPoints": []})
        moved = page.evaluate(left) - 200
        ok(f"the finger on {lane}", moved == 0 if lane == "music" else moved > 60, str(moved))
        page.wait_for_timeout(300)

    page.evaluate(f"void ({left}=0)")
    page.locator(".ruler").click(position={"x": 4, "y": 6})
    page.click(".trans .play")
    seen = """()=>{const h=document.querySelector('.tl .head').getBoundingClientRect(),b=document.querySelector('.scroll').getBoundingClientRect();return h.left>=b.left-2&&h.left<=b.right+2}"""
    looks, turned = [], 0
    for _ in range(70):
        looks.append(page.evaluate(seen))
        turned = max(turned, page.evaluate(left))
        page.wait_for_timeout(100)
    ok(
        "the cursor stays in view while it plays",
        all(looks) and turned > 100,
        f"{looks.count(False)} {turned}",
    )
    page.evaluate(f"void ({left}=0)")
    page.wait_for_timeout(700)
    ok("tracks moved away by hand stay there", page.evaluate(left) == 0, str(page.evaluate(left)))
    bench.shot(page, "hand-tracks")
    page.context.close()


def no_files(bench: Bench) -> None:
    """A link that gave nothing, an empty file and a damaged one: each is called by its name."""
    reel = bench.ask("/api/plugins/hermes-reelsmaker/reels", {})["id"]
    told = {"refused": ["cake.mp4: This is a folder."], "taken": [], "code": "folder"}
    bench.ask(f"/mock/state/{reel}", {"kind": "fetch", "state": "done", **told})
    page = bench.page(reel, "panel")
    page.wait_for_selector(".reel-studio[data-phase=error] .note")
    said = page.locator(".note").inner_text()
    ok(
        "a link that gave nothing is told with its reason",
        "не скачался" in said and "папку" in said,
        said,
    )
    ok("and there is a place for the files", page.locator(".dropz .btn").is_visible())
    ok("it stands well", not page.evaluate(LAYOUT), str(page.evaluate(LAYOUT)))
    bench.shot(page, "trouble-link")
    page.set_input_files(
        "input[type=file]", files=[{"name": "пусто.mp4", "mimeType": "video/mp4", "buffer": b""}]
    )
    said = page.locator(".say").inner_text()
    ok("an empty file is called empty", "«пусто.mp4» пустой" in said, said)
    page.click(".say [aria-label=Закрыть]")
    for code, words in (("damaged", "повреждённым"), ("not_opened", "не открывается")):
        page.evaluate(
            "code=>void (mock.give=path=>path.endsWith('/end')&&{refused:{code,text:''}})", code
        )
        file = {"name": f"{code}.mp4", "mimeType": "video/mp4", "buffer": code.encode() * 500}
        page.set_input_files("input[type=file]", files=[file])
        page.wait_for_selector(f"[data-upload=failed]:has-text('{code}')")
        said = page.locator(f"[data-upload=failed]:has-text('{code}')").inner_text()
        ok(f"a file is called {code}", words in said and "нужно видео" not in said, said)
    page.evaluate("mock.give=null")
    page.set_input_files("input[type=file]", files=[file])
    page.wait_for_selector("[data-upload=done]")
    page.wait_for_selector(".reel-studio[data-phase=waiting]")
    ok("a file from here lets the reel go on", True)
    page.context.close()


WARM = """() => {
  const img = document.querySelector('.man-pl .pl > img'), video = document.querySelector('.man-pl video')
  const seen = getComputedStyle(video).visibility === 'visible' ? video : img
  const one = Object.assign(document.createElement('canvas'), { width: 1, height: 1 }).getContext('2d')
  one.drawImage(seen, 0, 0, 1, 1)
  const [r, , b] = one.getImageData(0, 0, 1, 1).data
  return { seen: seen.tagName, warm: r - b }
}"""


# Moments at which the picture stood black: neither the video nor a still of it was there.
BLACK = """() => {
  window.black = 0
  const look = () => {
    const img = document.querySelector('.man-pl .pl > img'), video = document.querySelector('.man-pl video')
    if (!img?.naturalWidth && getComputedStyle(video).visibility !== 'visible') window.black++
    requestAnimationFrame(look)
  }
  look()
}"""


def colour(bench: Bench) -> None:
    reel = bench.reel()
    raw = lambda name: bench.ask(f"/mock/file/{reel}/{name}")  # noqa: E731
    page = bench.page(reel, "page", (1440, 900))
    page.wait_for_selector(".pl[data-live] video")
    page.click("[data-mode=manual]")
    page.click(".blk[data-id=c1]")
    page.wait_for_timeout(600)
    before, rev = page.evaluate(WARM), raw("rev")
    ok("the video is shown while its colour is right", before["seen"] == "VIDEO", str(before))
    page.click(".colour summary")
    knob = page.locator(".colour input[type=range]").first
    page.wait_for_timeout(200)
    panel, first = page.locator(".man-top .insp").bounding_box(), knob.bounding_box()
    ok("the knobs open where they are seen", first["y"] + 60 < panel["y"] + panel["height"])
    knob.focus()
    page.evaluate(BLACK)
    for _ in range(4):
        page.keyboard.press("PageUp")
    page.wait_for_timeout(1000)
    own = next(clip.get("color") for clip in raw("clips") if clip["id"] == "c1")
    ok("a clip gets warmer, by one edit", own["warmth"] > 0 and raw("rev") == rev + 1, str(own))
    page.wait_for_function(f"({WARM})().seen === 'IMG'", timeout=15000)
    page.wait_for_timeout(1500)
    now = page.evaluate(WARM)
    ok(
        "the frame that stands is warmer at once",
        now["warm"] > before["warm"] + 10,
        f"{before} {now}",
    )
    ok("it is never black meanwhile", page.evaluate("window.black") == 0)
    ok("the panel stays open", page.locator(".colour[open]").count() == 1)
    bench.shot(page, "colour-clip")
    page.click(".trans .play")
    page.wait_for_timeout(500)
    ok("it is played as the video has it", page.evaluate(WARM)["seen"] == "VIDEO")
    page.click(".trans .play")
    page.click("[data-act=plain]")
    page.wait_for_timeout(600)
    ok("one button takes it back", all("color" not in clip for clip in raw("clips")))
    page.click("[data-act=whole]")
    ok("the whole reel has its own knobs", page.locator(".colour[data-of=reel]").count() == 1)
    if not page.locator(".colour[open]").count():
        page.click(".colour summary")
    page.click(".colour .tick input")
    page.wait_for_timeout(600)
    ok("the reel is corrected by itself", raw("color") == {"auto": True}, str(raw("color")))
    ok("no mark on the music", page.locator(".blk[data-id=music][data-chg]").count() == 0)
    bench.shot(page, "colour-reel")
    page.click(".colour .tick input")
    page.wait_for_timeout(600)
    ok("and is not when the mark is taken off", raw("color") is None, str(raw("color")))

    place = bench.look(reel)["inserts"][0]
    middle = (place["start"] + place["end"]) / 2 / bench.look(reel)["length"]
    ruler = page.locator(".ruler").bounding_box()
    page.click(".blk[data-id=i1]")
    page.mouse.click(ruler["x"] + ruler["width"] * middle, ruler["y"] + 6)
    page.wait_for_timeout(600)
    before = page.evaluate(WARM)
    ok("an insert is shown by the video too", before["seen"] == "VIDEO", str(before))
    if not page.locator(".colour[open]").count():
        page.click(".colour summary")
    knob = page.locator(".colour[data-of=i1] input[type=range]").first
    knob.focus()
    for _ in range(4):
        page.keyboard.press("PageUp")
    page.wait_for_function(f"({WARM})().seen === 'IMG'", timeout=15000)
    page.wait_for_timeout(1500)
    now = page.evaluate(WARM)
    ok("and its new colour on a pause", now["warm"] > before["warm"] + 10, f"{before} {now}")
    rev = raw("rev")
    knob.focus()
    page.keyboard.press("PageDown")
    page.keyboard.press("Escape")
    page.wait_for_timeout(1000)
    ok("what a key has set is saved though Escape follows", raw("rev") == rev + 1)


def trouble(bench: Bench) -> None:
    no_files(bench)
    reel = bench.reel()
    raw = lambda name: bench.ask(f"/mock/file/{reel}/{name}")  # noqa: E731
    page = bench.page(reel, "page", (1440, 900))
    page.wait_for_selector(".pl[data-live] video")
    page.click("[data-mode=manual]")
    posts = lambda: page.evaluate("mock.asked.filter(each=>each.includes('/edit')).length")  # noqa: E731

    agent = [{"op": "trim", "clip": "c3", "trim": [0, -60]}]
    drag(
        page,
        ".lane[data-l=clips] .blk[data-id=c3]",
        -700,
        hold=lambda: bench.ask(f"/mock/agent/{reel}", agent),
    )
    page.wait_for_timeout(400)
    clips = raw("clips")
    said = page.locator(".say").inner_text()
    ok(
        "a drag over somebody else's edit changes nothing",
        [c["id"] for c in clips][-1] == "c3" and clips[-1]["trim"] == [0, -60],
    )
    ok("the person is told, with the new version", str(raw("rev")) in said, said)
    ok("the edit is not repeated by itself", posts() == 1, str(posts()))
    width = page.evaluate(
        "[document.querySelector('.blk[data-id=c3]').getBoundingClientRect().width,document.querySelector('.lanes').getBoundingClientRect().width]"
    )
    now = bench.look(reel)
    n = next(clip["n"] for clip in now["clips"] if clip["clip"] == "c3")
    ok(
        "the screen shows the edit of the other",
        abs(width[0] / width[1] - n / now["length"]) < 0.01,
        str(width),
    )
    drag(page, ".lane[data-l=clips] .blk[data-id=c3]", -700)
    ok("made again by hand it goes through", raw("clips")[-1]["id"] != "c3")

    # a refused level of the music does not come back by itself when the slider is left
    page.locator(".blk[data-id=music]").click(position={"x": 20, "y": 10})
    page.locator(".insp input[type=range]").focus()
    page.keyboard.press("ArrowLeft")
    bench.ask(f"/mock/agent/{reel}", [{"op": "trim", "clip": "c3", "trim": [0, -50]}])
    page.wait_for_timeout(1000)
    page.locator(".ruler").focus()
    page.keyboard.press("ArrowRight")
    page.wait_for_timeout(500)
    ok("a refused level is not sent again", raw("music")["level"] == -22, str(raw("music")))
    ok("the keys wind the reel", page.locator(".trans .mono b").inner_text() != "0:00")

    # a slow look that was asked before an edit does not bring the old version back
    page.evaluate("mock.slow=1500")
    poke(page)
    page.wait_for_timeout(100)
    page.evaluate("mock.slow=0")
    rev = raw("rev")
    drag(page, ".lane[data-l=clips] .blk[data-id=c3]", 700)
    page.wait_for_timeout(1700)
    ok(
        "a slow answer does not bring the old version back",
        f"проект {rev + 1}" in page.locator(".st-status").inner_text(),
        f"{rev} {raw('rev')} {page.locator('.st-status').inner_text()} {[c['id'] for c in raw('clips')]}",
    )

    # an edit of one reel answered when another is open already
    other = bench.reel(base=False)
    page.evaluate("void (mock.late=path=>path.endsWith('/edit')&&800)")
    page.click("[data-act=undo]")
    open_reel(bench, page, other)
    page.wait_for_timeout(1300)
    now = page.get_attribute(".reel-studio", "data-phase")
    ok("the answer about one reel is not shown in another", now == "waiting", now)
    page.evaluate("mock.late=null")
    open_reel(bench, page, reel)
    page.wait_for_selector(".pl[data-live] video")

    page.evaluate("void (mock.lose=path=>path.endsWith('/edit'))")
    rev = raw("rev")
    drag(page, ".lane[data-l=clips] .blk[data-id=c1]", 500)
    page.wait_for_timeout(400)
    ok(
        "a lost answer is said and not sent twice",
        raw("rev") == rev + 1 and "прерв" in page.locator(".say").inner_text(),
    )
    ok(
        "after it the screen shows what is true",
        f"проект {rev + 1}" in page.locator(".st-status").inner_text(),
    )
    page.evaluate("mock.lose=null")

    page.evaluate("mock.broken=true")
    poke(page)
    page.wait_for_function(
        "document.querySelector('.st-status').innerText.includes('Нет связи')", timeout=9000
    )
    rev = raw("rev")
    drag(page, ".lane[data-l=clips] .blk[data-id=c1]", -500)
    ok(
        "without a connection nothing is edited",
        raw("rev") == rev and page.locator("[data-act=undo]").is_disabled(),
    )
    ok("the last picture stays", page.locator(".pl[data-live] video").count() == 1)
    bench.shot(page, "trouble-offline")
    page.evaluate("mock.broken=false")
    page.click(".note .btn")
    page.wait_for_function("!document.querySelector('.st-status').innerText.includes('Нет связи')")
    ok("it connects again", True)

    drag(
        page,
        ".lane[data-l=clips] .blk[data-id=c1]",
        -500,
        hold=lambda: page.evaluate("mock.busy.set(true)"),
    )
    ok("a block in the hand is not dropped into the agent's work", raw("rev") == rev)
    drag(page, ".lane[data-l=clips] .blk[data-id=c1]", -500)
    ok("while the agent answers the tracks are closed", raw("rev") == rev)
    page.evaluate("mock.busy.set(false)")

    bare = bench.reel(base=False)
    facts = {
        "kind": "draft",
        "state": "run",
        "percent": 45,
        "step": "picture",
        "ready": ["c6", "c1"],
    }
    bench.ask(f"/mock/state/{bare}", facts)
    page.evaluate(
        "id=>localStorage.setItem('hermes.plugin.hermes-reelsmaker.reel',JSON.stringify(id))", bare
    )
    page.evaluate("localStorage.setItem('hermes.plugin.hermes-reelsmaker.mode','\"auto\"')")
    page.evaluate("mock.close()")
    picture = "()=>[document.querySelector('.now')?.innerText,document.querySelectorAll('.shot').length,document.querySelectorAll('.ghost').length,document.querySelectorAll('.steps [data-s=ok]').length]"
    seen = []
    for _ in range(2):
        page.goto(f"{bench.address}/?view=page")
        page.wait_for_selector(".reel-studio[data-phase=work] .shot")
        page.wait_for_timeout(300)
        seen.append(page.evaluate(picture))
        bench.shot(page, "trouble-work")
    ok(
        "after a restart the work looks the same",
        seen[0] == seen[1] and seen[0][1] == 2 and seen[0][2] > 0,
        str(seen),
    )
    page.click(".st-foot .btn")
    page.wait_for_selector(".reel-studio[data-phase=waiting]")
    ok("the work is stopped", True)

    page.locator(".st-title").focus()
    page.keyboard.press("Enter")
    page.wait_for_timeout(300)
    page.keyboard.press("ArrowDown")
    chosen = page.evaluate("document.activeElement.getAttribute('role')")
    raw_words = page.evaluate(LAYOUT)
    page.keyboard.press("Escape")
    back = page.evaluate("document.activeElement.className")
    ok("the list of reels works by the keys", (chosen, back) == ("menuitem", "st-title"), back)
    ok("the list speaks in words", not raw_words, str(raw_words))

    # the very first visit: no reel, no libraries, and the setup fails once
    bench.ask("/mock/lacks", {"text": "about 450 MB from pypi.org"})
    page.goto(f"{bench.address}/?view=page&none=1")
    page.wait_for_selector(".empty h2")
    file = {"name": "первое.mp4", "mimeType": "video/mp4", "buffer": b"film" * 5000}
    page.set_input_files("input[type=file]", files=[file])
    page.wait_for_selector("[data-upload=libraries] [data-act=install]")
    fresh = page.evaluate("JSON.parse(localStorage['hermes.plugin.hermes-reelsmaker.reel'])")
    broken = {"kind": "setup", "state": "failed", "error": "no network", "code": "error"}
    bench.ask(f"/mock/state/{fresh}", broken)
    poke(page)
    page.wait_for_selector(".reel-studio[data-phase=error]")
    page.click("[data-tab=edit]")
    said = page.locator(".note").inner_text()
    page.click(".note [data-act=install]")
    page.wait_for_selector(".reel-studio[data-phase=setup]")
    page.click("[data-tab=files]")
    page.wait_for_selector("[data-upload=done]", timeout=20000)
    ok("the first file waits for the setup, also after it has failed", "450 МБ" in said, said)

    nobody = bench.ask("/api/plugins/hermes-reelsmaker/reels", {})["id"]
    page.goto(f"{bench.address}/?view=page&reel={nobody}")
    page.wait_for_selector(".empty h2")
    ok("an empty reel asks for files", page.locator(".empty .btn").is_visible())
    page.evaluate("mock.lang.set('en')")
    ok("another language at once", "Send videos" in page.locator(".empty h2").inner_text())

    page.evaluate("mock.item('palette').data.run()")
    opened = page.locator("#panel .reel-studio").count()
    page.evaluate("mock.leave.forEach(act=>act())")
    page.wait_for_timeout(200)
    left = page.locator("#panel .reel-studio").count()
    ok(
        "a plugin that is reloaded takes its panel away",
        (opened, left) == (1, 0),
        f"{opened} {left}",
    )
    page.context.close()


# how often the player has begun anew: the video started or stopped, the graphics drawn from nothing
WATCH = """()=>{const n=globalThis.seen={play:0,pause:0,drawn:0},P=HTMLMediaElement.prototype
for(const k of ['play','pause']){const real=P[k];P[k]=function(){n[k]++;return real.call(this)}}
for(const e of document.querySelectorAll('.pl[data-live] .gr'))new MutationObserver(()=>n.drawn++).observe(e,{childList:true})}"""


def calm(bench: Bench) -> None:
    for act in (player, slow_video, late_pictures, recovered, server_error, deleted):
        try:
            act(bench)
        except Late as error:
            ok(act.__name__, False, " ".join(str(error).split())[:300])


def player(bench: Bench) -> None:
    reel = bench.reel()
    page = bench.page(reel, "page", (1440, 900))
    page.wait_for_selector(".pl[data-live] video")
    going = {"kind": "final", "state": "run", "rev": bench.look(reel)["rev"], "step": "picture"}
    bench.ask(f"/mock/state/{reel}", {**going, "percent": 5, "ready": []})
    poke(page)
    page.wait_for_selector(".reel-studio[data-phase=render]")
    page.evaluate(WATCH)
    page.click(".trans .play")
    page.wait_for_timeout(300)
    said = set()
    for percent in range(10, 60, 10):
        bench.ask(f"/mock/state/{reel}", {**going, "percent": percent, "ready": []})
        page.wait_for_timeout(1000)
        said.add(page.locator(".note b").inner_text())
    seen = page.evaluate(
        "({...seen,at:document.querySelector('.pl[data-live] video').currentTime})"
    )
    ok(
        "while a render goes on the player plays on",
        (seen["play"], seen["pause"], seen["drawn"]) == (1, 0, 0) and seen["at"] > 3,
        str(seen),
    )
    ok("and the percent goes on", len(said) >= 4, str(said))
    bench.shot(page, "calm-render")
    bench.ask(f"/mock/state/{reel}", {**going, "state": "stopped"})
    poke(page)
    page.wait_for_selector(".reel-studio[data-phase=draft]")
    seen = page.evaluate("seen")
    ok("its end does not begin the player anew", (seen["play"], seen["drawn"]) == (1, 0), str(seen))

    # the agent sends the whole track again to make it quieter
    song = {"op": "add_source", "file": "sources/song.mp3", "kind": "music", "frames": 900}
    bench.ask(f"/mock/agent/{reel}", [{**song, "sha256": "d" * 64}])
    track = bench.ask(f"/mock/file/{reel}/sources")[-1]["id"]
    for level in (-20, -31):
        music = {"op": "set", "music": {"src": track, "level": level}}
        bench.ask(f"/mock/agent/{reel}", [music])
    poke(page)
    page.wait_for_selector(".reel-studio[data-phase=stale]")
    said = page.locator(".chg").inner_text()
    ok("quieter music is called so", "-31" in said and "Добавлена" not in said, said)

    page.context.close()


def slow_video(bench: Bench) -> None:
    """The old one is on the screen while the new one is on its way, and can be wound."""
    reel = bench.reel()
    page = bench.page(reel, "page", (1440, 900))
    page.wait_for_selector(".pl[data-live] video")
    old = page.evaluate("document.querySelector('.pl[data-live] video').src")
    alive = "url=>fetch(url).then(()=>true,()=>false)"
    page.evaluate("void (mock.late=path=>path.includes('/video/')&&4000)")
    bench.ask(f"/mock/agent/{reel}", [{"op": "move", "clip": "c6", "after": "end"}])
    bench.ask(f"/mock/base/{reel}/base", {})
    poke(page)
    page.wait_for_selector(".pl[data-live] .tag.old")
    page.wait_for_timeout(3000)
    now = page.evaluate("document.querySelector('.pl[data-live] video').src")
    ok("the old video lives until the new one has come", now == old and page.evaluate(alive, old))
    page.wait_for_function(
        "old=>document.querySelector('.pl[data-live] video').src!==old", arg=old, timeout=9000
    )
    page.wait_for_timeout(2300)
    ok("then it is let go", not page.evaluate(alive, old))
    page.context.close()


def late_pictures(bench: Bench) -> None:
    """The machine is busy: the pictures come later by themselves, and nobody asks for a closed one."""
    reel = bench.reel()
    page = bench.page(reel, "panel")
    page.goto(f"{bench.address}/?view=panel&reel={reel}&open=0")
    page.evaluate(
        "void (mock.give=path=>path.includes('/stills')&&{pictures:{},late:path.split('want=')[1].split(',')},mock.item('palette').data.run())"
    )
    page.wait_for_selector(".shot")
    page.wait_for_timeout(2000)
    ok("no picture yet", page.locator(".shot .pl > img").count() == 0)
    page.evaluate("mock.give=null")
    page.wait_for_selector(".shot .pl > img", timeout=9000)
    ok("a late picture comes by itself", True)

    page.goto(f"{bench.address}/?view=panel&reel={reel}&open=0")
    page.evaluate(
        "void (mock.give=path=>path.includes('/stills')&&{refused:{code:'no_libraries',text:''}},mock.item('palette').data.run())"
    )
    page.wait_for_selector(".shot")
    page.wait_for_timeout(1000)
    none = page.locator(".shot .pl > img").count()
    page.evaluate("mock.give=null")
    page.wait_for_selector(".shot .pl > img", timeout=9000)
    ok("a picture refused for want of the libraries comes when they are here", none == 0, str(none))
    page.evaluate(
        "void (mock.give=path=>path.includes('/stills')&&{pictures:{},late:path.split('want=')[1].split(',')})"
    )
    page.click("[data-mode=manual]")
    ruler = page.locator(".ruler").bounding_box()
    page.mouse.click(ruler["x"] + ruler["width"] * 0.4, ruler["y"] + 6)
    page.wait_for_timeout(700)
    page.evaluate("mock.close()")
    count = "mock.asked.filter(each=>each.includes('/stills')).length"
    asked = page.evaluate(count)
    page.wait_for_timeout(6500)
    ok("a closed Studio asks for nothing", page.evaluate(count) == asked, str(asked))
    page.context.close()


def recovered(bench: Bench) -> None:
    """The reel went back to an older version: that is what the open screen shows."""
    reel = bench.reel()
    page = bench.page(reel, "page", (1440, 900))
    page.wait_for_selector(".pl[data-live] video")
    now = bench.ask(f"/mock/recover/{reel}", {})["rev"]
    poke(page)
    page.wait_for_timeout(1500)
    said = page.locator(".st-status").inner_text()
    ok("a recovered reel is shown", f"проект {now}" in said, f"{now} | {said}")
    page.context.close()


def server_error(bench: Bench) -> None:
    """The agent's side breaks over a question: it is not a lost connection."""
    reel = bench.reel()
    page = bench.page(reel, "page", (1440, 900))
    page.click("[data-tab=files]")
    page.evaluate("void (mock.fail=path=>path.includes('/upload/'))")
    file = {"name": "третье.mp4", "mimeType": "video/mp4", "buffer": b"film" * 5000}
    page.set_input_files("input[type=file]", files=[file])
    page.wait_for_selector("[data-upload=stumbled]")
    page.wait_for_selector("[data-upload=failed]", timeout=30000)
    said = page.locator("[data-upload=failed]").inner_text()
    ok("a broken server is named, and the upload ends", "на стороне агента" in said, said)
    bench.shot(page, "calm-upload")
    page.evaluate("mock.fail=null")
    page.set_input_files("input[type=file]", files=[file])
    page.wait_for_selector("[data-upload=done]")
    ok("the same file chosen again comes whole", True)
    page.evaluate("void (mock.fail=path=>path.startsWith('/reel/'))")
    poke(page)
    page.wait_for_function(
        "document.querySelector('.st-status').innerText.includes('стороне агента')", timeout=9000
    )
    said = page.locator(".st-status").inner_text()
    ok("nobody says that there is no connection", "Нет связи" not in said, said)
    bench.shot(page, "calm-server")
    page.evaluate("mock.fail=null")
    page.wait_for_function(
        "!document.querySelector('.st-status').innerText.includes('стороне агента')", timeout=9000
    )
    ok("it passes by itself", True)

    page.goto(f"{bench.address}/?view=panel&reel={reel}&open=0")
    page.evaluate("void (mock.fail=path=>path.includes('/video/'),mock.item('palette').data.run())")
    page.wait_for_selector("[data-failed=video] .link", timeout=30000)
    count = "mock.asked.filter(each=>each.includes('/video/')).length"
    tried = page.evaluate(count)
    page.wait_for_timeout(6500)
    ok("a video that cannot be read is not asked for ever", page.evaluate(count) == tried)
    page.evaluate("mock.fail=null")
    page.click("[data-mode=manual]")
    page.click(".lane[data-l=clips] .blk[data-id=c6]")
    page.click("[data-act=cut]")  # an edit takes the other messages away
    page.wait_for_selector(".reel-studio[data-phase=stale]")
    page.click("[data-failed=video] .link")
    page.wait_for_selector(".pl[data-live] video")
    ok("and comes when the person asks again", True)
    page.context.close()


def deleted(bench: Bench) -> None:
    page = bench.page(bench.reel(base=False), "panel")
    page.wait_for_selector(".shot img")
    page.evaluate(
        "()=>mock.card({file:{path:'x',kind:'video',resolveUrl:async()=>'/none.mp4'},result:JSON.stringify({project:'r-dead',work:{kind:'final',rev:3}}),fallback:'plain'})"
    )
    page.click(".rcard .btn")
    page.wait_for_selector(".empty h2")
    page.wait_for_timeout(1500)
    said = page.locator(".reel-studio:not(.reel-card)").inner_text()
    ok("the card of a deleted reel says so, and opens no other", "Этот ролик удалён" in said, said)
    ok("it stands well", not page.evaluate(LAYOUT), str(page.evaluate(LAYOUT)))
    bench.shot(page, "calm-deleted")
    page.click(".empty .btn")
    page.wait_for_selector(".st-foot")
    ok("the others are one press away", True)
    page.context.close()


def settle(bench: Bench) -> None:
    for act in (
        names,
        lost_links,
        undo_of_a_slider,
        undo_in_another_reel,
        stop_of_another,
        first_look,
    ):
        try:
            act(bench)
        except Late as error:
            ok(act.__name__, False, " ".join(str(error).split())[:300])


# Nothing is underlined in what was said about the zoom.
SETTLED = (
    "![...document.querySelectorAll('.w[data-doubt]')].some(e=>/зум|Zoom/.test(e.textContent))"
)


def names(bench: Bench) -> None:
    reel = bench.reel()
    bench.ask(f"/mock/say/{reel}", {"text": "Нужен зум. Снова зум. Скачай оттуда"})
    page = bench.page(reel, "panel")
    page.click("[data-tab=text]")
    page.click(".w[data-doubt]:has-text('зум')")
    said = page.locator(".pop").inner_text()
    ok("a word that may be a name is asked about once", "Zoom?" in said and "их 2" in said, said)
    ok("the question stands well", not page.evaluate(LAYOUT), str(page.evaluate(LAYOUT)))
    bench.shot(page, "settle-name")
    page.click("[data-act=isName]")
    page.wait_for_function(SETTLED, timeout=3000)
    written = page.locator(".read").inner_text()
    ok("one answer writes it in both places", "Нужен Zoom. Снова Zoom." in written, written[-300:])
    page.click("[data-tab=edit]")
    page.wait_for_selector(".chg:has-text('это название Zoom')")
    ok("the change is called by its name", True)
    page.click("[data-act=undo]")
    page.click("[data-tab=text]")
    page.wait_for_selector(".w[data-doubt]:has-text('зум')")  # and it is chosen still
    page.click("[data-act=isWord]")
    page.wait_for_function(SETTLED, timeout=3000)
    ok("or leaves both as they were heard", "Zoom" not in page.locator(".read").inner_text())
    page.context.close()


def lost_links(bench: Bench) -> None:
    reel = bench.reel()
    far = "https://a-disk-with-a-long-name.example/shared/" + "morning-" * 20 + "4.mov"
    bench.ask(f"/mock/lost/{reel}", {"мельница.mov": "private", far: "folder"})
    page = bench.page(reel, "panel")
    said = page.locator("[data-lost]").inner_text()
    ok("the Studio says how many files did not come by their links", "файлов: 2" in said, said)
    ok("the line stands well", not page.evaluate(LAYOUT), str(page.evaluate(LAYOUT)))
    bench.shot(page, "settle-lost")
    page.click("[data-lost] .link")
    rows = page.locator("li[data-lost]")
    said = rows.nth(0).inner_text()
    ok("each has its name and the reason", "мельница.mov" in said and "Открой доступ" in said, said)
    ok("and they stand well", not page.evaluate(LAYOUT), str(page.evaluate(LAYOUT)))
    bench.shot(page, "settle-lost-files")
    rows.nth(0).locator("button").click()
    page.wait_for_function("document.querySelectorAll('li[data-lost]').length === 1")
    rows.nth(0).locator("button").click()
    page.wait_for_function("!document.querySelector('li[data-lost]')")
    page.click("[data-tab=edit]")
    ok("read and closed, they are gone", not page.locator("[data-lost]").count())
    page.context.close()


def undo_of_a_slider(bench: Bench) -> None:
    reel = bench.reel()
    raw = lambda name: bench.ask(f"/mock/file/{reel}/{name}")  # noqa: E731
    page = bench.page(reel, "page", (1440, 900))
    page.wait_for_selector(".pl[data-live] video")
    page.click("[data-mode=manual]")
    page.locator(".blk[data-id=music]").click(position={"x": 20, "y": 10})
    before, rev = raw("music")["level"], raw("rev")
    scenes = raw("scenes")
    page.evaluate("mock.slow = 700")  # a machine far away
    page.locator(".insp input[type=range]").focus()
    page.keyboard.press("ArrowLeft")
    page.click("[data-act=undo]")
    page.wait_for_timeout(2600)
    now = (raw("music")["level"], raw("rev"))
    ok('"Undo" right after a slider takes back the slider', now == (before, rev + 2), str(now))
    ok("and nothing before it", raw("scenes") == scenes)
    page.locator(".insp input[type=range]").focus()
    page.keyboard.press("ArrowLeft")
    bench.ask(f"/mock/agent/{reel}", [{"op": "trim", "clip": "c3", "trim": [0, -50]}])
    page.click("[data-act=undo]")
    page.wait_for_timeout(2600)
    trim = next(clip["trim"] for clip in raw("clips") if clip["id"] == "c3")
    ok("a move that was refused does not take back the edit of the agent", trim == [0, -50])
    now = (raw("music")["level"], raw("rev"))
    ok("and is not made by itself on top of it", now == (before, rev + 3), str(now))
    page.context.close()


def undo_in_another_reel(bench: Bench) -> None:
    """The slider of one reel is still being saved, and "Undo" is pressed in another one."""
    first, second = bench.reel(), bench.reel()
    raw = lambda reel, name: bench.ask(f"/mock/file/{reel}/{name}")  # noqa: E731
    bench.ask(f"/mock/agent/{second}", [{"op": "trim", "clip": "c3", "trim": [0, -50]}])
    level, rev = raw(first, "music")["level"], raw(second, "rev")
    page = bench.page(first, "page", (1440, 900))
    page.click("[data-mode=manual]")
    page.locator(".blk[data-id=music]").click(position={"x": 20, "y": 10})
    page.evaluate("void (mock.late = path => path.endsWith('/edit') && 4000)")
    page.locator(".insp input[type=range]").focus()
    page.keyboard.press("ArrowLeft")
    page.wait_for_timeout(1000)  # it is made, and only the answer is on its way
    open_reel(bench, page, second)
    page.wait_for_selector(f".st-status:has-text('проект {rev}')")
    page.evaluate("document.querySelector('[data-act=undo]').click()")
    page.wait_for_timeout(5500)
    ok("the slider of the first reel is saved", raw(first, "music")["level"] != level)
    ok('"Undo" does not reach into the other reel', raw(second, "rev") == rev)
    page.click("[data-act=undo]")
    page.wait_for_timeout(5000)
    ok("there it works for its own edit", raw(second, "rev") == rev + 1)
    page.context.close()


def stop_of_another(bench: Bench) -> None:
    reel = bench.reel()
    going = {"kind": "draft", "state": "run", "percent": 97, "step": "sound", "launch": "aa"}
    bench.ask(f"/mock/state/{reel}", going)
    page = bench.page(reel, "panel")
    page.wait_for_selector(".reel-studio[data-phase=render]")
    page.evaluate("void (mock.give = path => path.includes('?have=') && { same: true })")
    bench.ask(f"/mock/state/{reel}", {**going, "kind": "prepare", "percent": 1, "launch": "bb"})
    page.click(".st-foot .btn")
    page.wait_for_selector(".say:has-text('Нажми ещё раз')")
    ok('"Cancel" leaves a work that has just begun', bench.look(reel)["work"]["state"] == "run")
    page.evaluate("mock.give = null")
    page.wait_for_selector(".reel-studio[data-phase=transcribe]")
    page.click(".st-foot .btn")
    page.wait_for_timeout(500)
    ok("pressed once more it stops that one", bench.look(reel)["work"]["state"] == "stopped")
    page.context.close()


def first_look(bench: Bench) -> None:
    reel = bench.reel()
    page = bench.page(reel, "panel", held="/reels")
    began = time.time()
    page.wait_for_selector(".st-title:not(:disabled)")
    ok("the last reel opens without the list of the others", time.time() - began < 4)
    page.click(".st-title")
    page.wait_for_selector("[role=menuitem]", timeout=12000)
    ok("the list opens when it has come", True)
    page.context.close()
    page = bench.page("r-dead", "panel")
    page.wait_for_selector(".st-foot")
    ok("a remembered reel that was deleted gives way to another", True)
    page.context.close()

    page = bench.page(reel, "panel", more="&open=0", seen=False)
    broken = "({ refused: { code: 'unknown_schema', text: '' } })"
    page.evaluate(f"void (mock.give = path => path.startsWith('/reel/{reel}') && {broken})")
    page.evaluate("mock.item('palette').data.run()")
    page.wait_for_selector(".empty .btn")
    page.click(".st-title")
    page.locator(".menu button:not([aria-current])").first.click()
    page.wait_for_selector(".reel-studio[data-phase] .st-foot")
    ok("a remembered reel that cannot be opened does not shut the others", True)
    page.context.close()


LINK = (
    "https://a-shop-with-a-very-long-name.example/shared/grinders/morning/IMG_0007_fourth_take.mov"
)
ASKED = f"""Сделай ролик для кофейни на углу, новую мельницу можно взять отсюда: {LINK}
По порядку:
1. Первым кадром мельница крупно
2. Рецепт на экране по шагам
3. Историю про поставщика выкинь
4. Последним кадром часы работы
Музыку выбери сам, что-нибудь утреннее. Название кофейни пока не пиши."""
POINTS = ASKED.split("порядку:\n")[1].split("\nМузыку")[0].splitlines()
NAME = "мельница_на_прилавке_крупно_" * 5 + "0007.mov"

# How much of the left and of the right half stands empty while the other goes on.
EMPTY = """()=>{const b=document.querySelector('.st-body'),B=b.getBoundingClientRect(),middle=B.left+B.width/2,down=b.scrollHeight-24,sides=[[],[]]
for(const e of b.querySelectorAll('img,button,span,p,h3,li')){const r=e.getBoundingClientRect();if(!r.width||!r.height||e.closest('.offstage'))continue
 const at=[r.top-B.top+b.scrollTop,r.bottom-B.top+b.scrollTop];if(r.left<middle-40)sides[0].push(at);if(r.right>middle+40)sides[1].push(at)}
return sides.map(all=>{let bare=0,n=0;for(let y=0;y<down;y+=120){n++;if(!all.some(([a,z])=>a<y+120&&z>y))bare++}return bare/n})}"""

# How far each block of the first column ends above the next one, by what is written in it.
APART = """()=>{const all=[...document.querySelectorAll('.whole>.col:first-child>*')].filter(e=>e.offsetHeight&&!e.matches('.offstage')),end=e=>Math.max(...[...e.querySelectorAll('*')].map(x=>x.getBoundingClientRect().bottom))
return [0,...all.slice(1).map((e,i)=>Math.round(e.getBoundingClientRect().top-end(all[i])))]}"""

# Text that is hard to tell from what is behind it, and text that lies over other text.
SEEN = """()=>{const s=document.querySelector('.reel-studio .studio'),out=[],x=document.createElement('canvas').getContext('2d',{willReadFrequently:true})
const lum=()=>[...x.getImageData(0,0,1,1).data].slice(0,3).map(v=>(v/=255)<=.04045?v/12.92:((v+.055)/1.055)**2.4).reduce((s,v,i)=>s+v*[.2126,.7152,.0722][i],0),put=c=>{x.fillStyle=c;x.fillRect(0,0,1,1)}
const boxes=[],w=document.createTreeWalker(s,4);while(w.nextNode()){const t=w.currentNode,e=t.parentElement;if(!t.data.trim()||e.closest('.pl,.offstage,.scroll,button:disabled')||!e.checkVisibility())continue
 const c=getComputedStyle(e);if(c.visibility==='hidden')continue
 const all=[];for(let p=e;p;p=p.parentElement)all.unshift(getComputedStyle(p).backgroundColor)
 ;['white',...all].forEach(put);const back=lum();put(c.color);const front=lum(),ratio=(Math.max(back,front)+.05)/(Math.min(back,front)+.05)
 if(ratio<4.5)out.push('pale '+ratio.toFixed(2)+' '+t.data.trim().slice(0,24))
 const r=document.createRange();r.selectNodeContents(t);let cut={left:-1e9,top:-1e9,right:1e9,bottom:1e9} // a text cut by dots goes on under its neighbours
 const both=(a,b)=>({left:Math.max(a.left,b.left),top:Math.max(a.top,b.top),right:Math.min(a.right,b.right),bottom:Math.min(a.bottom,b.bottom)})
 for(let p=e;p!==s;p=p.parentElement)if(getComputedStyle(p).overflowX!=='visible')cut=both(cut,p.getBoundingClientRect())
 for(const each of r.getClientRects()){const b=both(cut,each);if(b.right-b.left>1&&b.bottom>b.top)boxes.push([b,t])}}
for(let i=0;i<boxes.length;i++)for(let j=i+1;j<boxes.length;j++){const [a,ta]=boxes[i],[b,tb]=boxes[j];if(ta===tb)continue
 if(Math.min(a.right,b.right)-Math.max(a.left,b.left)>2&&Math.min(a.bottom,b.bottom)-Math.max(a.top,b.top)>6)out.push('over: '+ta.data.trim().slice(0,20)+' | '+tb.data.trim().slice(0,20))}
return [...new Set(out)]}"""

# How thick the stem of a Latin and of a Cyrillic letter is in the text of the Studio.
STEMS = """()=>{const c=document.createElement('canvas');c.width=c.height=700;const x=c.getContext('2d',{willReadFrequently:true}),s=getComputedStyle(document.querySelector('.read .txt'))
return ['n','н'].map(letter=>{x.fillStyle='#fff';x.fillRect(0,0,700,700);x.fillStyle='#000';x.font=`${s.fontWeight} 400px ${s.fontFamily}`;x.fillText(letter,100,500)
const row=x.getImageData(0,440,700,1).data;let a=0;while(row[a*4]>128)a++;let b=a;while(row[b*4]<=128)b++;return b-a})}"""


def life(bench: Bench) -> None:
    long = bench.reel()
    agent = lambda reel, *edits: bench.ask(f"/mock/agent/{reel}", list(edits))  # noqa: E731
    agent(long, {"op": "add_brief", "text": ASKED})
    points = [
        {
            "op": "add_task",
            "quote": point[3:],
            "check": "look",
            "state": "done" if i < 2 else "todo",
        }
        for i, point in enumerate(POINTS)
    ]
    agent(long, *points)
    agent(
        long,
        {
            "op": "change_scene",
            "scene": "g1",
            "props": {"text": "Электрокофемолкой\nсверхвысокоточной"},
        },
    )
    for source, name in (("s1", NAME), ("s2", LINK)):
        bench.ask(f"/mock/name/{long}/{source}", {"names": [name]})
    last = bench.look(long)["clips"][-1]
    number = len(bench.look(long)["clips"])
    words = [word["id"] for word in last["words"]]
    agent(long, {"op": "caption", "clip": last["clip"], "words": words, "text": ""})
    bench.ask(f"/mock/base/{long}/final", {})

    one = bench.reel()
    cuts = [{"op": "cut", "clip": clip["clip"]} for clip in bench.look(one)["clips"][1:]]
    agent(one, *cuts)
    many = bench.reel()
    more = [
        {"op": "add_clip", "src": "s1", "from": f"w{i + 1}", "to": f"w{i + 2}", "after": "end"}
        for i in range(30 - len(bench.look(many)["clips"]))
    ]
    agent(many, *more)
    for reel in (long, many):
        bench.ask(f"/mock/cover/{reel}", {})

    sizes = (
        ("phone", 360, 640),
        ("panel", 1304, 825),
        ("page", 800, 900),
        ("page", 1280, 800),
        ("page", 1660, 960),  # the Studio in a window of 1920
        ("page", 1920, 1000),
    )
    seen = bad = 0
    for theme, tongue in (("light", "ru"), ("dark", "en")):
        for view, w, h in sizes:
            page = bench.page(
                long, view, (w, h), f"&theme={theme}&lang={tongue}", touch=view == "phone"
            )
            for what, reel in (("long", long), ("one", one), ("many", many)):
                open_reel(bench, page, reel)
                page.wait_for_function(
                    "n=>document.querySelector('.st-status .mono')?.innerText.includes(n)",
                    arg=str(bench.look(reel)["rev"]),
                )
                tabs = [("auto", tab) for tab in ("edit", "text", "brief", "files")]
                for mode, tab in [*tabs, ("manual", "edit"), ("manual", "colour")]:
                    page.click(f"[data-mode={mode}]")
                    if tab == "colour":  # stands closed under the edit that was just looked at
                        page.click(".colour summary")
                    else:
                        page.click(f"[data-tab={tab}]")
                    if tab == "edit" and mode == "auto":
                        for fold in page.locator(".fold[aria-expanded=false]").all():
                            fold.click()
                    page.wait_for_timeout(60)
                    found = page.evaluate(LAYOUT) + page.evaluate(SEEN)
                    if tab == "edit" and mode == "auto" and what != "one" and view == "page":
                        sides = page.evaluate(EMPTY)
                        if max(sides) > 0.3:
                            left, right = sides
                            found.append(f"a half stands empty: {left:.2f}, {right:.2f}")
                        apart = page.evaluate(APART)
                        if max(apart) > 45:
                            found.append(f"the blocks beside the frames stand apart: {apart}")
                    seen += 1
                    if found:
                        bad += 1
                        print(f"     {theme}-{tongue} {view}{w} {what}/{mode}/{tab}:", found[:6])
                    bench.shot(page, f"life-{theme}-{tongue}-{view}{w}-{what}-{mode}-{tab}")
            page.context.close()
    ok(f"{seen} screens of real reels stand well", not bad, f"{bad} with remarks")
    page = bench.page(long, "phone", (360, 640), touch=True)
    page.wait_for_selector(".cover a:visible")
    page.locator(".whole .shot").last.focus()
    page.keyboard.press("Tab")
    ok(
        "the keys go in the order that is seen",
        page.evaluate("document.activeElement.dataset.act") == "cover",
        page.evaluate("document.activeElement.outerHTML.slice(0,80)"),
    )
    page.context.close()
    said_in_life(bench, long, last["clip"], number)


def said_in_life(bench: Bench, reel: str, clip: str, number: int) -> None:
    page = bench.page(reel, "page", (1440, 900))
    page.wait_for_selector(".reel-studio[data-phase=final]")
    tab = page.locator("[data-tab=brief]").inner_text()
    done = sum(task["state"] == "done" for task in bench.look(reel)["brief"]["tasks"])
    ok("only tasks are counted", tab.endswith(f"{done}/9"), tab)
    said = page.locator(".whole .points").locator("xpath=..").locator(".sec").inner_text()
    ok(
        "what got into no task is told apart",
        f"{done} из 9" in said and "не понято: 4" in said,
        said,
    )
    page.click(".histo .fold")
    said = page.locator(".chg").inner_text() + page.locator(".histo").inner_text()
    ok("hidden captions are named in the versions", "Субтитры убраны" in said and "«»" not in said)
    page.click("[data-tab=files]")
    names = page.locator(".files .name").all_inner_texts()
    whole = page.locator(".files .name").first.get_attribute("title")
    ends = names[0].startswith("мельница") and names[0].endswith("_0007.mov")
    ok(
        "the files have their names",
        ends and whole == NAME and names[1:] == ["Видео", "Фото"],
        str(names),
    )
    page.click("[data-tab=text]")
    said = page.locator(".wrap .note").inner_text()
    ok("a made final is not asked to wait for the reading", "до финала" not in said, said)
    if page.evaluate("[...document.fonts].some(font=>font.family.includes('Mona Sans'))"):
        for tongue in ("ru", "en"):
            page.evaluate(f"mock.lang.set('{tongue}')")
            stems = page.evaluate(STEMS)
            even = abs(stems[0] / stems[1] - 1) < 0.05
            ok(f"Russian and Latin letters are of one weight, {tongue}", even, stems)
        page.evaluate("mock.lang.set('ru')")
    row = page.locator(".read .par").nth(number - 1)
    ok(
        "a clip with hidden captions says so",
        f"Кусок {number}, субтитры убраны" in row.inner_text(),
    )
    page.click("[data-act=showAgain]")
    page.wait_for_selector(".reel-studio[data-phase=stale]")
    now = next(each for each in bench.look(reel)["clips"] if each["clip"] == clip)
    ok("one press gives them back", all(word["text"] for word in now["words"]), row.inner_text())
    page.context.close()


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    options = argparse.ArgumentParser()
    options.add_argument("address")
    options.add_argument(
        "what",
        choices=("light", "dark", "hand", "colour", "trouble", "calm", "settle", "life", "talk"),
    )
    options.add_argument("--shots", type=Path)
    given = options.parse_args()
    began = time.time()
    with sync_playwright() as run:
        browser = run.chromium.launch(channel="chrome", args=["--disable-gpu"])
        bench = Bench(given.address, browser, given.shots)
        if given.what in ("light", "dark"):
            layout(bench, given.what)
        else:
            parts = {"hand": hand, "colour": colour, "trouble": trouble, "calm": calm, "life": life}
            parts |= {"settle": settle, "talk": talk}
            parts[given.what](bench)
        ok("no errors on the page", not bench.errors, str(bench.errors[:3]))
        browser.close()
    print(f"{round(time.time() - began)} s")
    raise SystemExit(bool(failed))


if __name__ == "__main__":
    main()
