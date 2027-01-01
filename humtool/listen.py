"""Turns a recorded hum into notes on the tracker's grid, keeping what was really sung.

Time zero is the first beat after the count-in. Pitches are MIDI numbers (60 = middle C,
which smpltrckr writes C-2 with its generated 32-byte waveforms).
"""
import re

import numpy as np

NAMES = ["C-", "C#", "D-", "D#", "E-", "F-", "F#", "G-", "G#", "A-", "A#", "B-"]
MAJOR, MINOR = (0, 2, 4, 5, 7, 9, 11), (0, 2, 3, 5, 7, 8, 10)
# How well each scale step fits a key (Krumhansl-Kessler)
PROFILES = {
    "major": np.array([6.35, 2.23, 3.48, 2.33, 4.38, 4.09, 2.52, 5.19, 2.39, 3.66, 2.29, 2.88]),
    "minor": np.array([6.33, 2.68, 3.52, 5.38, 2.60, 3.53, 2.54, 4.75, 3.98, 2.69, 3.34, 3.17]),
}
LOWEST, HIGHEST = 48, 83  # C-1 to B-3
FRAME = 0.016


def fixing(level):
    """What each step of the FIX dial (0 to 10) does. Costs are in semitones: how far a note may
    be moved from what was sung to satisfy that rule."""
    def line(*points):
        return float(np.interp(level, [0, 2, 5, 8, 10], points))

    return {
        "key": line(0, 0.1, 0.4, 1.2, 9),       # leaving the key
        "chord": line(0, 0, 0.15, 0.5, 0.8),    # a strong or long note outside the song's chord
        "leap": line(0, 0, 0, 0.3, 0.5),        # awkward jumps
        "odd": line(0, 0.05, 0.15, 0.4, 0.8),   # a note on an odd row
        "settled": round(line(0, 5, 6, 8, 10)), # frames a pitch must hold to be a note
        "tidy": level >= 2,
    }


def note_name(midi):
    return f"{NAMES[midi % 12]}{midi // 12 - 3}"


def parse_key(text):
    m = re.fullmatch(r"\s*([A-Ga-g])([#b]?)\s*(m|min|minor|maj|major)?\s*", text)
    if not m:
        raise ValueError(f"cannot read the key {text!r}: write it like Am, C, F# or Bbm")
    root = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}[m[1].upper()]
    root += {"#": 1, "b": -1, "": 0}[m[2]]
    return root % 12, "minor" if m[3] in ("m", "min", "minor") else "major"


def key_name(key):
    return f"{NAMES[key[0]].rstrip('-')} {key[1]}"


def scale(key):
    return {(key[0] + s) % 12 for s in (MINOR if key[1] == "minor" else MAJOR)}


def track(audio, rate):
    """Pitch (MIDI, fractional), confidence and loudness (dB) every 16 ms."""
    from swift_f0 import SwiftF0

    r = SwiftF0(threads=2).detect(np.asarray(audio, dtype=np.float32), rate, fmin=50, fmax=1100)
    hz = np.where(np.isfinite(r.pitch_hz) & (r.pitch_hz > 0), r.pitch_hz, 1.0)
    return np.array(r.timestamps), 69 + 12 * np.log2(hz / 440), np.array(r.confidence), loudness(audio, rate, r.timestamps)


def loudness(audio, rate, times, width=0.032):
    total = np.concatenate([[0.0], np.cumsum(np.asarray(audio, dtype=np.float64) ** 2)])
    a = np.clip(((np.asarray(times) - width / 2) * rate).astype(int), 0, len(audio) - 1)
    b = np.clip(a + int(width * rate), 1, len(audio))
    return 10 * np.log10((total[b] - total[a]) / np.maximum(b - a, 1) + 1e-10)


def tuning_of(pitches, weights):
    """How far the singer sits from standard pitch, -0.5 to 0.5 semitone."""
    if not len(pitches):
        return 0.0
    return float(np.angle(np.sum(weights * np.exp(2j * np.pi * np.asarray(pitches)))) / (2 * np.pi))


def path(pitch, voiced):
    """Most likely run of steady notes (Viterbi). Returns a semitone per frame, or -1."""
    low, high = int(pitch[voiced].min()) - 1, int(pitch[voiced].max()) + 2
    states = np.arange(low, high + 1)
    n = len(states)
    cost = np.concatenate([[0.0], np.full(n, 3.0)])
    back = np.zeros((len(pitch), n + 1), dtype=int)
    for i in range(len(pitch)):
        change = 5.0 + cost[1:].min()
        best_note = 1 + int(cost[1:].argmin())
        stay = cost.copy()
        frm = np.arange(n + 1)
        if cost[0] + 3 < change:
            change, best_note = cost[0] + 3, 0
        jump = stay[1:] > change
        stay[1:][jump] = change
        frm[1:][jump] = best_note
        quiet = 1 + int(cost[1:].argmin())
        if cost[quiet] + 3 < stay[0]:
            stay[0], frm[0] = cost[quiet] + 3, quiet
        if voiced[i]:
            emit = np.concatenate([[1.6], np.minimum(np.abs(pitch[i] - states), 2.0)])
        else:
            emit = np.concatenate([[0.0], np.full(n, 1.2)])
        cost, back[i] = stay + emit, frm
    out = np.zeros(len(pitch), dtype=int)
    s = int(cost.argmin())
    for i in range(len(pitch) - 1, -1, -1):
        out[i] = s
        s = back[i, s]
    return np.where(out > 0, low + out - 1, -1)


def dips(loud, a, b):
    """Frames inside a note where the loudness drops and comes back: a repeated note."""
    cuts, reach, last = [], 14, a
    for i in range(a + 5, b - 5):
        if loud[i] > loud[max(a, i - 3):i + 4].min():
            continue
        left, right = loud[max(last, i - reach):i].max(), loud[i + 1:min(b, i + reach)].max()
        if min(left, right) - loud[i] >= 6 and i - last >= 5:
            cuts.append(i)
            last = i
    return cuts


def pushes(loud, a, b):
    """Frames inside a note where the singer pushes again without a pause: also a repeated note.

    The loudness jumps within 80 ms to clearly more than it was in the last 200 ms. The swell
    of a vibrato does not count: its peaks are all about as loud."""
    cuts, last = [], a
    for i in range(a + 12, b - 4):
        if i - last < 10 or loud[i] < loud[i - 2:i + 3].max():
            continue
        before = loud[max(last + 3, i - 16):i - 4]
        if len(before) < 4:
            continue
        rise = loud[i] - loud[i - 5:i].min()
        gain, dip = loud[i] - before.max(), before.max() - loud[i - 6:i].min()
        if rise >= 2.5 and gain + 0.5 * max(0.0, dip) >= 3.2 and gain > 1:
            last = i - 5 + int(np.argmax(np.diff(loud[i - 5:i + 1])))
            cuts.append(last)
    return cuts


def same_octave(pitch, conf):
    """Undoes sudden jumps of exactly an octave: the detector's mistake, no voice moves that fast."""
    out, move = pitch.copy(), 0
    for i in range(1, len(pitch)):
        if conf[i] < 0.5 or conf[i - 1] < 0.5:
            move = 0
            continue
        jump = pitch[i] - pitch[i - 1]
        if 10.8 < abs(jump) < 13.2:
            move -= 12 * int(np.sign(jump))
            move = int(np.clip(move, -12, 12))
        out[i] += move
    if (conf > 0.7).any():  # and it may sit two octaves off for a whole note
        away = out - np.median(out[conf > 0.7])
        out -= np.where(np.abs(away) > 17, 12 * np.round(away / 12), 0)
    return out


SAG = 0.45


def nudges(pitch, loud, a, b):
    """Repeated notes marked by a small dip in both loudness and pitch, as in a quick "da-da"."""
    found = []
    for i in range(a + 7, b - 6):
        around = loud[i - 3:i + 4]
        if loud[i] > around.min() or (found and i - found[-1] < 9):
            continue
        dip = min(loud[max(a, i - 8):i].max(), loud[i + 1:min(b, i + 8)].max()) - loud[i]
        sides = min(pitch[max(a, i - 6):i].max(), pitch[i + 1:min(b, i + 7)].max())
        if dip >= 3 and sides - pitch[i - 1:i + 2].min() >= SAG:
            found.append(i)
    gaps = np.diff(found)
    if len(found) >= 3 and gaps.max() < 15 and gaps.max() - gaps.min() <= 3:
        return []  # that regular and quick is vibrato
    return found


def split(pitch, voiced, loud):
    """Frame ranges of the notes, and whether each was clearly started afresh on the same pitch."""
    steps = path(pitch, voiced)
    edges = np.flatnonzero(np.diff(steps)) + 1
    runs = [(a, b, steps[a]) for a, b in zip([0, *edges], [*edges, len(steps)]) if steps[a] >= 0]
    parts = []
    for a, b, s in runs:
        cuts = dips(loud, a, b)
        cuts += [c for c in pushes(loud, a, b) if all(abs(c - d) > 7 for d in cuts)]
        cuts += [c for c in nudges(pitch, loud, a, b) if all(abs(c - d) > 7 for d in cuts)]
        points = [a, *sorted(cuts), b]
        parts += [[x, y, s, x != a] for x, y in zip(points, points[1:])]
    notes = []
    for i, (a, b, s, fresh) in enumerate(parts):
        following = parts[i + 1] if i + 1 < len(parts) else None
        if b - a < 6 and following and following[0] == b and abs(following[2] - s) <= 3:
            following[0], following[3] = a, following[3] or parts[i][3]  # a quick slide into the next note belongs to that note
        elif b - a >= 5:
            notes.append((a, b, fresh))
    return notes


def describe(t, pitch, conf, loud, a, b):
    """What was sung between two frames, in raw figures."""
    k = np.arange(a, b)
    k = k[conf[k] > 0.5]
    if len(k) < 3:
        return None
    p = pitch[k]
    body = p[int(len(p) * 0.3):max(int(len(p) * 0.9), int(len(p) * 0.3) + 1)]
    centre = float(np.median(body))
    note = {
        "start": float(t[a]), "end": float(t[b - 1] + FRAME), "pitch": centre,
        "wobble": float(np.percentile(np.abs(body - centre), 80)),
        "clarity": float(conf[k].mean()), "db": float(np.percentile(loud[a:b], 80)), "feel": [], "slide": 0.0,
    }
    # the roll into a note often starts just before the note counts as begun
    early = [i for i in range(max(0, a - 5), a + 3) if conf[i] > 0.6 and abs(pitch[i] - centre) < 9]
    lead = max((float(pitch[i]) - centre for i in early), key=abs, default=0.0)
    if len(early) < 3 or abs(np.median(p[:2]) - centre) < 0.25:  # a clean step, not a roll
        lead = float(np.median(p[:3])) - centre
    tail = float(np.median(p[-3:])) - centre
    if abs(lead) > 0.8:
        note["slide"] = round(float(np.clip(lead, -4, 4)), 2)  # where it started, from the note's pitch
        note["feel"].append(f"slides {'up' if lead < 0 else 'down'} into it from {abs(lead):.1f} semitones away")
    if abs(tail) > 0.8 and len(p) > 10:
        note["feel"].append(f"{'falls' if tail < 0 else 'rises'} {abs(tail):.1f} semitones at the end")
    if len(body) >= 20:
        x = (body - np.polyval(np.polyfit(np.arange(len(body)), body, 1), np.arange(len(body)))) * np.hanning(len(body))
        power = np.abs(np.fft.rfft(x, 256))
        f = np.fft.rfftfreq(256, FRAME)
        peak = f[power.argmax()]
        if 4 <= peak <= 8 and note["wobble"] > 0.18:
            note["feel"].append(f"vibrato, about {peak:.0f} per second")
    return note


def join_slides(notes, loud, spans, row):
    """A short note sung in one breath into one a semitone or so higher is a slide.
    Falling steps are left alone unless tiny (an overshoot): those are usually part of the tune."""
    out = []
    for i, n in enumerate(notes):
        if out and out[-1].get("lead_in"):
            before = out.pop()
            step = before["pitch"] - n["pitch"]
            n = {**n, "start": before["start"], "slide": round(step, 2), "feel":
                 [f"slides {'up' if step < 0 else 'down'} into it from {abs(step):.1f} semitones away"]
                 + [f for f in n["feel"] if "into it" not in f]}
        if i + 1 < len(notes):
            after, a, b = notes[i + 1], *spans[i]
            nxt = spans[i + 1][0]
            joined = nxt - b <= 4 and loud[max(a, b - 2):nxt + 3].min() > min(n["db"], after["db"]) - 6
            brief = n["end"] - n["start"] < min(0.18, 1.5 * row) and after["end"] - after["start"] > 1.4 * (n["end"] - n["start"])
            tiny = n["end"] - n["start"] < 0.13
            if joined and brief and (0 < after["pitch"] - n["pitch"] < 1.6 or tiny and abs(after["pitch"] - n["pitch"]) < 1.6):
                n = {**n, "lead_in": True}
        out.append(n)
    return out


def settled(pitch, a, b):
    """The longest time, in frames, that the pitch stays within half a semitone."""
    best, i = 0, a
    for j in range(a, b):
        while pitch[i:j + 1].max() - pitch[i:j + 1].min() > 0.5:
            i += 1
        best = max(best, j + 1 - i)
    return best


def drop_passing(notes, spans, pitch, loud, enough):
    """A pitch the voice only passes through, with no new push of sound, belongs to a roll."""
    held = [settled(pitch, a, b) for a, b in spans]

    def flows(i):  # from note i into the next one, in one breath
        b, c = spans[i][1], spans[i + 1][0]
        return c - b <= 4 and loud[c:c + 5].max() - loud[max(spans[i][0], b - 3):c + 1].min() < 3.5

    out, out_spans, start = [], [], None
    for i, n in enumerate(notes):
        a, b = spans[i]
        if start is not None:  # what came before was the roll into this note
            lead = float(np.clip(pitch[start] - n["pitch"], -4, 4))
            n = {**n, "start": n["start"] - (a - start) * FRAME, "slide": round(lead, 2),
                 "feel": [f"slides {'up' if lead < 0 else 'down'} into it from {abs(lead):.1f} semitones away"]
                 + [f for f in n["feel"] if "into it" not in f]}
            a, start = start, None
        if held[i] < enough:
            if i + 1 < len(notes) and held[i + 1] > held[i] and flows(i):
                start = a
                continue
            if out and out_spans[-1][1] == spans[i - 1][1] and flows(i - 1) and spans[i][0] == a:
                out[-1] = {**out[-1], "end": n["end"], "feel": out[-1]["feel"] + ["wanders off at the end"]}
                out_spans[-1] = (out_spans[-1][0], b)
                continue
        out.append(n)
        out_spans.append((a, b))
    return out, out_spans


def best_line(sung, length, rows, row, beat, inside, chords, fix):
    """The melody that stays closest to what was sung and still makes musical sense: in the key,
    on the song's chords where it counts, without awkward jumps. All notes are weighed together."""
    layers = []
    for i, p in enumerate(sung):
        chord = chords[rows[i]] if chords and 0 <= rows[i] < len(chords) else None
        weight = 1.0 if rows[i] % beat == 0 or length[i] > 3 * row else 0.3
        options = {}
        for c in range(int(np.floor(p)) - 2, int(np.ceil(p)) + 3):
            cost = abs(p - c)
            if c % 12 not in inside:
                cost += fix["key"]
            if chord and c % 12 not in chord:
                cost += fix["chord"] * weight
            if layers:
                def reach(q):
                    jump = abs(c - q)
                    return layers[-1][q][0] + fix["leap"] * ((jump == 6) + (jump in (10, 11)) + 2 * (jump > 12))
                q = min(layers[-1], key=reach)
                options[c] = (reach(q) + cost, q)
            else:
                options[c] = (cost, None)
        layers.append(options)
    out, c = [], min(layers[-1], key=lambda k: layers[-1][k][0])
    for options in reversed(layers):
        out.append(c)
        c = options[c][1]
    return out[::-1]


def misfit(starts, row, every):
    """How badly the notes fit a grid of every so many rows: 0 is perfect, 0.25 is chance."""
    x = np.asarray(starts) / (every * row)
    return min(float(np.mean(np.abs(x - g - np.round(x - g)))) for g in np.arange(0, 1, 0.04))


def find_key(pitches, weights):
    """Best key and runner-up, with how clearly the first one wins."""
    chroma = np.zeros(12)
    for p, w in zip(pitches, weights):
        chroma[int(round(p)) % 12] += w
    scored, total = [], max(float(chroma.sum()), 1e-9)
    last = int(round(pitches[-1])) % 12 if len(pitches) else -1
    for mode, prof in PROFILES.items():
        for root in range(12):
            c = np.corrcoef(chroma, np.roll(prof, root))[0, 1] if chroma.std() else 0.0
            # tunes keep to their scale and usually end on its root
            inside = sum(chroma[d] for d in scale((root, mode))) / total
            scored.append((float(np.nan_to_num(c)) + 2.5 * inside + 0.12 * (last == root), (root, mode)))
    scored.sort(key=lambda s: -s[0])
    return scored[0][1], scored[1][1], scored[0][0] - scored[1][0]


def find_lag(starts, row, odd_cost=0.12):
    """The steady lateness of the whole take: sound-card delay plus the singer's."""
    if not len(starts):
        return 0.0
    best = (1e9, 0.0)
    limit = min(0.15, row * 0.9)
    for lag in np.arange(-0.04, limit, 0.005):
        x = (np.asarray(starts) - lag) / row
        off = np.abs(x - np.round(x))
        # an odd row costs a little, so a steady lag is not taken for off-beat singing
        cost = np.mean(np.minimum(np.abs(x - 2 * np.round(x / 2)), off + odd_cost)) + 0.06 * ((lag - 0.05) / 0.06) ** 2
        best = min(best, (cost, float(lag)))
    return best[1]


def place(starts, row, step, odd_cost, offbeat=0.0, beat=4):
    """A different row for each note, as close as possible to where it was sung."""
    x = np.asarray(starts) / row
    layers = []
    for i, v in enumerate(x):
        near = int(round(v / step)) * step
        options = {}
        for r in range(near - 3 * step, near + 4 * step, step):
            c = abs(v - r) + (odd_cost if r % 2 else offbeat if r % beat else 0)
            if i:
                prev = [(pc, pr) for pr, (pc, _) in layers[-1].items() if pr < r]
                if not prev:
                    continue
                pc, pr = min(prev)
                options[r] = (pc + c, pr)
            else:
                options[r] = (c, None)
        if not options:  # more notes than rows here: take the next free row
            pr, (pc, _) = min(layers[-1].items(), key=lambda kv: kv[1][0])
            options[pr + step] = (pc + 5, pr)
        layers.append(options)
    rows, r = [], None
    for options in reversed(layers):
        if r is None:
            r = min(options, key=lambda q: options[q][0])
        rows.append(r)
        r = options[r][1]
    return rows[::-1]


WANDER = np.round(np.arange(-1, 1.01, 0.125), 3)  # rows a singer may be early or late, on top of the steady lateness


def _follow(x, step, beat, odd_share):
    """The likeliest rows for notes at x (in rows), by a singer whose timing wanders slowly from phrase to phrase.
    odd_share: how many notes are expected between the eighths. Returns (cost, rows): costs are minus log likelihoods."""
    even, odd = -np.log(1 - odd_share), -np.log(odd_share)
    turn, back, before = np.abs(WANDER[:, None] - WANDER[None]), [], None
    for i, v in enumerate(x):
        near = int(np.floor(v))
        rows = np.array([r for r in range(near - step, near + 2 * step + 1) if r % step == 0])
        miss = np.abs(v - rows[:, None] - WANDER[None])
        cost = np.minimum(miss**2 / (2 * 0.3**2), 4 + miss) + np.where(rows % 2, odd, even + np.where(rows % beat, 0.2, 0))[:, None] + 0.15 * (WANDER / 0.35) ** 2
        if before is None:
            cost, links = cost + np.abs(WANDER), None
        else:
            reach, origin = np.full(cost.shape, np.inf), np.zeros(cost.shape, dtype=int)
            for a, r in enumerate(rows):
                if (free := np.flatnonzero(before[0] < r)).size:  # two notes never share a row
                    origin[a], reach[a] = free[before[1][free].argmin(0)], before[1][free].min(0)
            pause = min(2, max(0.5, (max(v - x[i - 1], 0.1) / 4) ** 0.5))  # after a longer wait it can have wandered further
            ways = reach[:, None, :] + turn[None] / (0.3 * pause)
            links, cost = (origin, ways.argmin(2)), cost + ways.min(2)
            if not np.isfinite(cost).any():
                return np.inf, None
        back.append((rows, links))
        before = rows, cost
    a, w = np.unravel_index(before[1].argmin(), before[1].shape)
    total, out = float(before[1][a, w]), []
    for rows, links in reversed(back):
        out.append(int(rows[a]))
        if links:
            was = links[1][a, w]
            a, w = links[0][a, was], was
    return total, out[::-1]


def place_sung(starts, row, step, beat):
    """Rows for a whole sung take, judging three things together: how late the singer is, how that wanders, and
    how syncopated the tune is. Returns (rows, steady lateness in seconds), or None if there is no way to place them."""
    x, best = np.asarray(starts) / row, (np.inf, None, 0.0)
    for lag in np.arange(0, min(0.08, row * 0.95), 0.015):
        for share, unusual in ((0.03, 1), (0.12, 0), (0.3, 0), (0.45, 1)):
            cost, rows = _follow(x - lag / row, step, beat, share)
            cost += unusual + ((lag - 0.05) / 0.015) ** 2 / 2  # the player's takes: 45 to 75 ms
            if cost < best[0]:
                best = cost, rows, float(lag)
    return best[1] and best[1:]


def guitar_notes(audio, rate, zero, row):
    from .pluck import plucks

    return plucks(audio, rate, zero, row)


def voice_notes(audio, rate, zero, row, fix):
    t, pitch, conf, loud = track(audio, rate)
    t = t - zero
    pitch = same_octave(pitch, conf)
    floor, top = np.percentile(loud, 5), np.percentile(loud, 98)
    # a pure, closed-mouth hum gets a lower confidence: accept it when the pitch holds still
    still = np.abs(np.gradient(pitch)) < 0.3
    sung_frames = (conf > 0.8) | ((conf > 0.5) & still)
    voiced = sung_frames & (loud > max(top - 35, min(floor + 6, top - 12))) & (t > -2.5 * row)
    if voiced.sum() < 5:
        return []
    steady = voiced & (np.abs(np.gradient(pitch)) < 0.15)
    first = tuning_of(pitch[steady], np.ones(steady.sum()))
    notes, spans = [], []
    for a, b, fresh in split(pitch - first, voiced, loud):
        n = describe(t, pitch, conf, loud, a, b)
        if n and notes and not fresh and spans[-1][1] == a and abs(n["pitch"] - notes[-1]["pitch"]) < 0.6 \
                and loud[a - 2:a + 3].min() > min(notes[-1]["db"], n["db"]) - 6:
            a = spans.pop()[0]  # one held note that sits between two semitones
            notes.pop()
            n = describe(t, pitch, conf, loud, a, b)
        if n:
            notes.append(n)
            spans.append((a, b))
    if not notes:
        return []

    if fix["tidy"]:
        notes, spans = drop_passing(notes, spans, pitch, loud, fix["settled"])
        notes = join_slides(notes, loud, spans, row)
    return notes


def listen(audio, rate, zero, bpm=125.0, speed=6, beat=4, key=None, to_key=None, fix=5, slides="snap",
           part="melody", octave=0, step=None, bar_beats=4, places=None, chords=None, plucked=False):
    """audio: mono take. plucked: single guitar notes, not a voice. zero: time in it of the first beat after the count-in.
    places: when singing over a song, the [position, pattern, row] of each row that played."""
    row = speed * 2.5 / bpm
    bar = beat * bar_beats
    level, fix = fix, fixing(fix)
    leave_key, odd_cost, row_step = fix["key"], fix["odd"], step or 1
    audio = np.asarray(audio, dtype=np.float32)
    out = {"bpm": bpm, "speed": speed, "row_ms": round(row * 1000, 1), "rows_per_beat": beat, "fix": level,
           "part": part, "slides": slides, "bar_rows": bar, "notes": [], "warnings": []}
    peak = float(np.abs(audio).max()) if len(audio) else 0.0
    clipped = float(np.mean(np.abs(audio) > 0.995)) if len(audio) else 0.0
    out["peak"], out["clipped_percent"] = round(peak, 3), round(clipped * 100, 2)
    if clipped > 0.0005:
        out["warnings"].append("The microphone was too loud and distorted: turn it down or move back.")
    if peak < 0.02:
        out["warnings"].append("The microphone was almost silent.")
    if len(audio) < rate * 0.3:
        return out

    notes = guitar_notes(audio, rate, zero, row) if plucked else voice_notes(audio, rate, zero, row, fix)
    if not notes:
        out["warnings"].append("I did not hear any plucked notes." if plucked else "No sung notes were found.")
        return out
    raw = np.array([n["pitch"] for n in notes])
    length = np.array([n["end"] - n["start"] for n in notes])
    tuning = tuning_of(raw, length / (0.15 + np.array([n["wobble"] for n in notes])))
    if key and abs(tuning) > 0.25:  # nearly halfway between: let the given key decide sharp or flat
        allowed = scale(parse_key(key))
        def outside(tune):
            return sum(w for p, w in zip(raw - tune, length) if int(round(p)) % 12 not in allowed)
        tuning = min((tuning, tuning - np.sign(tuning)), key=lambda c: (outside(c) + 0.1 * abs(c), abs(c)))
    sung = raw - tuning
    best, second, margin = find_key(sung, length)
    heard = parse_key(key) if key else best
    out["key"] = {"used": key_name(heard), "given": bool(key), "heard": key_name(best),
                  "or": key_name(second), "sure": bool(margin > 0.08 and len(notes) >= 5)}
    out["tuning_cents"] = round(tuning * 100)
    if not key and not out["key"]["sure"]:  # a guessed key must not bend the tune
        fix["key"] = leave_key = min(leave_key, 0.4)

    shift = 0
    if to_key:
        target = parse_key(to_key)
        shift = (target[0] - heard[0] + 6) % 12 - 6
        out["key"]["moved_to"] = key_name((target[0], heard[1]))
    inside = scale(heard)

    # Sung on the beat, or in eighths? Then other rows need clearer evidence.
    sung_at = [n["start"] for n in notes]
    pulse = 1
    if level >= 3 and not step and len(notes) >= 4:
        pulse = beat if misfit(sung_at, row, beat) < 0.13 else 2 if misfit(sung_at, row, 2) < 0.17 else 1
    offbeat = 0.0
    if pulse > 1:
        odd_cost, offbeat = (max(0.5, odd_cost), 0.0) if pulse == 2 else (0.9, 0.5)
    out["pulse"] = pulse
    lag = find_lag(sung_at, row, 0.5 if pulse > 1 or row_step == 2 else 0.12)
    out["lag_ms"] = round(lag * 1000)
    starts = [n["start"] - lag for n in notes]
    rows = place(starts, row, row_step, odd_cost, offbeat, beat)
    if level >= 5 and not plucked and pulse != beat and len(notes) >= 6 and (found := place_sung(sung_at, row, row_step, beat)):
        rows, lag = found
        out["lag_ms"], starts = round(lag * 1000), [n["start"] - lag for n in notes]

    db = np.array([n["db"] for n in notes])
    chosen = []
    picks = best_line(sung, length, rows, row, beat, inside, chords, fix)
    if plucked:  # a fret does not miss: a note outside the key was meant
        picks = [int(round(p)) for p in sung]
    for n, p, r, s, pick in zip(notes, sung, rows, starts, picks):
        options = sorted((abs(p - c) + (leave_key if c % 12 not in inside else 0), c)
                         for c in range(int(p) - 1, int(p) + 3))
        n["semitone"] = pick
        n["other"] = next(c for _, c in options if c != pick)
        n["moved"] = pick != int(round(p))
        options = [(0, pick), (0, n["other"])]
        n["off_cents"] = round((p - n["semitone"]) * 100)
        # doubt is about the sound: the pull of the key counts for less here
        away = [abs(p - c) + (min(leave_key, 0.25) if c % 12 not in inside else 0) for _, c in options[:2]]
        sure = min(1.0, max(0.0, away[1] - away[0]) / 0.6) * min(1.0, n["clarity"] / 0.9)
        n["sure"] = round(max(0.0, sure - max(0.0, n["wobble"] - 0.45)), 2)
        if n["semitone"] % 12 not in inside and out["key"]["sure"]:
            n["sure"] = min(n["sure"], 0.45)  # outside the key: on purpose, or a sour note?
            n["other"] = min((c for c in (n["semitone"] - 1, n["semitone"] + 1)), key=lambda c: abs(p - c))
        n["row"], n["off_rows"] = r, round(s / row - r, 2)
        n["accent"] = int(np.clip(round(64 * 10 ** ((n["db"] - db.max()) / 40)), 8, 64))
        chosen.append(n["semitone"])

    # Move by whole octaves to where the part belongs
    centre = {"melody": 69, "bass": 55, "pad": 64}[part]
    middle = float(np.median(chosen)) + shift
    octaves = int(round((centre - middle) / 12)) + octave
    move = shift + 12 * octaves
    lo, hi = min(chosen) + move, max(chosen) + move
    if hi - lo <= HIGHEST - LOWEST:
        while lo < LOWEST:
            move, lo, hi = move + 12, lo + 12, hi + 12
        while hi > HIGHEST and lo - 12 >= LOWEST:
            move, lo, hi = move - 12, lo - 12, hi - 12
    out["moved_semitones"] = move

    # Whole bars: room for a pickup, no empty bars in front
    lead = (min(rows) // bar) * bar
    if places:  # the song fixes where everything goes
        lead, out["places"] = 0, places
        keep = [i for i, r in enumerate(rows) if 0 <= r < len(places)]
        notes, rows = [notes[i] for i in keep], [rows[i] for i in keep]
        if not notes:
            out["warnings"].append("Nothing was sung while the song played.")
            return out
    out["pickup"] = lead < 0
    out["empty_bars_removed"] = max(0, lead // bar)
    for i, n in enumerate(notes):
        n["row"] -= lead
        gap = (notes[i + 1]["row"] - lead if i + 1 < len(notes) else None)
        end = max(n["row"] + 1, int(round((n["end"] - lag) / row + 0.3)) - lead)  # singers let go early
        if places:
            end = max(n["row"] + 1, min(end, len(places)))
        if gap is not None and (end >= gap - 1):
            end = gap
        n["end_row"] = end
        m = n["semitone"] + move
        while m > HIGHEST:
            m -= 12
        while m < LOWEST:
            m += 12
        n["midi"], n["note"] = m, note_name(m)
        n["maybe"] = note_name(m + n["other"] - n["semitone"]) if LOWEST <= m + n["other"] - n["semitone"] <= HIGHEST else None
        for f in ("start", "end", "pitch", "wobble", "clarity", "db"):
            n[f] = round(n[f], 3)
        del n["semitone"], n["other"]
    out["notes"] = notes
    out["rows"] = len(places) if places else notes[-1]["end_row"]
    return out
