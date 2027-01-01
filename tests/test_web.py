"""The web page's server: what it draws, what it refuses, and the line to the agent."""
import io
import json
import os
import tempfile
import threading
import time
import urllib.error
import urllib.request
from contextlib import redirect_stdout
from pathlib import Path

from humtool import ideas, library, web


def scratch(test):
    def run():
        before = {k: os.environ.get(k) for k in ("HUM_TAKES", "HUM_LIBRARY")}
        with tempfile.TemporaryDirectory() as d:
            os.environ.update(HUM_TAKES=d + "/takes", HUM_LIBRARY=d + "/library")
            try:
                test(Path(d))
            finally:
                for k, v in before.items():
                    os.environ.pop(k) if v is None else os.environ.update({k: v})

    run.__name__ = test.__name__
    return run


def a_song(d):
    idea = ideas.compose("happy rock", 1, 3, tries=4)[0][0]
    ideas.write(idea, d / "song.mod", "test")
    e = library.add("song", "Test Song")
    library.add_version(e, d / "song.mod", "first")
    library.save(e)
    return idea


@scratch
def test_a_song_is_drawn_as_it_sounds(d):
    idea = a_song(d)
    p = web.picture(d / "song.mod")
    assert abs(p["bpm"] - idea["bpm"]) < 1 and len(p["voices"]) == 8 and p["parts"][0]["at"] == 0
    for v in p["voices"]:
        for (a, long, pitch, *_), later in zip(v["notes"], v["notes"][1:] + [[p["seconds"]]]):
            assert 0 <= a < p["seconds"] and long > 0 and a + long <= later[0] + 0.04 and 48 <= pitch <= 83, (v["voice"], a, long, later[0])


@scratch
def test_only_the_library_and_ideas_can_be_reached(d):
    a_song(d)
    assert web.find("lib:test-song:0")[0] == d / "song.mod" == web.find("lib:test-song:1")[0]
    for wrong in ("lib:test-song:2", "lib:test:0", "lib:../../etc:0", "idea:../library:1", "idea:x-ideas:1", "/etc/passwd", "lib:test-song:-1", ""):
        try:
            web.find(wrong)
            raise AssertionError(wrong)
        except web.Wrong:
            pass


@scratch
def test_other_web_sites_are_refused(d):
    web.Handler.studio = web.Studio()
    server = web.Server(("127.0.0.1", 0), web.Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    here = f"http://127.0.0.1:{server.server_address[1]}"

    def ask(path, data=None, **head):
        try:
            with urllib.request.urlopen(urllib.request.Request(here + path, data and json.dumps(data).encode(), head)) as r:
                return r.status
        except urllib.error.HTTPError as e:
            return e.code

    kind = {"Content-Type": "application/json"}
    try:
        assert ask("/") == ask("/api/library") == ask("/api/say", {"text": "hello"}, Origin=here, **kind) == 200
        assert ask("/api/library", Origin="http://elsewhere.example") == ask("/api/library", Host="elsewhere.example") == ask("/api/say", {"text": "x"}, Origin="null", **kind) == 403
        assert ask("/api/say", {"text": "x"}, **{"Content-Type": "text/plain"}) == 400 and ask("/../web.py") == ask("/%2e%2e/web.py") == 404
        assert [t["text"] for t in web.talk()] == ["hello"]
    finally:
        server.shutdown()
        server.server_close()
        web.Handler.studio.sounds.folder.cleanup()


@scratch
def test_the_agent_hears_each_thing_once(d):
    def heard():
        with redirect_stdout(io.StringIO()) as out:
            web.listen(once=True)
        return out.getvalue().splitlines()

    web.add_talk("player", "Louder\nplease", about={"title": "Test Song", "from": 1.5})
    web.add_talk("agent", "Done")
    assert heard() == ['SAYS: Louder / please  {"about": {"title": "Test Song", "from": 1.5}}'] and heard() == []
    web.add_talk("event", "kept idea 1")
    assert heard() == ["DID: kept idea 1"] and not web.listening()

    web.add_talk("event", "changed the sections of Test Song")
    web.add_talk("event", "kept the noodle", unsure=[])
    with redirect_stdout(io.StringIO()) as out:
        waiting = threading.Thread(target=web.listen, kwargs={"needed": True})
        waiting.start()
        time.sleep(1.2)
        assert waiting.is_alive() and not out.getvalue()  # nothing in this needs the agent
        web.add_talk("player", "Slower")
        waiting.join(5)
    assert not waiting.is_alive() and [q[:12] for q in out.getvalue().splitlines()] == ["DID: changed", "DID: kept th", "SAYS: Slower"] and heard() == []


@scratch
def test_projects_from_the_page(d):
    a_song(d)
    s = web.Studio.__new__(web.Studio)
    s.tell = lambda *_: None
    game, album = s.project({"title": " My  Game "})["name"], s.project({"title": "Songs", "type": "album"})["name"]
    assert library.get(game)["type"] == "game" and library.get(album)["type"] == "album"
    for wrong in ("", "my game", "Test Song"):
        try:
            s.project({"title": wrong})
            raise AssertionError(wrong)
        except web.Wrong:
            pass
    there = lambda name="test-song": library.get(name).get("projects")
    s.change({"name": "test-song", "do": "project", "project": game})
    assert there() == {game: ""}
    s.change({"name": "test-song", "do": "project", "project": album})
    assert there() == {album: ""}
    copy = s.change({"name": "test-song", "ref": "lib:test-song:0", "do": "copy", "project": game})["name"]
    assert there(copy) == {game: ""} and there() == {album: ""}
    s.change({"name": "test-song", "do": "project", "project": ""})
    assert there() is None and {q["name"]: q["projects"] for q in s.library()}[copy] == [(game, "")]
