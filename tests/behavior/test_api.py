import pytest
from fastapi.testclient import TestClient

from recipe_formatter.app import create_app


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("RF_OLLAMA_URL", "http://127.0.0.1:9")  # nothing listens here
    monkeypatch.setenv("RF_OLLAMA_TIMEOUT", "2")
    with TestClient(create_app(tmp_path / "t.db", allowed_hosts=["testserver"])) as c:
        yield c


def test_crud_flow(client, fixture_text):
    src = fixture_text("brownies_pasted.txt")
    r = client.post("/api/recipes", json={"source_text": src})
    assert r.status_code == 201
    rec = r.json()
    assert rec["title"] == "Espresso Brownies" and "melt" in rec["structure"]

    assert [x["title"] for x in client.get("/api/recipes").json()] == ["Espresso Brownies"]
    assert client.get("/api/recipes?q=zzz").json() == []

    new = rec["structure"].replace("# Espresso Brownies", "# Mocha Brownies")
    r = client.put(f"/api/recipes/{rec['id']}", json={"structure": new})
    assert r.json()["title"] == "Mocha Brownies" and r.json()["source_text"] == src

    assert client.delete(f"/api/recipes/{rec['id']}").status_code == 204
    assert client.get(f"/api/recipes/{rec['id']}").status_code == 404
    assert client.delete(f"/api/recipes/{rec['id']}").status_code == 404


def test_bad_structure_rejected(client):
    r = client.post("/api/recipes", json={"structure": "a\n    b\n  c\n"})
    assert r.status_code == 422 and "line 3" in r.json()["detail"]
    assert client.post("/api/recipes", json={}).status_code == 422


@pytest.mark.parametrize("fmt,ctype", [("svg", "image/svg+xml"), ("png", "image/png"),
                                       ("jpg", "image/jpeg"), ("pdf", "application/pdf")])
def test_card_export(client, fixture_text, fmt, ctype):
    rid = client.post("/api/recipes", json={"structure": fixture_text("brownies.txt")}).json()["id"]
    r = client.get(f"/api/recipes/{rid}/card.{fmt}")
    assert r.status_code == 200 and r.headers["content-type"].startswith(ctype)
    assert 'filename="espresso-brownies.' in r.headers["content-disposition"]


def test_sheet_and_print(client, fixture_text):
    ids = [client.post("/api/recipes", json={"structure": fixture_text("brownies.txt")}).json()["id"]
           for _ in range(3)]
    q = f"ids={','.join(map(str, ids))}&per_page=2"
    pdf = client.get(f"/api/sheet.pdf?{q}")
    assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF")
    assert client.get(f"/api/sheet.png?{q}&page=2").content.startswith(b"\x89PNG")
    assert client.get(f"/api/sheet.png?{q}&page=3").status_code == 404
    html = client.get(f"/print?{q}").text
    assert html.count('<div class="page">') == 2
    assert client.get("/api/sheet.pdf?ids=999").status_code == 404
    assert client.get(f"/api/sheet.pdf?ids={ids[0]}&per_page=5").status_code == 422


def test_parse_and_preview(client, fixture_text):
    r = client.post("/api/parse", json={"text": fixture_text("cookies_pasted.txt")}).json()
    assert r["method"] == "heuristic" and "# The Best Chocolate Chip Cookies" in r["structure"]
    svg = client.post("/api/preview", json={"structure": r["structure"]})
    assert svg.headers["content-type"].startswith("image/svg+xml") and "<svg" in svg.text


def test_llm_falls_back_when_unreachable(client, fixture_text):
    r = client.post("/api/parse", json={"text": fixture_text("cookies_pasted.txt"), "method": "llm"}).json()
    assert r["method"] == "heuristic" and "warning" in r


def test_index_served(client):
    assert "Recipe Formatter" in client.get("/").text
    assert client.get("/static/app.js").status_code == 200



# --- user journeys and error paths --------------------------------------------

def test_journey_paste_edit_export_print(client, fixture_text):
    """A user pastes two recipes, fixes one, downloads it, and prints both on a page."""
    cfg = client.get("/api/config").json()
    assert cfg == {"llm_enabled": True, "llm_model": "gpt-oss:20b"}

    parsed = client.post("/api/parse", json={"text": fixture_text("brownies_pasted.txt")}).json()
    preview = client.post("/api/preview", json={"structure": parsed["structure"]}).text
    assert ">melt<" in preview and ">fold<" in preview
    brownies = client.post("/api/recipes", json={"source_text": fixture_text("brownies_pasted.txt"),
                                                 "structure": parsed["structure"]}).json()
    cookies = client.post("/api/recipes", json={"source_text": fixture_text("cookies_pasted.txt")}).json()

    fixed = brownies["structure"].replace("bake for 30 to 40 minutes", "bake 350°F 30 to 40 min")
    client.put(f"/api/recipes/{brownies['id']}", json={"structure": fixed})
    svg = client.get(f"/api/recipes/{brownies['id']}/card.svg?inline=true")
    assert "bake 350°F" in svg.text and svg.headers["content-disposition"].startswith("inline")

    titles = [r["title"] for r in client.get("/api/recipes").json()]
    assert titles == ["Espresso Brownies", "The Best Chocolate Chip Cookies"]
    sheet = client.get(f"/api/sheet.svg?ids={brownies['id']},{cookies['id']}&per_page=2&paper=a4&landscape=true")
    assert sheet.status_code == 200 and sheet.text.count("<g transform") == 2


def test_ai_format_success(client, fixture_text, monkeypatch):
    from recipe_formatter import app as app_module

    seen = []
    monkeypatch.setattr(app_module.llm, "parse_with_llm",
                        lambda text, model=None: seen.append(model) or (None, "# AI\nmix\n  a\n"))
    r = client.post("/api/parse", json={"text": "anything", "method": "llm"}).json()
    assert r == {"structure": "# AI\nmix\n  a\n", "method": "llm"}
    client.post("/api/parse", json={"text": "anything", "method": "llm", "model": "qwen3:8b"})
    assert seen == [None, "qwen3:8b"]


def test_parse_rejects_oversized_model_name(client):
    r = client.post("/api/parse", json={"text": "x", "method": "llm", "model": "m" * 201})
    assert r.status_code == 422


def test_models_listed(client, monkeypatch):
    from recipe_formatter import app as app_module

    monkeypatch.setattr(app_module.llm, "list_models", lambda: ["a:1", "b:2"])
    assert client.get("/api/models").json() == {"models": ["a:1", "b:2"]}


def test_models_unreachable(client):
    r = client.get("/api/models").json()
    assert r["models"] == [] and "could not list" in r["error"]


def test_ai_disabled_in_config(tmp_path, monkeypatch):
    monkeypatch.setenv("RF_OLLAMA_URL", "")
    with TestClient(create_app(tmp_path / "x.db", allowed_hosts=["testserver"])) as c:
        assert c.get("/api/config").json()["llm_enabled"] is False


def test_update_source_only_keeps_title(client):
    rid = client.post("/api/recipes", json={"structure": "# Keep\nx\n"}).json()["id"]
    r = client.put(f"/api/recipes/{rid}", json={"source_text": "new paste"}).json()
    assert r["title"] == "Keep" and r["source_text"] == "new paste"
    assert client.put("/api/recipes/999", json={"structure": "x"}).status_code == 404


def test_untitled_recipe(client):
    assert client.post("/api/recipes", json={"structure": "x\n"}).json()["title"] == "Untitled recipe"


@pytest.mark.parametrize("url,status", [
    ("/api/recipes/{id}/card.gif", 404),
    ("/api/recipes/999/card.png", 404),
    ("/api/sheet.gif?ids={id}", 404),
    ("/api/sheet.pdf?ids=a,b", 422),
    ("/api/sheet.pdf?ids=,", 422),
    ("/api/sheet.pdf?ids={id}&paper=legal", 422),
    ("/print?ids=", 422),
])
def test_export_errors(client, url, status):
    rid = client.post("/api/recipes", json={"structure": "# T\nx\n"}).json()["id"]
    assert client.get(url.format(id=rid)).status_code == status


def test_preview_reports_structure_errors(client):
    r = client.post("/api/preview", json={"structure": "a\n    b\n  c\n"})
    assert r.status_code == 422 and "line 3" in r.json()["detail"]


def test_rejects_foreign_host_header(tmp_path, monkeypatch):
    """A rebound DNS name pointing at localhost must not reach the API."""
    monkeypatch.delenv("RF_ALLOWED_HOSTS", raising=False)
    with TestClient(create_app(tmp_path / "h.db"), base_url="http://localhost:8000") as c:
        assert c.get("/api/recipes").status_code == 200
        assert c.get("/api/recipes", headers={"host": "evil.example:8000"}).status_code == 400
        assert c.delete("/api/recipes/1", headers={"host": "attacker.test"}).status_code == 400
