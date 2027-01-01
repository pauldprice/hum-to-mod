# Commands, for the composing agent
The player hums; the composing agent gets tracker-ready notes and what was really sung.
The tool only listens. It never writes to a song: the agent does that with smpltrckr.

## For the composing agent
```
./hum take --bpm 125 --speed 6 --say "Hum the chorus melody" --name chorus
```
Inside Herdr this opens a small screen below you and waits (up to 9.5 minutes: give the Bash call a
600000 ms timeout, or run it in the background). The player starts and stops with the space bar, hears the
result, and presses Enter to keep it. Then the clue sheet is printed. Only run it when the player wants to hum.

- The player can tap another tempo (T) and hear the metronome before recording. The sheet then says `TEMPO:`; use that BPM.
- `--key Am`: the song's key. Notes lean towards it, and its root sounds in the count-in.
- `--to-key Am`: moves the whole tune there, when the player hummed in any key.
- `--part melody|bass|pad`: picks the octave; `--octave -1` moves it. `--sample 3` sets the sample number.
- `--fix 0-10`: how much to correct. 0 is as sung, 5 leans to the key and beat, 10 is fully polished to the key, the
  song's chords (with `--over`) and the beat. The player changes it with the arrow keys on the screen; use what they chose.
- `--over SONG.mod`: the player sings while the song plays, and the cells come back for the song's own patterns and rows.
  The tempo comes from the song. Add `--mute 4` to silence voices, `--pattern 3` for one pattern, `--bar-beats 3` for a
  waltz, `--guide 4` when voice 4 plays the melody to sing along with, `--key`, and `--cue "20:Happy birthday"` for words from a row on. It reads the saved file, so save a copy of a live
  song first. If the tempo changes, the longest stretch in one tempo is used.
  The sheet ends with how busy each voice is there. Songs with pattern loops, or a tempo change inside a given `--pattern`, are refused.
- `--section "64-192:Pre-chorus"` (with `--over`, repeat it): the sections the player can choose, by rows from the start of the song; the end row is
  not included. Without it they are the song's own parts. The player picks one, SPACE records it: up to two bars of the song lead in and it stops by
  itself. Every take is kept; the arrow keys choose which one is used, or none. N makes a section by hand. A shorter section replaces that
  stretch of a longer one, and notes up to half a bar early count as a pickup. ENTER gives one melody from the chosen takes.
- `hum take --again last`: opens that screen again with all its takes, also when the player left with ESC.
- `--slides roll`: keeps the slides the player sang into notes, as 3xx, 1xx and 2xx effects. The default, `snap`, writes clean
  notes. The player can switch it with R on the screen; the sheet says which they chose.
- `hum read [TAKE] --fix 8`: reads a kept take again without new singing. Add `--play` to play it.
- `hum list`: kept takes. `--json`: everything as data.

### A beat first
```
./hum beat --name groove --bpm 100
```
The player beatboxes a few bars. The first time (or with `--learn`) the screen has them teach it their bass drum, snare, hi-hat
and cymbal sounds, 8 of each, kept in `voice/`. The repeats vote on one clean loop of 1, 2 or 4 bars; the player can change its
length, fix places by hand and add a running hi-hat, then Enter saves about 75 seconds of it as `beats/groove.mod`
(drums on voices 1 and 2, voices 3 and 4 free; an older beat is never replaced). No agent work is needed in between.
Play along with it: `hum take --over beats/groove.mod`. The snare, hi-hat and cymbal samples are written at A-3, the bass drum at C-3.

### The keyboard
```
./hum keys --bpm 110 --bars 4 --name riff
./hum keys --over SONG.mod --section "64-128:Chorus" --sound "the singer"
```
The computer's keys are a piano, with sound at once (about 27 ms) and chords; a note lasts as long as its key is held. TAB changes between two rows
like a tracker and one row like Ableton. Sounds: the song's own samples, a few made here, and every voice in the library. It loops while the player plays, each
time round is a take, and `\` layers the next take on the chosen one, with another sound if wanted. Notes are never changed, only their timing is tidied
(`-` and `=` choose how; with SHIFT they set the volume, and what is heard is how the song will sound). ENTER saves an 8-voice song in `beats/`, or with `--over` a copy of that song with the part on
its free voices; if there is no room, it prints cells for you to add. `--again last` reopens the newest takes. Several `--section`s let the player move through the song.

A MIDI keyboard plugged in at any time plays along in the same screen: touch, sustain pedal and keys from C1 to B7. The tracker plays only three octaves
of a sample, so deep and high notes use a second one, two octaves away (`piano low`, `piano high`), each its own sample in the song. The built-in bass sounds at the pitch of the piano key. Pitch bend and the
modulation wheel do nothing yet. `HUM_MIDI=NAME` picks a keyboard by name.

`--tracks 2` keeps a part on that many voices. `hum keys --refit TAKE --tracks 2 --name NEW` does it to a part already kept, without the screen.

### The library screen

`hum library` opens the player's own view of the library: shelves for songs, ideas, themes, voices and projects, search, play any version, star (tag `favorite`), tag, note, rename,
mark finished. It never touches a song file. `--project my-game` and `--shelf voices` start there. It prints what the player changed. (`hum lib` is the same library for agents.)

### Triggers for a game

`hum triggers "My song"` (or a .mod file) plays the song while the player marks moods (Q to I) and hits (1 to 4), by name, on the computer's keys or the MIDI keyboard. They snap to rows,
can be moved, heard and taken out, and light up as they go by. ENTER saves a copy, `beats/NAME-marks.mod`, and prints what changed. Moods are effect E8x, hits 8xx (names in
`song.HITS`); a mark only goes into a cell without an effect, and the copy is saved only if it sounds exactly the same. `--list` prints the triggers without a screen.

### Timing of sung takes

From `--fix 5` up, `listen.place_sung` weighs three things together: how late the singer is, how that wanders from phrase to phrase, and how syncopated the tune is. A tune sung plainly
on the beat uses the simpler `place`; so does guitar. `python -m tests.timing_bench -v` measures it on the player's own takes of tunes everybody knows.

## The web page: `./hum web`

Serves a page on this computer only (`--port`, `--no-open`) and opens it. Songs as a picture of their notes, to play, loop, mute by track, compare by version, star and note; idea mode; noodle mode. Recording, sound and
files are handled by the same code as the commands, so the page needs no permission for the mic. More screens (singing over a song, beats, the drum grid) are still only in the terminal.

The player and the agent work side by side. For the agent:
- `./hum web listen` prints one line for everything the player says (`SAYS:`) or does (`DID:`) there, from where the last listening stopped. The page shows "Listening" meanwhile.
  Best for an agent: run `./hum web listen --needed` in the background. It stays silent while the player renames, stars, copies and so on, which the page does by itself, and stops when something needs the agent: a message, idea words the tool does not know, or notes it was unsure of. It then prints that and everything before it. Start it again right away, then act.
  `--once` only prints what is new. A message says what it is about: the song's file, the stretch the player marked (seconds, and positions and rows), and the muted tracks.
- `./hum web say "..."` answers on the page. `./hum web show NAME --play --at 65 --version 2` opens a library entry there.
- New versions (`./hum lib set NAME --file ...`) show up by themselves, and play on from the same moment.
- After `DID: made ideas` with `unknown` words: these are words the tool does not know. Work out what they mean and make a set with `--mode`, `--bpm`, `--groove` and so on.

**Sections.** The strip above the notes shows the song's sections. Their names are the player's own and have nothing to do with the moods, which stay in the thin line below. Click one to select it from start to end, then loop it, rename it (or double-click), split it, join it to the one before, or noodle over it; the arrow keys step through them. A dragged mark can become a section too. Until somebody names them, they begin where the mood changes, or else at each place in the order list, as "Part 1", "Part 2". Names belong to the song and stay with its next versions. 

**Projects.** The picker above the list shows one project (a game or an album), all music, or what is in no project; "New project…" makes one. What is started while a project is picked (ideas, noodles, copies) goes into it. The menu beside a song's title moves it to another project. A message from the page says which `project` it is about: go by that, and never put one game's themes or voices into another's music.

**Starting something new.** "Start something new" offers ideas from words, noodling, or a copy of the open song. "Make a copy" makes a new song with a file of its own; the first one stays as it is, and the copy is in no project. A part played over a section can also be kept in a copy. Double-click a title to rename the song. `./hum lib copy NAME "NEW TITLE"` does the same.

From the command line:
- `./hum lib sections NAME` lists them; `./hum lib sections NAME --set "0:00 Intro" "0:37.2 Verse"` sets all of them anew. Look first, so as not to undo the player's own names. A project's `soundtrack.json` lists named ones as `parts`.

**Noodling over a section** (`humtool/jam.py`): after a bar to lead in, the section goes round and round without the muted tracks. What most rounds agree on is what the player meant; each round can be picked as well. The part goes on a free track, or in place of one the player chooses, only in that section, as the song's next version. The tempo must not change inside the section.

`humtool/web.py` is the server (nothing but Python's own library), `humtool/page/` the page (plain HTML, CSS and JavaScript, no build step). Requests from other web sites are refused.

## Noodling: `./hum noodle`

For playing a piece, or a few measures of it, over and over with no click, no bars and no fixed length. SPACE starts and stops; then the tool works out the tune, plays it back tidied, and marks the spots it is not sure of (`?`), where the player can choose what they meant. SPACE again adds more playing to what it has.

- `--on keys` (typing keys or MIDI keyboard, chords too), `--on guitar` (one note at a time, no chords yet) or `--on voice`; key 4 changes it on the screen. `--name`, `--sound`, `--bpm` (only if already known), `--again TAKE|last`.
- Slips, restarts and stumbles are outvoted by the other rounds. Slowing down at the same place most times is kept as tempo changes; once or twice is taken for an accident. Two or three rounds is little; about eight is good.
- Steady playing with two hands is also compared beat by beat (`by_beat`), so a left hand that changes each round does not hide the repeats: then three rounds can be enough. It is used when the first way finds no repeats.
- ENTER writes the tune as an 8-voice .mod in `beats/` and prints the cells, with the unsure spots. No chords or beat are added: that is the next step, with the tune as it stands.
- Inside: `noodle.py` finds the tune, rhythm and tempo, `noodle_screen.py` is the screen. Checks: `python -m tests.messy 3`, `python -m tests.noodled`, `python -m tests.noodle_end_to_end FOLDER`.

### Idea mode

`./hum ideas "rainy night, hopeful, driving, 90s"` writes four short songs (verse and chorus, 8 tracks) and opens a screen to hear them, like them or not, mix the chords of one with the melody of
another, ask for more, and keep the best in the library as ideas. `--mode`, `--bpm`, `--groove`, `--sound` and `--lead` decide things the words leave open; words it does not know are listed.
`--no-screen` only makes the files; `--again last --mix 2 4` mixes from the command line. What the player likes is remembered in `library/taste.json` and steers later ideas.

Two styles: `--style hit` (the usual: a sung tune, learned from the hits), `--style level` (an instrumental tune for a game level, grown from a small motif), or `both`.
- **Beats** (`--groove`): the seven of the hits; swing, sneaky, waltz, jig and march for levels; tango, country, hoedown, country waltz, samba, bossa, soca, reggae, afrobeat and highlife. In `humtool/feels.py`, easy to add to.
  They are written by hand from what is typical of each style, not learned from recordings. Swing, waltz, jig and highlife have 12 rows a bar; the file says so with `@bar=12`.
- **Scales** (`--scale`): dorian, phrygian, harmonic minor, mixolydian, lydian, pentatonic, blues.
- **Leads** (`--lead`): clarinet, flute, trumpet, tuba, banjo, pizzicato, steel drum, kalimba, and the library's fiddle, accordion, tin whistle, steel string, calliope, low brass (`humtool/band.py`).
- **Variations:** `--theme "My tune"` starts from the first two bars of a tune in the library (themes in 7/8 are read as 4/4).
- **Riffs:** `./hum ideas "sneaky" --riffs hook` (or `bass`) gives 20 two-bar riffs in one key and beat, each a bar and the same bar again with one surprise, as cells to paste (`riffs.txt`) and a file with one to a pattern (`riffs.mod`); `--count`, `--theme` and `--seed` work too.
- Each idea's tune is also written as cells with its chords, beside the song: `takes/…-ideas/1.txt`.
- `humtool/riffs.py` writes and judges hooks and riffs, by rules of thumb; hit statistics are used there only to throw out copies.

- **Why:** W on the screen lets the player write or dictate what they think of an idea; the moment that was playing is saved with it. `./hum ideas --notes` lists every idea they judged, with their words. Notes of kept ideas go into the library too.
- **Learned from listeners' notes:** a sung part comes to rest on a held note close to the one before (`landed`); each finished tune, after it is bent to its scale, is checked for notes held against the chord and, in country beats and marches, for notes between the eighths (`rough`).
- Jumps of a tritone are marked down hard (hits have one in a thousand moves), and so are phrases that end long, short; a tune comes to rest on the home note when the chord has it.
- **Only the ground, for the player to hum or play over:** `./hum ideas "moonlit theatre" --backing` (or `--backing Am`) makes beat, bass and chords without a tune, in keys that suit a guitar; the second part has chords of its own, and voice 7 stays free. Then `./hum take --over N.mod`.
- **A whole song for a game:** `./hum ideas --again TAKE --song 2` (`--lead clarinet` for the second instrument, `--title`, `--seed`) makes idea 2 into a song: intro, first theme, second part, a quiet breath, a new theme over other chords, the first theme shared by two instruments, the second part with harmony, and back to the first theme. It sends moods (E8x) and has hidden sections: `@final` (faster, tense, loops), `@clear` (won, stops), `@death` (lost, stops). Each section sets its own tempo, so the game can jump from any to any. The tune is on voice 7 (harmony 8), so a game can mute it. (`full.py`)
- `humtool/hits.py` learns (`uv run python -m humtool.hits`, half a minute) and writes `humtool/hits.json`; `humtool/ideas.py` composes; `humtool/idea_screen.py` is the screen.
- Learned from: BiMMuDa, the melodies of each year's five biggest US singles, here 1993 to 2022 (github.com/madelinehamilton/BiMMuDa; no license stated), and the chords of 890 McGill Billboard charts,
  1958 to 1991 (CC0). Newer chord loops are a list written by hand and weighed by how well they carry the hit melodies: no open collection of recent chords was available.
- The collections stay in `data/hits`, on this computer only. Don't publish that folder. The download comes with `open.json`, made by `humtool/opentunes.py` from sources anyone may use: old popular songs in the public domain (OpenEWLD), the McGill Billboard chords (CC0) and modern rhythms written by hand. To learn from the newer hits yourself, fetch BiMMuDa as `data/hits/x/BiMMuDa-main` and the McGill chords as `data/hits/salami`, and run `uv run python -m humtool.hits`; `hits.json` is then used instead (`HUM_MODEL=FILE` picks one). `hits.json` holds counts, one-bar rhythms and scrambled fingerprints, no song's melody.
- The hits' melodies are made for words. `flow` turns them into tunes for a voice without words: quick repeats of a note become one held note, small gaps are sung through, phrases fade out.
  Harmony is the exception (`--voices solo`, `doubled` or `duet`): at most one duet in four unless the words ask for it.
- `--title "Level 1" --tag my-game` says what a set is for; kept ideas get that name and tag.
- A tune is thrown away if 7 notes in a row match a learned hit with the same rhythm, or 10 in any rhythm. That covers those hits only, not all music.
- Not from Ultimate Guitar or Hooktheory: their terms forbid it.

### Take after take
In the section screen of `hum take --over`, L records a section round and round, with a bar to breathe between. Every finished round becomes a take
to compare with LEFT and RIGHT; one stopped halfway is left out. SPACE still records a single take that stops by itself.

### The drum grid
```
./hum sequence --name jungle --bpm 110 --bars 2
```
A step sequencer with every drum and percussion sound. The player places hits, starts from ready-made beats (P), or presses M and beatboxes just two
sounds, low and high, with no teaching: on kick or snare they play those two, on tuned drums the low and high drum, on anything else soft and loud.
`<` and `>` then try the same take on other instruments. S saves an 8-voice song in `beats/`, drums on the first voices. With `--over SONG.mod --from-row 64`
it loops over that stretch of a song, writes nothing, and prints cells for you to add. `--again last` reopens the newest grid. Fills are your job.

### More percussion
`hum percussion --bpm 139` lets the player hear 22 extra sounds (tambourine, shaker, toms, congas, castanets, cymbals and more), alone or in a beat, and star
the ones they like; the stars are printed. `perc.add(tracker, number, "conga")` puts one into an open song; `perc.SOUNDS` says which note
to play it at. Toms, timpani, congas, bongos and timbales are tuned: play them higher or lower.

### Then guitar chords
```
./hum chords --over beats/groove.mod --name my-song
```
The player strums an acoustic guitar into the mic while the beat plays. The screen shows the chords by half bars, as a loop of 1, 2,
4 or 8 bars, and the strumming hand. The player can fix chords by hand, and choose the sound: their strumming, one strum per
chord, or picked strings. Enter saves a new song with the guitar on the first free voice; the beat's file is not changed. Each
strummed chord is its own sample at C-3, with the real hand shape. Chords are told apart by how a hand can hold them on the
fretboard, so a bar chord whose low string rings along is still named by its real root. Next: `hum take --over beats/my-song.mod` for the melody,
which leans on those chords.

Reading the sheet: ask the player about notes marked `unsure` (the likely other note is given). Paste the
cells into `pattern_write` with `first_voice` set to a free voice. "feel" lines are hints for effects:
slides (3xx), vibrato (4xy). `loud` (0 to 64) can become Cxx accents. C-2 is middle C for 32-byte waveforms;
with a 64-byte cycle everything sounds an octave lower.

A song can have more than four voices: `song.widen(data, 8)` makes an 8-voice copy that smpltrckr plays and edits.
It sounds the same but quieter, since the loudness is shared among all voices.

## The library
`hum lib` keeps ideas, songs (idea, in progress, finished, shelved), projects (a game or an album), themes and voices, each a folder in `library/` with
`info.json` and `notes.md`. `show NAME` prints an entry with all it is tied to: read it before working on a song. `find WORDS` searches facts and notes
(`--project`, `--tag`, `--key`, `--bpm 130-145`), `where THEME` finds a tune inside songs in any key, `add`, `set` and `note` change things, `play` plays,
`finish` makes the final .mod and WAV, `check` finds files that are gone or changed. Song files are never moved or deleted. Songs for games also keep their triggers (moods and hidden sections), read from the file,
and each project gets a `soundtrack.json` for the game's own session to read.

## Files
`humtool/listen.py` sound to notes; `audio.py` recording in step with the click; `screen.py` the player's screen; `sections.py` the one for singing over a song;
`sheet.py` the clue sheet; `cli.py` commands; `drums.py` beatbox to drum loop; `beat.py` its screens; `kit.py` drum sounds and
the beat's .mod; `perc.py` more percussion; `palette.py` the screen to try it; `steps.py` drum grids and two-sound beatboxing; `sequencer.py` its screen; `library.py` the music library; `keyboard.py` the keyboard screen, `typing_keys.py` its keys, `midi.py` the MIDI keyboard, `synth.py` the instant sound, `instruments.py` its sounds; `chords.py` guitar to chords; `hands.py` hand shapes on the fretboard; `pluck.py` single guitar notes (`hum take --guitar --part bass`; scored by `tests.plucked FOLDER`); `strum.py` its screen; `guitar.py` guitar sounds and adding them to a song; `tracker.py` a private smpltrckr. Recordings stay in `takes/` on this computer.

Tests: `uv run python run_tests.py`; `uv run python -m tests.real_takes` scores your own takes of known tunes, if you have any. Full flow with pretend devices, silent, no real mic:
`uv run python -m tests.end_to_end SCRATCH_FOLDER`, `tests.steps_end_to_end SCRATCH_FOLDER`, `tests.around_end_to_end SCRATCH_FOLDER`, `tests.keys_end_to_end SCRATCH_FOLDER`, and over a song `tests.sections_end_to_end SCRATCH_FOLDER`.
Beatbox, scored on real amateurs (Amateur Vocal Percussion dataset, zenodo.org/records/5036529, not kept here): `python -m tests.avp DATASET`,
`tests.loops DATASET`, `tests.two_sounds DATASET`, and the full flow `tests.beat_end_to_end SCRATCH_FOLDER DATASET`.
Chords, scored on real acoustic guitar (GuitarSet, zenodo.org/records/3371780, not kept here): `tests.guitarset FOLDER`, `tests.chords_end_to_end SCRATCH_FOLDER FOLDER`.

