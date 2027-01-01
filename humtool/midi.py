"""A MIDI keyboard, read straight from the sound system (ALSA). It may be plugged in at any time."""
import ctypes
import os
import re
import select
import struct
import threading
import time
from collections import namedtuple
from pathlib import Path

# kind: on, off, pedal, control; note: key number, or controller number; value: how hard, or how far
Midi = namedtuple("Midi", "kind note value when")
NOTE_ON, NOTE_OFF, CONTROL, PORT_START, PORT_GONE = 6, 7, 10, 63, 64
SUSTAIN = 64


def keyboards():
    """[(client, port, name)] of what is plugged in. HUM_MIDI picks one by name (the tests use it)."""
    try:
        text = Path("/proc/asound/seq/clients").read_text()
    except OSError:
        return []
    out, client = [], None
    for line in text.splitlines():
        if m := re.match(r'Client\s+(\d+) : "(.*)" \[(\w+)', line):
            client = int(m[1]), m[2], m[3]
        elif (m := re.match(r'\s+Port\s+(\d+) : ".*" \((\S+)\)', line)) and client and m[2][0] == "R":
            wanted = os.environ.get("HUM_MIDI")
            if wanted in client[1] if wanted else client[2] == "Kernel" and client[1] not in ("System", "Midi Through"):
                out.append((client[0], int(m[1]), client[1]))
    return out


class Keyboard:
    """Calls `heard(Midi)` from its own thread the moment something is played."""

    def __init__(self, heard):
        self.heard, self.names, self.open = heard, {}, False
        try:
            self.alsa = ctypes.CDLL("libasound.so.2")
        except OSError:
            return
        self.seq = ctypes.c_void_p()
        if self.alsa.snd_seq_open(ctypes.byref(self.seq), b"default", 2, 1) < 0:  # input, without waiting
            return
        self.alsa.snd_seq_set_client_name(self.seq, b"hum")
        self.port = self.alsa.snd_seq_create_simple_port(self.seq, b"keys", 2 | 64, 2 | 1 << 20)  # others may write to it
        self.alsa.snd_seq_connect_from(self.seq, self.port, 0, 1)  # news of what is plugged in
        self.connect()
        self.open = True
        self.thread = threading.Thread(target=self._run, daemon=True)
        self.thread.start()

    def connect(self):
        there = {k[:2]: k[2] for k in keyboards()}
        self.names = {k: n for k, n in self.names.items() if k in there}
        for (client, port), name in there.items():
            if (client, port) not in self.names and self.alsa.snd_seq_connect_from(self.seq, self.port, client, port) >= 0:
                self.names[client, port] = name

    @property
    def name(self):
        return ", ".join(dict.fromkeys(self.names.values()))

    def _run(self):
        class Poll(ctypes.Structure):
            _fields_ = [("fd", ctypes.c_int), ("events", ctypes.c_short), ("revents", ctypes.c_short)]

        polls = (Poll * 4)()
        n = self.alsa.snd_seq_poll_descriptors(self.seq, polls, 4, 1)
        files, event = [polls[i].fd for i in range(n)], ctypes.POINTER(ctypes.c_ubyte)()
        while self.open:
            if not select.select(files, [], [], 0.2)[0]:
                continue
            while self.open and self.alsa.snd_seq_event_input(self.seq, ctypes.byref(event)) >= 0:
                e, now = bytes(event[:28]), time.monotonic()
                if e[0] == NOTE_ON and e[18]:
                    self.heard(Midi("on", e[17], e[18], now))
                elif e[0] in (NOTE_ON, NOTE_OFF):
                    self.heard(Midi("off", e[17], 0, now))
                elif e[0] == CONTROL:
                    number, value = struct.unpack("<Ii", e[20:28])
                    self.heard(Midi("pedal" if number == SUSTAIN else "control", number, value, now))
                elif e[0] in (PORT_START, PORT_GONE):
                    time.sleep(0.05)
                    before = set(self.names)
                    self.connect()
                    if before - set(self.names):  # unplugged: nothing may go on sounding
                        self.heard(Midi("gone", 0, 0, now))
                    else:
                        self.heard(Midi("new", 0, 0, now))

    def close(self):
        if self.open:
            self.open = False
            self.thread.join(1)
            self.alsa.snd_seq_close(self.seq)
