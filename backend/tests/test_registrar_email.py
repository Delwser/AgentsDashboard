import importlib.util
from pathlib import Path

import pytest

import agent_manager as am
import email_bridge as eb

SCRIPT = Path(__file__).resolve().parents[2] / "installer" / "registrar_email.py"


@pytest.fixture
def reg(tmp_path, monkeypatch):
    monkeypatch.setattr(eb, "CONFIG_FILE", tmp_path / "email.json")
    spec = importlib.util.spec_from_file_location("registrar_email", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture
def email_dir(tmp_path):
    d = tmp_path / "Email Agent ç"
    (d / "emailcore").mkdir(parents=True)
    (d / "emailcore" / "view.py").write_text("", encoding="utf-8")
    (d / "email_agent.py").write_text("", encoding="utf-8")
    return d


def test_register_creates_agent_and_links_it(reg, email_dir):
    aid, created = reg.register(email_dir)
    assert created
    a = am.get_agent(aid)
    assert (a["name"], a["script"], a["start_with_panel"], a["default_start"], a["advanced_args"]) == \
        ("Email-agent", "email_agent.py", True, "avancado", "--resumo")
    assert eb.get_config()["agent_id"] == aid


def test_register_twice_keeps_one_agent(reg, email_dir):
    aid, _ = reg.register(email_dir)
    assert reg.register(email_dir) == (aid, False)
    assert len(am.list_agents()) == 1


def test_register_reuses_agent_with_same_folder_and_relinks(reg, email_dir):
    own = am.create_agent("x1", name="Meu e-mail", folder=str(email_dir), script="email_agent.py")
    assert reg.register(Path(str(email_dir).upper())) == (own["id"], False)
    assert am.get_agent("x1")["name"] == "Meu e-mail"
    assert eb.get_config()["agent_id"] == "x1"
    assert len(am.list_agents()) == 1


def test_register_rejects_folder_without_email_agent(reg, tmp_path):
    d = tmp_path / "outra"
    d.mkdir()
    (d / "email_agent.py").write_text("", encoding="utf-8")
    with pytest.raises(am.Invalid):
        reg.register(d)
