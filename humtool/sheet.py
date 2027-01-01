"""The clue sheet: what the composing agent reads."""
import math

from .listen import HIGHEST, LOWEST, NAMES, note_name


def period(midi):
    """ProTracker period: slides are counted in these units."""
    return 856 * 2 ** ((48 - midi) / 12)


def rolls(result):
    """How each note is reached when slides are kept: None, "from last" (glides from the note
    before) or the MIDI note to start on, a little under or over."""
    out, last = [], None
    for n in result["notes"]:
        s, way = n.get("slide", 0.0), None
        if result.get("slides") == "roll" and abs(s) > 0.8:
            start = n["midi"] + (max(1, round(abs(s))) * (1 if s > 0 else -1))
            if last and last["end_row"] == n["row"] and (last["midi"] - n["midi"]) * s > 0:
                way = "from last"
            elif LOWEST <= start <= HIGHEST and n["end_row"] - n["row"] >= 2:
                way = start
        out.append(way)
        last = n
    return out


def cells(result, sample=1):
    """Tracker cells by row: notes, plus a cut where the singer stopped."""
    grid, ticks, before = {}, max(1, result["speed"] - 1), None  # effects slide on every tick but the first
    for n, way in zip(result["notes"], rolls(result)):
        grid.setdefault(n["end_row"], "... .. EC0")
        cell = f"{n['note']} {sample:02d} ..."
        if way == "from last":
            speed = min(255, max(1, math.ceil(abs(period(before["midi"]) - period(n["midi"])) / ticks)))
            cell = f"{n['note']} {sample:02d} 3{speed:02X}"
        elif way is not None:
            speed = min(255, max(1, round(abs(period(way) - period(n["midi"])) / ticks)))
            cell = f"{note_name(way)} {sample:02d} {1 if way < n['midi'] else 2}{speed:02X}"
            grid[n["row"] + 1] = f"{n['note']} {sample:02d} 3FF"  # lands exactly on the note
        grid[n["row"]] = cell
        before = n
    return grid


def patterns(result, sample=1):
    """Cells to paste, by title."""
    grid, blocks, places = cells(result, sample), {}, result.get("places")
    for row in sorted(grid):
        if places:
            if row < len(places):
                position, pattern, r = places[row]
                blocks.setdefault(f"pattern {pattern} (song position {position})", []).append(f"{r:02d} | {grid[row]}")
            continue
        part = row // 64
        blocks.setdefault("one voice" + (f", part {part + 1} (next pattern)" if part else ""), []).append(f"{row % 64:02d} | {grid[row]}")
    return blocks


def sung_as(pitch):
    m = round(pitch)
    return f"{NAMES[m % 12].rstrip('-')}{m // 12 - 1}{(pitch - m) * 100:+.0f}c"


def sheet(result, take="", sample=1):
    r, lines = result, []
    lines.append(f"TAKE {take}  part: {r['part']}  {r['bpm']:g} BPM, speed {r['speed']}, {r['row_ms']} ms per row, fix: {r['fix']} of 10, slides: {'kept (3xx, 1xx, 2xx)' if r.get('slides') == 'roll' else 'snapped away'}")
    lines += [f"WARNING: {w}" for w in r["warnings"]]
    if not r["notes"]:
        return "\n".join(lines)
    k = r["key"]
    text = f"Key: {k['used']}" + (" (given)" if k["given"] else " (heard)")
    if k["given"] and k["heard"] != k["used"]:
        text += f"; the notes alone suggest {k['heard']}"
    if not k["given"] and not k["sure"]:
        text += f", not certain: could be {k['or']}"
    if "moved_to" in k:
        text += f"; moved to {k['moved_to']}"
    lines.append(text)
    late = r["lag_ms"]
    for s in r.get("sections", []):
        lines.append(f"{s['name']}, rows {s['start']}-{s['end'] - 1}: take {s['take']} of {s['of']}, fix {s['fix']}, "
                     f"tuning {s['tuning_cents']:+d} cents, steady delay {s['lag_ms']:+d} ms")
    if "sections" not in r:
        lines.append(f"Corrected: tuning {r['tuning_cents']:+d} cents, steady delay {late:+d} ms, "
                 f"moved {r['moved_semitones']:+d} semitones to suit the part")
    moved = [i for i, n in enumerate(r["notes"], 1) if n.get("moved")]
    if moved:
        lines.append(f"Fixed: {len(moved)} notes moved to fit the key or chords: " + ", ".join(map(str, moved)))
    if r.get("pulse", 1) > 1:
        lines.append(f"Rhythm: sung mostly {'in eighth notes or longer' if r['pulse'] == 2 else 'on the beat'}, so notes lean to every {r['pulse']} rows.")
    if r["pickup"]:
        lines.append(f"Starts with a pickup: the main downbeat is row {r.get('bar_rows', 16)} of the grid below.")
    if r["empty_bars_removed"]:
        lines.append(f"Removed {r['empty_bars_removed']} empty bar(s) before the first note.")
    moves = [b["midi"] - a["midi"] for a, b in zip(r["notes"], r["notes"][1:])]
    lines.append(f"Shape: {len(r['notes'])} notes, steps in semitones: " + (" ".join(f"{m:+d}" for m in moves) or "none"))
    lines.append("")
    lines.append(" #  row  len  note  sung as     off   late  loud  sure")
    for i, n in enumerate(r["notes"], 1):
        doubt = ""
        if n["sure"] < 0.5:
            doubt = "  <- unsure" + (f", maybe {n['maybe']}" if n["maybe"] else "")
        if abs(n["off_rows"]) > (0.65 if r.get("pulse", 1) > 1 and n["row"] % 2 == 0 else 0.35):
            doubt += f"  <- timing between rows ({n['off_rows']:+.2f})"
        lines.append(f"{i:2d}  {n['row']:3d}  {n['end_row'] - n['row']:3d}  {n['note']}   {sung_as(n['pitch']):<10}"
                     f"{n['off_cents']:+4d}c {n['off_rows']:+5.2f}  {n['accent']:3d}  {n['sure']:.2f}{doubt}")
        if n["feel"]:
            lines.append("           feel: " + "; ".join(n["feel"]))
    for title, rows in patterns(r, sample).items():
        lines += ["", f"smpltrckr cells for {title}:", *rows]
    lines += ["", "off = cents from the chosen note; late = rows after (+) or before (-) the chosen row; loud = 0 to 64."]
    return "\n".join(lines)
