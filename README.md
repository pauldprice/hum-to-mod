# hum-to-mod

Turn humming, beatboxing, guitar and fooling around on a keyboard into tracker music (`.mod`).

You make the noise; the tool works out which notes you meant, on which row of the pattern. It was made to be used together with an AI agent that arranges the song in
[smpltrckr](https://github.com/jbheren/smpltrckr), but every screen works by itself too.

**Early days.** It grew out of one person's music evenings, on one computer. Expect rough edges.

## What it does

| Command | You do | You get |
|---|---|---|
| `./hum web` | click around in the browser | your songs as pictures, named sections to loop and play over, ideas, noodling, and a place to talk to the agent |
| `./hum take` | hum or sing a tune, or pick one on a guitar (`--guitar`), alone or over a song (`--over SONG.mod`) | the notes, cleaned up as much as you like |
| `./hum noodle` | play something over and over, with no click, mistakes and all | the tune you were after, with its rhythm and tempo |
| `./hum keys` | play the computer's keys or a MIDI keyboard over a loop | takes, in layers, as a song |
| `./hum beat` | beatbox | a drum loop |
| `./hum sequence` | place hits on a grid, or beatbox just low and high | a drum loop |
| `./hum chords` | strum a guitar over a beat | the chords, and a song with them in it |
| `./hum ideas "rainy night, hopeful"` | type a few words | four short songs to hear, mix and keep |
| `./hum library` | look around | all your songs, ideas and themes, with notes |
| `./hum triggers SONG.mod` | tap along | silent marks in the song that a game can follow |

`./hum COMMAND --help` lists the options. [docs/commands.md](docs/commands.md) has everything in detail; it is written for the agent that runs the tool.

## What you need

- Linux with PipeWire (`pw-cat`, `pw-record`, `pw-link`). Nothing else has been tried.
- [uv](https://docs.astral.sh/uv/) and Python 3.12 or newer. `uv` fetches the rest: numpy, soxr and [swift-f0](https://pypi.org/project/swift-f0/).
- [smpltrckr](https://github.com/jbheren/smpltrckr) on your path, for writing and playing songs.
- A microphone, and headphones, so that it hears you and not the song. A MIDI keyboard if you have one.
- A terminal that says when a key is let go (kitty, Ghostty, foot and others) for the keyboard screen; in others, a note lasts until the next one.

```
git clone https://github.com/pauldprice/hum-to-mod
cd hum-to-mod
./hum noodle
```

## Your recordings stay with you

The tool sends nothing anywhere. Recordings are in `takes/`, your beatbox sounds in `voice/`, your music in `beats/`, `songs/` and `library/`. Git ignores all of those:
only what `.gitignore` names is ever shared.

## Tests

`uv run python run_tests.py`. Tests that need songs or data of one's own are skipped.

## Thanks

Idea mode learned from [OpenEWLD](https://github.com/00sapo/OpenEWLD) by Federico Simonetta and the
[McGill Billboard](https://ddmal.ca/research/The_McGill_Billboard_Project_(Chord_Analysis_Dataset)/) chord charts. Only counts and averages are included, no songs.

## License

[MIT](LICENSE): use it, change it, share it. The music you make with it is yours.
