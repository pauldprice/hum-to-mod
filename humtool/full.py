"""An idea made into a whole song for a game: a loop with a second theme, silent mood cues, and hidden sections the game can jump to."""
import numpy as np

from . import feels, hits, ideas, riffs

BARS = 8  # of a part, as in ideas; a pattern has four


def second_theme(idea, rng, tries=250):
    """Eight bars over other chords, calmer than the first two parts: (loop, bars)."""
    steps = feels.SCALES[idea["scale"]][1]
    used = {tuple(map(tuple, q)) for q in idea["loops"].values()}
    first = {q[0] for q in used}
    loops = [(q, s) for q, s in ideas.loops_of(idea["scale"]) if q not in used and len(set(q)) > 2 and q[-1] != (0, "min") and q[-1] != (0, "maj")]
    loops = [(q, s) for q, s in loops if q[0] not in first] or loops or ideas.loops_of(idea["scale"])
    known, rows, best = ideas.model()["known"], feels.bar_rows(idea["groove"]), None
    for q, s in sorted(loops, key=lambda q: -q[1])[:6]:
        for _ in range(tries // 6):
            bars = ideas.fitted(riffs.hook(rng, steps, q, idea["groove"], -1.2, 4 * len(steps) // 7), idea["groove"])
            if not all(bars) or hits.grams(bars) & known:
                continue
            bars = ideas.landed(ideas.flow(ideas.coloured(ideas.refit(bars, q), idea["scale"], q), rows), q, rows)
            worth = riffs.worth([b or [(0, 1, 0)] for b in bars], q, -1.2) - ideas.rough(bars, q, idea["groove"])
            if best is None or worth > best[0]:
                best = (worth, q, bars)
    if best is None:
        raise ValueError("no second theme was good enough; try another --seed")
    return best[1], best[2]


def _part(idea, kind, loop=None, bars=None, **other):
    """One part of eight bars as cells, from row 0."""
    new = idea | {"voices": "solo"} | other
    new["loops"] = idea["loops"] | ({kind: loop} if loop else {})
    new[kind] = bars if bars is not None else idea[kind]
    sheet, _ = ideas.score_sheet(new)
    size = BARS * feels.bar_rows(idea["groove"])
    at = 0 if kind == "verse" else size
    return {v: {r - at: c for r, c in cells.items() if at <= r < at + size} for v, cells in sheet.items()}


def _only(sheet, start, end, voices=range(1, 9)):
    return {v: {r - start: c for r, c in sheet[v].items() if start <= r < end} if v in voices else {} for v in range(1, 9)}


def _other(sheet, start, end):
    """These rows of the tune go to the second instrument."""
    for r, (what, note, loud) in list(sheet[7].items()):
        if start <= r < end and what == "lead":
            sheet[7][r] = ("lead2", note, loud)
    return sheet


def _drive(sheet, bar, bars):
    """A pushing beat, whatever the song's own is."""
    sheet[1], sheet[2] = {}, {}
    half = 6 if bar == 12 else 4
    for r in range(0, bar * bars, 2):
        beat = r % bar // half if r % half == 0 else None
        if beat is not None:
            sheet[1][r] = ("snare", None, 0.8) if beat % 2 else ("kick", None, 1)
        sheet[2][r] = ("hat", None, 0.8 if r % half == 0 else 0.5)
    for r, push in ((bar * bars - 3, 0.6), (bar * bars - 2, 0.8), (bar * bars - 1, 1)):
        sheet[1][r] = ("snare", None, push)
    return sheet


def _held(what, chord, tonic, at, before=(57, 60, 64)):
    """A held chord with its bass."""
    what[3][at] = ("bass", 57 + (tonic + chord[0] - 57) % 12, 1)
    for k, note in enumerate(ideas.voicing(chord, tonic, before)):
        what[4 + k][at] = ("pad", note, 1)


def build(idea, path, title, other=None, seed=1):
    """Writes the song; returns the pieces in order: [{name, at (order position), patterns, mood}]."""
    if idea.get("backing"):
        raise ValueError("this idea has no tune yet: hum or play one over it first")
    rng = np.random.default_rng(seed)
    idea = {"scale": idea["mode"], "style": "hit", "voices": "solo"} | idea
    bar, minor, tonic = feels.bar_rows(idea["groove"]), idea["mode"] == "minor", idea["tonic"]
    four, eight = 4 * bar, 8 * bar
    if not other:
        suits = [q for q in (*feels.GROOVES[idea["groove"]].get("leads", []), "clarinet", "marimba", "flute") if q != idea["lead"]]
        other = suits[-1] if suits[-1] != idea["lead"] else suits[0]
    loop, theme = second_theme(idea, rng)
    idea["loops"] = {k: [tuple(c) for c in q] for k, q in idea["loops"].items()}
    pieces = []
    add = lambda name, sheet, rows, mood, **more: pieces.append({"name": name, "sheet": sheet, "patterns": -(-rows // four), "mood": mood} | more)

    calm = _part(idea, "verse", strum=("arp", "arp"))
    intro = _only(calm, 0, four, (3, 4, 5, 6))
    intro[3] = {r: c for r, c in intro[3].items() if r >= 2 * bar}
    intro[2] = {r: ("hat", None, 0.35 + 0.3 * r / four) for r in range(2 * bar, four, 4)}
    add("intro", intro, four, 0, bpm=1)
    add("first theme", _part(idea, "verse"), eight, 0, loop=True, bpm=1)
    add("second part", _part(idea, "chorus"), eight, 6)
    rest = _only(calm, 0, four, (2, 4, 5, 6))
    for r, c in calm[7].items():  # the first bar of the tune, far away, and room around it
        if bar <= r + bar < 2 * bar and c[0] == "lead":
            rest[7][r + bar] = ("lead2", c[1], 0.5)
    add("breath", rest, four, 3)
    new = _part(idea, "verse", loop, theme)
    add("new theme", _other(new, 0, eight), eight, 3)
    add("first theme, shared", _other(_part(idea, "verse"), 0, four), eight, 0)
    add("second part, with harmony", _part(idea, "chorus", voices="duet"), eight, 6, jump="loop")

    # for the game: the last stretch, won, and lost
    push = [(0, "min"), (8, "maj"), (5, "min"), (7, "maj")] if minor else [(9, "min"), (5, "maj"), (2, "min"), (7, "maj")]
    sharp = lambda bars: [[(s, n, p + 1 if minor and i % 4 == 3 and p % 12 == 10 else p) for s, n, p in b] for i, b in enumerate(bars)]
    tune = ideas.landed(sharp(ideas.refit([idea["verse"][0]] * 3 + [idea["verse"][3]] + idea["chorus"][:3] + [idea["verse"][7]], push)), push, bar)
    final = _drive(_part(idea, "verse", push, tune, strum=("pulse", "pulse"), low="eighth"), bar, BARS)
    add("final", _other(final, 0, four), eight, 5, mark="final", jump="self", bpm=1.16)

    won, half = {v: {} for v in range(1, 9)}, bar // 2
    lift = [(8, "maj"), (10, "maj")] if minor else [(5, "maj"), (7, "maj")]
    _held(won, lift[0], tonic, 0)
    _held(won, lift[1], tonic, half)
    _held(won, (0, "maj"), tonic, bar)
    whole = [(feels.place(idea["groove"], s), p) for s, _, p in idea["chorus"][0]]
    for r, p in whole:
        chord = hits.tones(lift[r >= half])
        won[7][r] = ("lead", tonic + min((q for q in range(p - 4, p + 5) if q % 12 in chord), key=lambda q: abs(q - p)), 1)
    last = max(won[7])
    high = won[7][last][1] - tonic
    won[7][bar] = ("lead", tonic + min((q for q in range(high - 5, high + 6) if q % 12 in hits.tones((0, "maj")) and tonic + q <= 83), key=lambda q: (q <= high, abs(q - high))), 1)
    for r in range(0, bar, 2):
        won[1][r] = ("snare", None, 0.45 + 0.5 * r / bar) if r % 4 else ("kick", None, 1)
    won[1][bar], won[2][bar], won[2][0] = ("kick", None, 1), ("crash", None, 1), ("crash", None, 0.7)
    for r in range(2 * bar, 2 * bar + 8):
        won[7][r] = ("effect", "A02", 0)
    won[7][2 * bar + 8] = ("rest", None, 0)
    add("clear", won, four, 4, mark="clear", stop=2 * bar + 14, bpm=1.1)

    lost = {v: {} for v in range(1, 9)}
    sad = (0, "min") if minor else (9, "min")
    for at, chord in ((0, sad), (bar, (5, "min")), (2 * bar, sad)):
        _held(lost, chord, tonic, at)
    for r, p in ((feels.place(idea["groove"], s), p) for s, _, p in ideas.refit([idea["verse"][0]], [sad])[0]):
        lost[7][r] = ("lead", tonic + p, 0.9)
    near = lost[7][max(lost[7])][1] - tonic
    down = [q for q in range(near + 12, near - 13, -1) if q % 12 in hits.tones((5, "min"))]
    down = [q for q in down if abs(q - near) <= 9 and tonic + q >= 48][:3]
    for k, p in enumerate(down):
        lost[7][bar + k * bar // 4] = ("lead", tonic + p, 0.8)
    end = min((q for q in range(down[-1] - 6, down[-1] + 7) if q % 12 == sad[0] and tonic + q >= 48), key=lambda q: abs(q - down[-1]))
    lost[7][2 * bar] = ("lead", tonic + end, 0.7)
    for r in range(3 * bar - 4, 3 * bar + 4):
        lost[7][r] = ("effect", "A02", 0)
    lost[7][3 * bar + 4] = ("rest", None, 0)
    add("death", lost, four, 1, mark="death", stop=3 * bar + 10, bpm=0.8)

    # one after the other, with what the game hears
    whole, at, marks, names = {v: {} for v in range(1, 9)}, 0, {}, {}
    start = {}
    for p in pieces:
        p["at"] = at
        start["loop"] = at if p.get("loop") else start.get("loop")
        for v in range(1, 9):
            whole[v].update({r + at * four: c for r, c in p["sheet"][v].items()})
        marks.setdefault(at * four, []).append(f"E8{p['mood']:X}")
        if p.get("bpm"):
            marks[at * four].append(f"F{round(idea['bpm'] * p['bpm']):02X}")
        last = (at + p["patterns"]) * four - 1
        if p.get("jump"):
            marks.setdefault(last, []).append(f"B{at if p['jump'] == 'self' else start['loop']:02X}")
        if p.get("stop"):
            marks.setdefault(at * four + p["stop"], []).append("F00")
        if p.get("mark"):
            names[p["mark"]] = at
        at += p.pop("patterns")
        del p["sheet"]
    ideas.save(idea, whole, at * four, path, title, more={"lead": other, "marks": marks, "names": names})
    return {"pieces": pieces, "second lead": other, "chords": [hits.roman(c) for c in loop], "theme": theme, "loop": loop}
