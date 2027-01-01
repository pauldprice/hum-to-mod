"""Reads the notes of a simple MIDI file."""
import struct


def notes(data):
    """([(start, end, pitch)] in quarter notes, [(when, beats in a bar, beat unit)])."""
    if data[:4] != b"MThd":
        raise ValueError("not a MIDI file")
    ticks, at, out, meters = struct.unpack(">H", data[12:14])[0], 14, [], []
    while at + 8 <= len(data):
        size = struct.unpack(">I", data[at + 4:at + 8])[0]
        if data[at:at + 4] == b"MTrk":
            _track(data[at + 8:at + 8 + size], ticks, out, meters)
        at += 8 + size
    return sorted(out), sorted(meters)


def _track(d, ticks, out, meters):
    i, now, status, on = 0, 0, 0, {}

    def number():
        nonlocal i
        n = 0
        while True:
            n, more = n << 7 | d[i] & 127, d[i] & 128
            i += 1
            if not more:
                return n

    while i < len(d):
        now += number()
        if d[i] & 128:
            status = d[i]
            i += 1
        if status == 0xFF:
            kind, i = d[i], i + 1
            size = number()
            if kind == 0x58:
                meters.append((now / ticks, d[i], 2 ** d[i + 1]))
            i += size
            if kind == 0x2F:
                break
        elif status in (0xF0, 0xF7):
            i += number()
        else:
            kind = status >> 4
            a, b = d[i], d[i + 1] if kind not in (12, 13) else 0
            i += 1 if kind in (12, 13) else 2
            if kind == 9 and b:
                on[a] = now
            elif kind in (8, 9) and a in on:
                out.append((on.pop(a) / ticks, now / ticks, a))
