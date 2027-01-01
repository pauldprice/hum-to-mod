"""What the player means to play, found in playing it over and over: wrong notes, stumbles, stops and fresh starts included.

The tune is a row of events (a note or a chord, and how long until the next). Playing is read as walking along the tune, with slips:
a wrong note, one too many, one left out, a jump back to try again. The tune that explains all the playing best is found by going
back and forth: walk along the tune as it is known, then let every time a spot was played vote on what belongs there."""
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
from contextlib import nullcontext

import numpy as np

RIGHT, WRONG, NEAR, EXTRA, SKIP, JUMP = 1.0, -0.8, -0.35, -0.85, -0.75, -2.6
PRICE = 0.9  # of each event in the tune: what is played only once explains nothing


def group(notes, close=0.06):
    """Notes that start together become one event: [{"at", "end", "pitches", "loud", "sure"}]."""
    out = []
    for n in sorted(notes, key=lambda n: n["on"]):
        if out and n["on"] - out[-1]["at"] < close:
            e = out[-1]
            e["pitches"].add(n["midi"])
            e["long"][n["midi"]] = n["off"] - n["on"]
            e["end"], e["loud"], e["sure"] = max(e["end"], n["off"]), max(e["loud"], n.get("loud", 0.7)), min(e["sure"], n.get("sure", 1.0))
        else:
            out.append({"at": n["on"], "end": n["off"], "pitches": {n["midi"]}, "long": {n["midi"]: n["off"] - n["on"]}, "loud": n.get("loud", 0.7), "sure": n.get("sure", 1.0)})
    return out


def alike(a, b):
    """How well what was played fits what belongs there: RIGHT when the same."""
    if a == b:
        return RIGHT
    same = len(a & b) / len(a | b)
    if same:
        return WRONG + (RIGHT - WRONG) * same
    return NEAR if min(abs(p - q) for p in a for q in b) == 1 else WRONG


def walk(events, tune, pace):
    """The best way to read the playing as walks along the tune: (score, the place of each event or None if it is one too many, where a new start was made).
    tune: [(pitches, seconds to the next)]; pace: seconds played for one in the tune."""
    n, size = len(events), len(tune)
    kinds = {}
    fits = np.empty((n, size))
    for i, e in enumerate(events):
        k = frozenset(e["pitches"])
        if k not in kinds:
            kinds[k] = np.array([alike(k, p) for p, _ in tune])
        fits[i] = np.where(kinds[k] > 0, kinds[k] * (0.5 + 0.5 * e["sure"]), kinds[k] * (0.4 + 0.6 * e["sure"]))
    gaps = np.diff([e["at"] for e in events], prepend=events[0]["at"])
    usual = float(np.median(gaps[1:])) if n > 1 else 0.5
    waits = np.log2(np.maximum(np.roll([w for _, w in tune], 1) * pace, 0.02))  # how long before each place
    deep = min(5, size)  # going on, or leaving out up to four; the tune may go round
    before = (np.arange(size)[:, None] - 1 - np.arange(deep)) % size
    cost, every = SKIP * np.arange(deep), np.arange(size)
    best = np.empty((n, size))
    here = np.zeros((n, size), dtype=bool)  # the event is this place in the tune, and not one too many
    back = np.zeros((n, size), dtype=int)
    fresh = np.zeros((n, size), dtype=bool)
    first = np.full(size, JUMP / 2)
    first[0] = 0
    best[0], here[0] = np.maximum(fits[0], EXTRA) + first, True
    for i in range(1, n):
        old = best[i - 1]
        ways = old[before] + cost
        ways[:, 0] -= np.minimum(0.45, 0.35 * np.abs(np.log2(max(gaps[i], 0.02)) - waits))
        pick = ways.argmax(1)
        go = ways[every, pick]
        far = int(old.argmax())
        jump = old[far] + JUMP + (0.9 if gaps[i] > 2.2 * usual else 0)
        new = go < jump
        new[0] = go[0] < jump + 0.8
        put = fits[i] + np.where(new, jump, go)
        if new[0]:
            put[0] += 0.8
        stay = old + EXTRA * (0.5 + 0.5 * events[i]["sure"])
        here[i] = put >= stay
        best[i] = np.where(here[i], put, stay)
        back[i] = np.where(here[i], np.where(new, far, before[every, pick]), every)
        fresh[i] = here[i] & new
    p = int(np.argmax(best[-1]))
    total, places, starts = float(best[-1][p]), [None] * n, []
    for i in range(n - 1, -1, -1):
        if i == 0 or here[i][p]:
            places[i] = p if i or fits[0][p] > EXTRA else None
            if i == 0 or fresh[i][p]:
                starts.append(i)
        p = back[i][p] if i else p
    return total, places, sorted(set(starts))


def scores(events, tunes, pace, at_once=64):
    """The scores `walk` would give for many tunes, all in one go."""
    out = []
    order = sorted(range(len(tunes)), key=lambda k: len(tunes[k]))
    kinds = [frozenset(e["pitches"]) for e in events]
    known = {k: i for i, k in enumerate(dict.fromkeys(kinds))}
    asked = {k: i for i, k in enumerate(dict.fromkeys(p for t in tunes for p, _ in t))}
    table = np.array([[alike(a, b) for b in asked] for a in known])
    sure = np.array([e["sure"] for e in events])
    gaps = np.diff([e["at"] for e in events], prepend=events[0]["at"])
    usual = float(np.median(gaps[1:])) if len(events) > 1 else 0.5
    logs = np.log2(np.maximum(gaps, 0.02))
    done = {}
    for c in range(0, len(order), at_once):
        some = order[c:c + at_once]
        wide = max(len(tunes[k]) for k in some)
        there = np.zeros((len(some), wide), dtype=int)
        waits, before = np.zeros((len(some), wide)), np.zeros((len(some), wide, 5), dtype=int)
        out_of = np.ones((len(some), wide), dtype=bool)
        cost = np.zeros((len(some), 1, 5))
        for j, k in enumerate(some):
            t, size = tunes[k], len(tunes[k])
            there[j, :size] = [asked[p] for p, _ in t]
            waits[j, :size] = np.log2(np.maximum(np.roll([w for _, w in t], 1) * pace, 0.02))
            before[j, :size] = (np.arange(size)[:, None] - 1 - np.arange(5)) % size
            out_of[j, size:] = False
            cost[j, 0] = np.where(np.arange(5) < size, SKIP * np.arange(5), -1e6)
        before += (np.arange(len(some)) * wide)[:, None, None]
        old = None
        for i in range(len(events)):
            fit = table[known[kinds[i]]][there]
            fit = np.where(fit > 0, fit * (0.5 + 0.5 * sure[i]), fit * (0.4 + 0.6 * sure[i]))
            if old is None:
                first = np.full(wide, JUMP / 2)
                first[0] = 0
                old = np.where(out_of, np.maximum(fit, EXTRA) + first, -1e6)
                continue
            ways = old.ravel()[before] + cost
            ways[:, :, 0] -= np.minimum(0.45, 0.35 * np.abs(logs[i] - waits))
            jump = old.max(1)[:, None] + JUMP + (0.9 if gaps[i] > 2.2 * usual else 0)
            go = np.maximum(ways.max(2), jump)
            go[:, 0] = np.maximum(go[:, 0], jump[:, 0] + 0.8)
            old = np.where(out_of, np.maximum(fit + go, old + EXTRA * (0.5 + 0.5 * sure[i])), -1e6)
        for j, k in enumerate(some):
            done[k] = float(old[j].max())
    return [done[k] for k in range(len(tunes))]


def runs(places, starts, size):
    """The playing cut into walks: [[(event, place counted on past the end of the tune)]]."""
    out, last = [], None
    for i, p in enumerate(places):
        if p is None:
            continue
        if last is None or any(s <= i and s > out[-1][-1][0] for s in starts):
            out.append([])
            last = p - 1
        far = (p - last - 1) % size + 1 if out[-1] else 1
        last = last + far if out[-1] else p
        out[-1].append((i, last))
    return out


def revise(events, tune, places, starts, late=0.6):
    """The tune as the playing votes for it. Later rounds count a little more: practice helps."""
    size, n = len(tune), len(events)
    votes, passed, waits, ways = defaultdict(list), Counter(), defaultdict(list), runs(places, starts, size)
    between = defaultdict(list)
    weight = lambda i: (1 + late * i / n) * (0.3 + 0.7 * events[i]["sure"])
    paces = []
    for way in ways:
        pairs = [(a, b) for a, b in zip(way, way[1:]) if b[1] == a[1] + 1 and b[0] == a[0] + 1]
        rates = [(events[b[0]]["at"] - events[a[0]]["at"]) / max(tune[a[1] % size][1], 0.02) for a, b in pairs]
        pace = float(np.median(rates)) if len(rates) >= 3 else None
        paces.append(pace)
        for a, b in pairs:
            waits[a[1] % size].append(((events[b[0]]["at"] - events[a[0]]["at"]), pace, weight(a[0])))
        for i, p in way:
            votes[p % size].append(i)
        for a, b in zip(way, way[1:]):
            for p in range(a[1], b[1]):
                passed[p % size] += 1
            if b[0] > a[0] + 1:
                between[a[1] % size].append(list(range(a[0] + 1, b[0])))
        passed[way[-1][1] % size] += 1
    known = [p for p in paces if p]
    usual = float(np.median(known)) if known else 1.0
    new = []
    for p, (pitches, wait) in enumerate(tune):
        there = votes[p]
        total = sum(weight(i) for i in there)
        w = [(q / (pace or usual), v) for q, pace, v in waits[p]]
        wait = middle(w) if w else wait
        if there and len(there) >= 0.5 * passed[p]:
            by = Counter()
            for i in there:
                for q in events[i]["pitches"]:
                    by[q] += weight(i)
            chord = {q for q, v in by.items() if v >= 0.5 * total} or {max(by, key=by.get)}
            new.append([frozenset(chord), wait])
        elif new:
            new[-1][1] += wait
        if len(between[p]) >= max(2, 0.5 * passed[p]):  # most times there was something here that the tune does not know yet
            kinds = Counter(tuple(frozenset(events[i]["pitches"]) for i in q) for q in between[p])
            kind, count = kinds.most_common(1)[0]
            if count >= max(2, 0.5 * passed[p]) and new:
                like = [q for q in between[p] if tuple(frozenset(events[i]["pitches"]) for i in q) == kind]
                for k, pitches in enumerate(kind):
                    at = [(events[q[k]]["at"] - events[q[k] - 1]["at"]) for q in like]
                    whole = float(np.median(at)) / usual
                    rest = float(np.median([events[q[k] + 1]["at"] - events[q[k]]["at"] for q in like if q[k] + 1 < n] or [wait])) / usual
                    new[-1][1] = whole
                    new.append([pitches, rest])
    return [tuple(q) for q in new], usual


def middle(pairs):
    """The weighted median."""
    pairs = sorted(pairs)
    half, total = sum(w for _, w in pairs) / 2, 0
    for v, w in pairs:
        total += w
        if total >= half:
            return float(v)


def beginnings(events, most=7):
    """Places where the tune may start: the first event, after a pause, and wherever the opening comes back."""
    gaps = np.diff([e["at"] for e in events])
    usual = float(np.median(gaps)) if len(gaps) else 1
    after = [i + 1 for i in np.argsort(-gaps)[:most] if gaps[i] > 1.7 * usual]
    return sorted({0, *after})


def openings(events, start, reach=5):
    """Where the notes at `start` come back later, best first."""
    head = [frozenset(e["pitches"]) for e in events[start:start + reach]]
    found = []
    for i in range(start + 3, len(events) - 2):
        there = [frozenset(e["pitches"]) for e in events[i:i + reach]]
        good = sum(alike(a, b) == RIGHT for a, b in zip(head, there)) / len(head)
        if good >= 0.6:
            found.append((good, i))
    return [i for _, i in sorted(found, key=lambda q: (-q[0], q[1]))[:8]]


ENOUGH = 200  # notes or chords


def tune_of(events, longest=160):
    """The tune in the playing: {"tune": [(pitches, wait)], "places", "starts", "pace", "score"}, or None if there is hardly anything."""
    if len(events) < 3:
        return None
    if len(events) > 1.3 * ENOUGH:  # the latest rounds are the best ones: the tune is looked for there, and checked against everything
        got = tune_of(events[-ENOUGH:], longest)
        whole = got and settle(events, got["tune"], got["pace"])
        return turned(events, whole) if whole else tune_of(events[:ENOUGH], longest)
    n = len(events)
    waits = lambda a, b: [(frozenset(events[i]["pitches"]), events[i + 1]["at"] - events[i]["at"] if i + 1 < n else events[i]["end"] - events[i]["at"]) for i in range(a, b)]
    cuts = beginnings(events)
    ideas = set()
    for s in cuts:
        ends = openings(events, s) + [c for c in cuts if c > s] + [n]
        for e in ends:
            if 3 <= e - s <= longest:
                ideas.add((s, e))
    ideas = sorted(ideas)
    guesses = [waits(s, e) for s, e in ideas]
    first = sorted(zip((v - PRICE * len(t) for v, t in zip(scores(events, guesses, 1.0), guesses)), range(len(ideas))), key=lambda q: (-q[0], q[1]))
    found = {}
    for _, k in first[:6]:
        got = settle(events, guesses[k])
        if got:
            found.setdefault(tuple(p for p, _ in got["tune"]), got)
    ranked = sorted(found.values(), key=lambda g: -g["score"])[:2]
    best = max((mend(events, g) for g in ranked), key=lambda g: g["score"], default=None)
    return best and turned(events, best)


def settle(events, tune, pace=1.0):
    """Back and forth between walking and voting until nothing changes."""
    best = None
    _, places, starts = walk(events, tune, pace)
    for _ in range(8):
        new, pace = revise(events, tune, places, starts)
        if len(new) < 3:
            break
        same = [p for p, _ in new] == [p for p, _ in tune]
        tune = new
        total, places, starts = walk(events, tune, pace)
        worth = total - PRICE * len(tune)
        if best is None or worth > best["score"]:
            best = {"tune": tune, "places": places, "starts": starts, "pace": pace, "score": worth}
        if same:
            break
    return best


def mend(events, got, rounds=4):
    """Tries what voting alone cannot do: take out a stretch that is there twice, take out or put in a single note."""
    for _ in range(rounds):
        tune, pace = got["tune"], got["pace"]
        size, notes = len(tune), [p for p, _ in tune]
        tries = []
        for a in range(size):
            for b in range(a + 2, size + 1):  # a stretch after which the tune goes on as it did before it
                on = [notes[(a + k) % size] == notes[(b + k) % size] for k in range(3)]
                if sum(on) >= 2 and size - (b - a) >= 3:
                    tries.append(tune[:a] + tune[b:])
        if size > 3:
            tries += [tune[:a] + tune[a + 1:] for a in range(size)]
        for a in range(size):  # the same note once more
            p, w = tune[a]
            tries.append(tune[:a] + [(p, w / 2), (p, w / 2)] + tune[a + 1:])
        between = Counter()
        for x, y, z in zip(got["places"], range(1, len(events)), got["places"][2:]):
            if x is not None and got["places"][y] is None and z is not None:
                between[x, frozenset(events[y]["pitches"])] += 1
        for (a, p), _ in between.most_common(8):
            q, w = tune[a]
            tries.append(tune[:a] + [(q, w / 2), (p, w / 2)] + tune[a + 1:])
        scored = sorted(((v - PRICE * len(tries[k]), k) for k, v in enumerate(scores(events, tries, pace))), reverse=True)[:3]
        better = [g for v, k in scored if v > got["score"] - 1 and (g := settle(events, tries[k], pace=pace)) and g["score"] > got["score"] + 0.3]
        if not better:
            break
        got = max(better, key=lambda g: g["score"])
    return got


def turned(events, got):
    """The tune may have been found from its middle on: it begins where the playing begins, most of the times it begins anew."""
    size, places = len(got["tune"]), got["places"]
    gaps = np.diff([e["at"] for e in events], prepend=events[0]["at"] - 9)
    usual, votes = float(np.median(gaps)), Counter()
    for i, p in enumerate(places):
        if p is not None and (i == 0 or i in got["starts"] or gaps[i] > 2.5 * max(usual, got["tune"][p - 1][1] * got["pace"])):
            votes[p] += 4 if i == 0 else 1
    waits = [w for _, w in got["tune"]]
    rest = lambda p: float(np.clip(np.log2(max(waits[p - 1], 0.02) / max(float(np.median(waits)), 0.02)), -1, 1.5))  # tunes begin after a long note
    ways = [got["tune"][k:] + got["tune"][:k] for k in range(size)]
    fits = scores(events, ways, got["pace"])  # beginning here, would the playing make sense?
    if by := max(range(size), key=lambda p: (fits[p] + 0.3 * min(votes[p], 6) + rest(p), -p)):
        score, places, starts = walk(events, ways[by], got["pace"])
        got = got | {"tune": ways[by], "places": places, "starts": starts, "score": score - PRICE * size}
    return got


# --- the rhythm ---

LENGTHS = {1: 0.30, 2: 0.0, 3: 0.40, 4: 0.0, 6: 0.14, 8: 0.03, 10: 0.5, 12: 0.14, 14: 0.5, 16: 0.08, 20: 0.4, 24: 0.25, 32: 0.2}  # in sixteenths, and how odd each is
BENDS = np.arange(-7, 8) * 0.07  # the tempo leaning, in octaves of speed


MOVE, STAY = 0.12, 0.05  # what a change of tempo costs, and staying away from the usual one


def rhythm(waits, bpm=None):
    """Sixteenths for each wait, the tempo, and how much the tempo leans at each note (1 is as usual, 1.2 a fifth slower).
    The waits are the middle of all the times a spot was played, so a stumble is gone; a slowing that is left was there most times, and is kept."""
    logs = np.log2(np.maximum(np.asarray(waits, float), 0.03))
    sizes = list(LENGTHS)
    lengths, odd = np.log2(sizes), np.array(list(LENGTHS.values()))
    beats = np.array([bpm] if bpm else np.arange(56, 176, 2), float)
    move = MOVE * np.abs(BENDS[:, None] - BENDS[None, :]) / 0.07
    off = logs[:, None, None, None] - np.log2(15 / beats)[None, :, None, None] - BENDS[None, None, :, None] - lengths  # note, tempo, lean, length
    cost = (off / 0.16) ** 2 * 0.5 + odd * 2.0 + (STAY * np.where(BENDS < 0, 4, 1) * np.abs(BENDS / 0.07))[None, None, :, None]  # slowing down is an old habit of tunes, speeding up is not
    # where in the beat a note starts matters too: long notes seldom start between eighths
    place = np.array([[0.0 if at == 0 else (0.15 if n >= 8 else 0.0) if at == 2 else 0.7 if n >= 2 else 0.0 for n in sizes] for at in range(4)])
    total = np.full((len(beats), len(BENDS), 4), 1e9)
    total[:, :, 0] = 0.0
    trail = []
    for k in range(len(logs)):
        if k:
            ways = total[:, None, :, :] + move[None, :, :, None]
            lean_from = ways.argmin(2)
            total = ways.min(2)
        else:
            lean_from = np.broadcast_to(np.arange(len(BENDS))[None, :, None], total.shape)
        new, size_of = np.full(total.shape, 1e9), np.zeros(total.shape, int)
        for q, n in enumerate(sizes):
            for at in range(4):
                to, v = (at + n) % 4, total[:, :, at] + cost[k, :, :, q] + place[at, q]
                less = v < new[:, :, to]
                new[:, :, to] = np.where(less, v, new[:, :, to])
                size_of[:, :, to] = np.where(less, q * 4 + at, size_of[:, :, to])
        trail.append((lean_from, size_of))
        total = new
    ends = total.reshape(len(beats), -1)
    b = int((ends.min(1) / len(logs) + 0.35 * (np.log2(beats / 100) / 0.5) ** 2).argmin())
    p, to = divmod(int(ends[b].argmin()), 4)
    rows, lean = [], []
    for lean_from, size_of in reversed(trail):
        q, at = divmod(int(size_of[b, p, to]), 4)
        rows.append(sizes[q])
        lean.append(float(2 ** BENDS[p]))
        p, to = int(lean_from[b, p, at]), at
    rows, lean, beat = rows[::-1], lean[::-1], float(beats[b])
    if not bpm:  # the exact tempo, from the notes played at the usual one
        same = [w / r for w, r, q in zip(waits, rows, lean) if abs(q - 1) < 0.06]
        if len(same) >= 3:
            beat = 15 / float(np.median(same))
    k = 0
    while k < len(lean):  # a hair faster or slower is no slowing
        end = next((q for q in range(k, len(lean)) if abs(lean[q] - 1) < 0.01), len(lean))
        if end > k and (max(abs(np.log2(q)) for q in lean[k:end]) < 0.2 or end - k < 2):
            lean[k:end] = [1.0] * (end - k)
        k = max(end, k + 1)
    return rows, round(beat, 1), lean


# --- everything together ---


def halves(events, most=3):
    """Ways to cut the playing in two at its longest pauses, for when it holds two tunes."""
    gaps = np.diff([e["at"] for e in events])
    usual = float(np.median(gaps))
    cuts = [int(i) + 1 for i in np.argsort(-gaps) if gaps[i] > 3 * usual and 12 <= i + 1 <= len(events) - 12]
    return [(events[:c], events[c:]) for c in cuts[:most]]


def apart_or_one(events, pool):
    """The playing as one tune, or cut in two where that explains it better: [(events, tune)]."""
    cut = halves(events) if len(events) >= 24 else []
    jobs = [events, *(h for two in cut for h in two)]
    got = list((pool.map if pool and len(events) > 60 else map)(tune_of, jobs))
    best, way = (got[0]["score"] if got[0] else -1e9) + 3, None
    for k, two in enumerate(cut):
        a, b = got[1 + 2 * k], got[2 + 2 * k]
        if a and b and a["score"] + b["score"] > best and min(a["score"], b["score"]) > 3:
            best, way = a["score"] + b["score"], two
    return [q for h in way for q in apart_or_one(h, pool)] if way else [(events, got[0])]


def pieces(events, most=4, pool=None):
    """The tunes in the playing, the most played first: what one tune does not explain may hold another."""
    out, left = [], apart_or_one(events, pool)
    while left and len(out) < most:
        part, got = left.pop(0)
        if not got or got["score"] < 3 and out:
            continue
        if apart := unjoined(part, got):
            left[:0] = [(q, tune_of(q)) for q in apart]
            continue
        good = np.array([p is not None and alike(frozenset(e["pitches"]), got["tune"][p][0]) > 0 for e, p in zip(part, got["places"])], float)
        near = np.convolve(good, np.ones(7) / 7, "same") / np.convolve(np.ones(len(good)), np.ones(7) / 7, "same")
        lost = near < 0.4
        edges = np.flatnonzero(np.diff(np.concatenate([[0], lost.astype(int), [0]])))
        for a, b in zip(edges[::2], edges[1::2]):
            if b - a >= 8:
                left.append((part[a:b], tune_of(part[a:b])))
        out.append(got | {"events": part})
    return out


def unjoined(events, got):
    """Two tunes, each played over and over, can be read as one long tune whose halves are hardly ever joined: then the playing of each, by itself. Otherwise nothing."""
    size = len(got["tune"])
    joined, played = Counter(), Counter(p for p in got["places"] if p is not None)
    for way in runs(got["places"], got["starts"], size):
        for p in range(way[0][1], way[-1][1]):
            joined[p % size] += 1
    cuts = [p for p in range(size) if joined[p] <= 1 and min(played[p], played[(p + 1) % size]) >= 3]
    if len(cuts) < 2:  # one place that is never joined is only where the tune ends
        return []
    parts = []
    for a, b in zip(cuts, [*cuts[1:], cuts[0] + size]):
        mine, last, some = {q % size for q in range(a + 1, b + 1)}, None, []
        for e, p in zip(events, got["places"]):
            last = p if p is not None else last
            if last in mine:
                some.append(e)
        if len(mine) >= 4 and len(some) < len(events):
            parts.append(some)
    return parts if len(parts) > 1 else []


def same_key(events, tune, pace):
    """Someone singing alone drifts, or starts again on another note: each stretch between pauses is moved to where it fits the tune best."""
    gaps = np.diff([e["at"] for e in events], prepend=events[0]["at"] - 9)
    cuts = [i for i in range(len(events)) if gaps[i] > 2.2 * float(np.median(gaps))] + [len(events)]
    out, moved = [], False
    for a, b in zip(cuts, cuts[1:]):
        some, best = events[a:b], None
        for by in sorted(range(-5, 7), key=abs):
            there = [e | {"pitches": {p + by for p in e["pitches"]}, "long": {p + by: w for p, w in e["long"].items()}} for e in some]
            fit = scores(there, [tune], pace)[0] - (2.0 if by else 0)
            if best is None or fit > best[0] + 1e-6:
                best = (fit, by, there)
            if len(some) < 4:
                break
        moved |= best[1] != 0
        out += best[2]
    return out if moved else None


# --- steady playing with two hands ---


def pulse(events):
    """The beats in steady playing, in seconds, wandering with the player; and how close to them (or halfway) the notes are, 0 to 1."""
    t, step = np.array([e["at"] for e in events]), 0.01
    weight = np.array([0.5 + 0.5 * len(e["pitches"]) for e in events])
    when = np.arange(t[0] - 1.4, t[-1] + 0.15, step)
    onset = np.zeros(len(when))
    for a, b in zip(t, weight):
        onset += b * np.exp(-0.5 * ((when - a) / 0.035) ** 2)
    best = None
    for per in np.geomspace(0.36, 0.95, 48):
        s, back = onset.copy(), np.full(len(when), -1)
        d = np.arange(int(per * 0.75 / step), int(per * 1.3 / step))
        cost = 30 * np.log2(d * step / per) ** 2
        for i in range(d[-1] + 1, len(when)):
            ways = s[i - d] - cost
            k = int(ways.argmax())
            s[i], back[i] = onset[i] + ways[k], i - d[k]
        i = len(when) - d[-1] + int(s[-d[-1]:].argmax())
        total, beats = float(s[i]), []
        while i >= 0:
            beats.append(when[i])
            i = back[i]
        if best is None or total / len(beats) ** 0.5 > best[0]:
            best = (total / len(beats) ** 0.5, np.array(beats[::-1]))
    beats = best[1][best[1] > t[0] - 0.15]
    if len(beats) < 8:
        return beats, 0.0
    at = np.interp(t, beats, np.arange(len(beats)))
    return beats, float(np.average(np.abs(at * 2 - np.round(at * 2)) < 0.24, weights=weight))


def shape(pitches):
    """A beat as it is compared: which notes, in any octave, and how high the top one is."""
    return {p % 12 for p in pitches} | {100 + max(pitches)} if pitches else {99}


def locked(shapes, want):
    """The place in the tune of each beat, when a beat always leads to the next one, or else to a fresh start somewhere (a bar again, or from the top)."""
    size = len(want)
    fit = np.array([[alike(a, b) for b in want] for a in shapes])
    here = np.arange(size)
    bar = 3 if size % 3 == 0 and size % 4 else 4
    off = (here[None, :] - here[:, None] - 1) % size  # from, to: how far that is from just going on
    cost = np.where(off == 0, 0.0, np.where(off % bar == 0, 3.0, 5.0)) - np.where((here[None, :] == 0) & (off > 0), 1.0, 0.0)  # starting over keeps the beat of the bar more often than not
    total, came = fit[0] - np.where(here == 0, 0, 1.5), []
    for k in range(1, len(shapes)):
        ways = total[:, None] - cost
        came.append(ways.argmax(0))
        total = ways.max(0) + fit[k]
    places = [int(total.argmax())]
    for c in reversed(came):
        places.append(int(c[places[-1]]))
    places = places[::-1]
    return places, [0] + [k for k in range(1, len(places)) if places[k] != (places[k - 1] + 1) % size]


def by_beat(events):
    """Steady playing compared beat by beat, so that a left hand that wanders, or a fill here and there, does not hide that it is the same piece. None if it does not repeat."""
    beats, steady = pulse(events)
    if steady < 0.8 or len(beats) < 12:
        return None
    usual = float(np.median(np.diff(beats)))
    edges = np.append(beats, beats[-1] + usual)
    bars = [[] for _ in beats]  # for each beat: (sixteenth, note, loudness, length in sixteenths)
    for e in events:
        k = int(np.clip(np.searchsorted(edges, e["at"] + 0.13 * usual, "right") - 1, 0, len(beats) - 1))
        slot = int(np.clip(round((e["at"] - edges[k]) / (edges[k + 1] - edges[k]) * 4), 0, 3))
        bars[k] += [(slot, p, e["loud"], e["long"][p] / usual * 4) for p in e["pitches"]]
    steps = [{"at": i * 1.0, "end": i + 1.0, "pitches": shape([p for q, p, _, _ in b if q == 0] or [p for _, p, _, _ in b]), "loud": 0.7, "sure": 1.0, "long": {}} for i, b in enumerate(bars)]
    usually = lambda size: next((b for n, b in ((32, 5.0), (16, 4.0), (8, 2.5), (4, 1.0)) if size % n == 0), 0.0)  # most tunes come in fours; a nudge, no more
    some = [(a, n) for n in (8, 12, 16, 24, 32, 48, 64) for a in range(len(steps) - n + 1) if len(steps) >= 1.6 * n]
    guesses = [[(frozenset(e["pitches"]), 1.0) for e in steps[a:a + n]] for a, n in some]
    first = sorted(zip((v - PRICE * len(t) + usually(len(t)) for v, t in zip(scores(steps, guesses, 1.0), guesses)), range(len(some))), key=lambda q: (-q[0], q[1]))
    ways = [g for _, k in first[:5] if (g := settle(steps, guesses[k]))] + [g for g in [tune_of(steps)] if g]
    got = max(ways, key=lambda g: g["score"] + usually(len(g["tune"])), default=None)
    if not got:
        return None
    got = turned(steps, got)
    shapes = [frozenset(e["pitches"]) for e in steps]
    want = [p for p, _ in got["tune"]]
    for _ in range(3):  # every round keeps to the beat; what the rounds say is settled again after each look
        places, starts = locked(shapes, want)
        for p in range(len(want)):
            there = [shapes[k] for k, q in enumerate(places) if q == p]
            if there:
                want[p] = max(reversed(there), key=lambda w: sum(alike(w, v) for v in there))
    if places[0] and alike(shapes[0], want[places[0]]) > 0:  # what is played first is where it begins
        by = places[0]
        want = want[by:] + want[:by]
        places = [(p - by) % len(want) for p in places]
    got |= {"places": places, "starts": starts, "tune": [(w, 1.0) for w in want]}
    return got | {"beats": beats, "bars": bars, "steps": steps}


def written_by_beat(got, bpm=None):
    """Like `written`: for each beat, what was played there in most rounds. Fills that came once are left out, and offered as another way."""
    size, there = len(got["tune"]), defaultdict(list)
    for k, p in enumerate(got["places"]):
        if p is not None:
            there[int(p)].append(k)
    spots = []
    for p in range(size):
        rounds = there[p]
        if not rounds:
            continue
        ways = {k: defaultdict(set) for k in rounds}
        for k in rounds:
            for slot, q, _, _ in got["bars"][k]:
                ways[k][slot].add(q)
        for slot in range(4):
            said = Counter(q for k in rounds for q in ways[k][slot])
            keep = frozenset(q for q, c in said.items() if c > len(rounds) / 2 or c == len(rounds) / 2 and q in ways[rounds[-1]][slot])
            whole = Counter(frozenset(ways[k][slot]) for k in rounds if ways[k][slot])
            if not keep and slot == 0 and whole:  # different each time: the way most like the others, the latest if that is a tie
                keep = max((frozenset(ways[k][0]) for k in rounds if ways[k][0]), key=lambda w: sum(len(w & v) / len(w | v) * c for v, c in whole.items()))
            if not keep:
                continue
            mine = [(q, loud, long) for k in rounds for at, q, loud, long in got["bars"][k] if at == slot and q in keep]
            right = sum(bool(ways[k][slot]) and len(keep & ways[k][slot]) / len(keep | ways[k][slot]) >= 0.5 for k in rounds)
            others = [sorted(w) for w, _ in whole.most_common() if w != keep][:3]
            spots.append({"row": 4 * p + slot, "pitches": sorted(keep), "long": {str(q): max(1, round(float(np.median([n for r, _, n in mine if r == q])) + 0.2)) for q in keep},
                          "times": len(rounds), "right": right, "others": others, "pick": 0, "loud": round(float(np.median([v for _, v, _ in mine])), 2), "lean": 1.0,
                          "unsure": len(rounds) < 2 or right <= len(rounds) / 2})
    rows = 4 * size
    for a, b in zip(spots, [*spots[1:], {"row": rows}]):
        a["wait"] = b["row"] - a["row"]
    bar = 12 if size % 3 == 0 and size % 4 else 16
    return {"spots": spots, "rows": -(-rows // bar) * bar, "bar": bar, "played_rows": rows, "bpm": bpm or round(60 / float(np.median(np.diff(got["beats"]))), 1),
            "times": round(float(np.median([len(there[p]) for p in range(size)]))), "events": len(got["steps"]), "by_beat": True}


def understand(notes, single=False, sings=False, bpm=None, workers=4):
    """What was meant, from all that was played: [{"notes": [{"row", "end_row", "midi", "loud", "sure", "spot"}], "spots", "rows", "bpm", "lean", "times"}].
    notes: [{"on", "off", "midi", "loud", "sure"}] in seconds. A spot is one moment of the tune: what was played there, how often, and what else it may be."""
    events = group(notes, 0.0 if single else 0.06)
    if len(events) < 3:
        return []
    with ProcessPoolExecutor(workers) if workers > 1 and len(events) > 60 else nullcontext() as pool:
        early = pool.submit(by_beat, events) if pool and not sings else None
        found = pieces(events, pool=pool)
        if sings and found and (moved := same_key(events, found[0]["tune"], found[0]["pace"])):
            found = pieces(moved, pool=pool)
        early = early and early.result()
    out = [written(g, bpm) for g in found]
    lost = not out or out[0]["times"] < 2 or sum(q["unsure"] for q in out[0]["spots"]) > 0.35 * len(out[0]["spots"])
    if lost and not sings and len(events) >= 24 and (steady := early or by_beat(events)):
        found = written_by_beat(steady, bpm)
        if found["times"] >= 2:
            return [found | {"events": len(events)}]
    return out


def written(got, bpm=None):
    events, tune, size = got["events"], got["tune"], len(got["tune"])
    ways = runs(got["places"], got["starts"], size)
    there, passed = defaultdict(list), Counter()
    for way in ways:
        for i, p in way:
            there[p % size].append(i)
        for p in range(way[0][1], way[-1][1] + 1):
            passed[p % size] += 1
    waits = [w * got["pace"] for _, w in tune]
    rows, beat, lean = rhythm(waits, bpm)
    spots, at = [], 0
    for p, (pitches, _) in enumerate(tune):
        said = Counter(frozenset(events[i]["pitches"]) for i in there[p])
        times, right = max(1, passed[p]), said[pitches]
        others = [sorted(q) for q, c in said.most_common() if q != pitches and c >= max(1, 0.15 * times)][:3]
        long = {}
        for q in pitches:
            held = [events[i]["long"][q] for i in there[p] if q in events[i]["long"]]
            long[q] = max(1, round((float(np.median(held)) if held else waits[p]) / (15 / beat * lean[p]) + 0.2))
        spots.append({"row": at, "wait": rows[p], "pitches": sorted(pitches), "long": {str(q): v for q, v in long.items()}, "times": times, "right": right, "others": others, "pick": 0,
                      "loud": round(float(np.median([events[i]["loud"] for i in there[p]] or [0.7])), 2), "lean": round(lean[p], 2), "unsure": right < 2 or right < 0.55 * times})
        at += rows[p]
    bar = 12 if at % 12 == 0 and at % 16 else 16  # the last wait holds a pause as well, so the end may be stretched to a whole bar
    whole = -(-at // bar) * bar
    if whole - bar > spots[-1]["row"] and at - (whole - bar) <= spots[-1]["wait"] / 2:  # the last note was held on a little, or there was a breath after it
        whole -= bar
        spots[-1]["wait"] = whole - spots[-1]["row"]
        at = whole
    if np.median([q["times"] for q in spots]) < 2:  # once is no habit: no slowing down to keep
        for q in spots:
            q["lean"] = 1.0
    return {"spots": spots, "rows": whole, "bar": bar, "played_rows": at, "bpm": beat, "times": round(float(np.median([s["times"] for s in spots]))), "events": len(events)}


def notes_of(tune, straight=False):
    """The notes to write, with what was chosen at each spot."""
    out = []
    for k, s in enumerate(tune["spots"]):
        chosen = s["pitches"] if not s["pick"] else s["others"][s["pick"] - 1]
        for q in chosen:
            long = s["long"].get(str(q), s["wait"])
            if s["wait"] - long <= max(1, s["wait"] // 4):  # let go just before the next: one smooth line
                long = max(long, s["wait"])
            out.append({"row": s["row"], "end_row": min(tune["rows"], s["row"] + long), "midi": q, "loud": s["loud"], "sure": 0.4 if s["unsure"] and not s.get("settled") else 1.0, "spot": k})
    for i, n in enumerate(out):  # the same note again ends it
        again = next((q for q in out[i + 1:] if q["midi"] == n["midi"] and q["row"] > n["row"]), None)
        if again:
            n["end_row"] = min(n["end_row"], again["row"])
    return out


def slowings(tune):
    """Where the tempo leans on purpose: [(row, bpm)], back to normal included."""
    out, now = [], 1.0
    for s in tune["spots"]:
        if abs(s["lean"] - now) > 0.04:
            now = s["lean"]
            out.append((s["row"], max(32, round(tune["bpm"] / now))))
    return out + ([(tune["played_rows"], round(tune["bpm"]))] if now != 1.0 and tune["played_rows"] < tune["rows"] else [])


def listened(x, rate, plucked, skip=0.0, begin=0.0, end=1e9):
    """The notes that start between begin and end, in the whole recording's time. x starts `skip` seconds before begin."""
    from .listen import fixing, guitar_notes, voice_notes

    got = guitar_notes(x, rate, 0.0, 0.12) if plucked else voice_notes(x, rate, 0.0, 0.12, fixing(8))
    moved = [n | {"start": n["start"] - skip + begin, "end": n["end"] - skip + begin} for n in got]
    return [n for n in moved if begin <= n["start"] < end]


def heard(x, rate, plucked, workers=4):
    """Notes in the sound of a voice or a guitar, with no beat to go by: [{"on", "off", "midi", "loud", "sure"}]."""
    from .listen import tuning_of

    peak = float(np.abs(x).max()) if len(x) else 0
    if peak < 0.02 or len(x) < rate * 0.5:
        return []
    if len(x) > 40 * rate and workers > 1:  # long: in parts, side by side, cut where it is quietest
        block = rate // 20
        loud = np.sqrt(np.mean(x[:len(x) // block * block].reshape(-1, block) ** 2, axis=1))
        cuts = [0]
        while len(x) - cuts[-1] > 30 * rate:
            at = cuts[-1] // block + 17 * 20
            cuts.append((at + int(loud[at:at + 6 * 20].argmin())) * block + block // 2)
        cuts.append(len(x))
        with ProcessPoolExecutor(workers) as pool:
            got = [n for part in pool.map(listened, *zip(*[(x[max(0, a - rate):b + 2 * rate], rate, plucked, min(a, rate) / rate, a / rate, b / rate) for a, b in zip(cuts, cuts[1:])])) for n in part]
    else:
        got = listened(x, rate, plucked)
    if not got:
        return []
    raw, long = np.array([n["pitch"] for n in got]), np.array([n["end"] - n["start"] for n in got])
    tuning = tuning_of(raw, long / (0.15 + np.array([n["wobble"] for n in got])))
    top = max(n["db"] for n in got)
    out = []
    for n, p in zip(got, raw - tuning):
        off = abs(p - round(p))
        out.append({"on": n["start"], "off": n["end"], "midi": int(round(p)), "loud": round(float(np.clip(10 ** ((n["db"] - top) / 40), 0.2, 1)), 2), "sure": round(float(np.clip(1.2 - 1.6 * off, 0.3, 1) * min(1, n["clarity"] / 0.9)), 2)})
    return out
