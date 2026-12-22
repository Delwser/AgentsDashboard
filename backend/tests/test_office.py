import pytest
from fastapi.testclient import TestClient

import agent_manager as am
import main
import office

c = TestClient(main.app, base_url="http://localhost")

LOOK = {
    "skin": "#f2c9a0", "hair": "curto", "hairColor": "#2b1d14", "top": "moletom",
    "topColor": "#5b8cff", "bottom": "calca", "bottomColor": "#2a2f45",
    "glasses": "redondo", "hat": "nenhum", "accessory": "fone", "extraColor": "#ff2bd6",
}


@pytest.fixture
def agent(argv_agent):
    return am.create_agent("a1", name="Teste", folder=str(argv_agent), script="run.py")


def test_save_and_read_look(agent):
    assert c.get("/api/office").json() == {"looks": {}}
    r = c.put("/api/office/a1", json=LOOK)
    assert r.status_code == 200 and r.json() == LOOK
    assert c.get("/api/office").json() == {"looks": {"a1": LOOK}}


def test_unknown_agent_and_bad_values(agent):
    assert c.put("/api/office/nope", json=LOOK).status_code == 404
    assert c.put("/api/office/a1", json={**LOOK, "hair": "x"}).status_code == 422
    assert c.put("/api/office/a1", json={**LOOK, "topColor": "red"}).status_code == 422
    assert c.get("/api/office").json() == {"looks": {}}


def test_deleting_agent_drops_look(agent):
    c.put("/api/office/a1", json=LOOK)
    assert c.delete("/api/agents/a1").status_code == 204
    assert office.list_looks() == {}


@pytest.mark.parametrize("content", ["{ruim", "[1, 2]", ""])
def test_broken_file_is_ignored(content):
    office.OFFICE_FILE.write_text(content, encoding="utf-8")
    assert c.get("/api/office").json() == {"looks": {}}
