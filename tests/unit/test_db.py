from recipe_formatter.db import RecipeStore


def test_crud(tmp_path):
    s = RecipeStore(tmp_path / "r.db")
    a = s.create("Brownies", "src", "# Brownies\nx\n")
    b = s.create("apple pie", "src2", "# apple pie\ny\n")
    assert [r.title for r in s.list()] == ["apple pie", "Brownies"]
    assert [r.id for r in s.list("brown")] == [a.id]
    u = s.update(a.id, title="Fudge", structure="# Fudge\nx\n")
    assert u.title == "Fudge" and u.source_text == "src" and u.created_at == a.created_at
    assert s.update(999, title="nope") is None
    assert s.delete(b.id) and not s.delete(b.id)
    assert s.get(b.id) is None
    s.close()
    # persisted
    reopened = RecipeStore(tmp_path / "r.db")
    assert [r.title for r in reopened.list()] == ["Fudge"]
    reopened.close()


def test_memory_db_and_noop_update():
    s = RecipeStore(":memory:")
    r = s.create("T", "", "# T\n")
    assert s.update(r.id) == r  # nothing to change
    assert s.get(r.id + 1) is None
    s.close()


def test_creates_parent_directory(tmp_path):
    RecipeStore(tmp_path / "a" / "b" / "r.db").close()
    assert (tmp_path / "a" / "b" / "r.db").exists()
