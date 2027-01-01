"""The library screen without a screen: shelves, search, and changes that keep what others wrote."""
from humtool import library as lib
from humtool import shelf
from tests.test_library import GROOVE, fresh
from tests.needs import needs


class Silent:
    path = at = error = None
    length = 0


def shelves(d):
    needs("beats/groove-song-3.mod")
    lib.add("project", "Game")
    s = lib.add("song", "Docks", tags=["fog"])
    lib.join(s, "game", "level:docks")
    lib.add_version(s, GROOVE, "first")
    lib.save(s)
    lib.note(s, "Slow and heavy", own=True)
    lib.add("song", "Attic")
    lib.add("voice", "Fiddle")
    return shelf.Shelf({}, Silent())


@fresh
def test_shelves_search_and_projects(d):
    b = shelves(d)
    assert [e["title"] for e in b.list] == ["Attic", "Docks"]
    b.handle("/")
    b.typed("heav")
    b.typed("y\r")
    assert [e["title"] for e in b.list] == ["Docks"] and b.typing is None
    b.handle("\x1b")
    b.handle("p")
    assert [e["title"] for e in b.list] == ["Docks"]
    b.handle("p")
    for _ in range(3):
        b.handle("\x1b[C")
    assert b.shelf == "voices" and [e["title"] for e in b.list] == ["Fiddle"]


@fresh
def test_changes_keep_what_another_session_wrote(d):
    b = shelves(d)
    b.step(1)
    other = lib.get("docks")
    other["key"] = "Dm"
    lib.save(other)  # after the screen read it
    b.handle("t")
    b.typed("Rainy night, fog\r")
    b.handle("s")
    b.handle("n")
    b.typed("Needs an accordion, don't you think?\n")
    b.handle("r")
    b.typed("\x15The Docks\r")
    e = lib.get("the docks")
    assert e["name"] == "docks" and e["key"] == "Dm" and e["tags"] == ["rainy-night", shelf.STAR] and e["versions"][0]["note"] == "first"
    assert lib.me() + ': "Needs an accordion, don\'t you think?"' in lib.notes(e).replace("**", "")
    assert len(b.changes) == 4 and b.chosen == "docks"
    before = len(b.changes)
    b.handle("f")
    b.handle("\x1b[A")
    b.handle("f")  # only two in a row count
    assert len(b.changes) == before and lib.get("docks")["stage"] == "in progress"


@fresh
def test_it_draws_at_any_size(d):
    import contextlib, io, os

    b = shelves(d)
    b.step(1)
    for lines in (12, 18, 24, 50):
        os.environ.update(LINES=str(lines), COLUMNS="100")
        try:
            for page in (None, 0):
                b.page = page
                with contextlib.redirect_stdout(io.StringIO()) as out:
                    b.draw()
                assert "Docks" in out.getvalue() and (lines < 18 or out.getvalue().count("\n") < lines), (lines, page, out.getvalue().count("\n"))
        finally:
            del os.environ["LINES"], os.environ["COLUMNS"]
