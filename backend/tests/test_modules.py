"""Installing, updating and removing a module, from a small local server."""
import hashlib
import http.server
import io
import json
import threading
import zipfile

import pytest
from conftest import wait_for
from fastapi.testclient import TestClient

import agent_manager as am
import main
import modules

c = TestClient(main.app, base_url="http://localhost")
SCRIPT = "import time\nprint('oi', flush=True)\ntime.sleep(60)\n"


def packed(files):
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        for name, text in files.items():
            z.writestr(name, text)
    return out.getvalue()


V1 = {"finance_agent.py": SCRIPT, "financecore/view.py": "V = 1\n", "financecore/velho.py": "", "ativos.json": '{"ativos": []}'}
V2 = {"finance_agent.py": SCRIPT, "financecore/view.py": "V = 2\n", "ativos.json": '{"ativos": []}'}


class Server:
    def __init__(self):
        self.body, self.status, self.asked = b"", None, []
        outer = self

        class H(http.server.BaseHTTPRequestHandler):
            def do_GET(self):  # noqa: N802
                outer.asked.append(self.path)
                if outer.status:
                    return self.send_error(outer.status)
                self.send_response(200)
                self.send_header("Content-Length", str(len(outer.body)))
                self.end_headers()
                self.wfile.write(outer.body)

            def log_message(self, *a):
                pass
        self.http = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=self.http.serve_forever, daemon=True).start()


@pytest.fixture
def shop(tmp_path, monkeypatch):
    """offer(files, version) puts a module in the catalogue and on the server."""
    s = Server()
    monkeypatch.setattr(modules, "FOLDER", tmp_path / "modulos")
    monkeypatch.setattr(modules, "WAITS", (0, 0))
    monkeypatch.setattr(modules, "_jobs", {})
    monkeypatch.setattr(modules, "_address", lambda m: f"http://127.0.0.1:{s.http.server_port}/{m.file}")
    real = modules.CATALOG["financas"]

    def offer(files=V1, version="1.0.0"):
        s.body = packed(files)
        monkeypatch.setitem(modules.CATALOG, "financas", real._replace(
            version=version, size=len(s.body), sha=hashlib.sha256(s.body).hexdigest()))
    s.offer = offer
    offer()
    yield s
    for a in am.list_agents():
        am.delete_agent(a["id"])
    s.http.shutdown()


def look():
    return c.get("/api/modules").json()[0]


def install():
    assert c.post("/api/modules/financas").status_code == 202
    assert wait_for(lambda: look()["state"] != "downloading")
    return look()


def test_nothing_installed_at_first(shop):
    m = look()
    assert (m["id"], m["name"], m["state"], m["route"], m["version"]) == ("financas", "Finanças", "missing", "#/financas", "1.0.0")
    assert m["agent_id"] is None and not m["update"]


def test_install_puts_the_agent_on_the_list_and_starts_it(shop):
    m = install()
    assert m["state"] == "ready" and m["error"] is None
    agent = am.get_agent(m["agent_id"])
    assert agent["name"] == "Finanças" and agent["start_with_panel"] and agent["status"] == "running"
    assert (modules.FOLDER / "financas" / "ativos.json").read_text() == '{"ativos": []}'
    assert install()["agent_id"] == m["agent_id"] and len(am.list_agents()) == 1  # twice changes nothing


def test_update_keeps_what_belongs_to_the_person(shop):
    first, folder = install(), modules.FOLDER / "financas"
    (folder / "ativos.json").write_text('{"ativos": ["PETR4"]}')
    (folder / "dados").mkdir()
    (folder / "dados" / "cotacoes.json").write_text("{}")
    shop.offer(V2, "1.1.0")
    assert look()["update"] and look()["state"] == "ready"
    m = install()
    assert not m["update"] and m["agent_id"] == first["agent_id"] and am.get_agent(m["agent_id"])["status"] == "running"
    assert (folder / "financecore" / "view.py").read_text() == "V = 2\n"
    assert not (folder / "financecore" / "velho.py").exists()  # nothing of the old version stays mixed
    assert "PETR4" in (folder / "ativos.json").read_text() and (folder / "dados" / "cotacoes.json").exists()


def test_update_does_not_start_an_agent_that_was_stopped(shop):
    m = install()
    am.stop_agent(m["agent_id"])
    shop.offer(V2, "1.1.0")
    install()
    assert am.get_agent(m["agent_id"])["status"] == "stopped"


def test_remove_keeps_the_list_for_next_time(shop):
    m, folder = install(), modules.FOLDER / "financas"
    (folder / "ativos.json").write_text('{"ativos": ["PETR4"]}')
    assert c.delete("/api/modules/financas").status_code == 204
    assert look()["state"] == "missing" and am.list_agents() == []
    assert [f.name for f in folder.rglob("*") if f.is_file()] == ["ativos.json"]
    install()
    assert "PETR4" in (folder / "ativos.json").read_text() and look()["agent_id"] != m["agent_id"]


def test_agent_registered_by_hand_counts_and_its_folder_is_never_touched(shop, tmp_path):
    mine = tmp_path / "meu"
    (mine / "financecore").mkdir(parents=True)
    (mine / "financecore" / "view.py").write_text("")
    (mine / "finance_agent.py").write_text(SCRIPT)
    am.create_agent("a1", name="Meu", folder=str(mine), script="finance_agent.py")
    m = look()
    assert m["state"] == "ready" and m["agent_id"] == "a1" and not m["own"] and not m["update"]
    assert c.post("/api/modules/financas").status_code == 409
    assert c.delete("/api/modules/financas").status_code == 204
    assert (mine / "finance_agent.py").exists() and look()["state"] == "missing"


def test_changed_file_is_refused(shop):
    shop.body = packed(V2) + b" "
    m = install()
    assert m["state"] == "error" and "diferente" in m["error"] and am.list_agents() == []
    assert not (modules.FOLDER / "financas").exists()


@pytest.mark.parametrize("status,said,times", [(404, "não respondeu", 3), (403, "bloqueou", 1)])
def test_site_that_refuses(shop, status, said, times):
    shop.status = status
    assert said in install()["error"] and len(shop.asked) == times
    shop.status = None
    assert install()["state"] == "ready"


def test_unknown_module_and_other_sites(shop):
    assert c.post("/api/modules/nada").status_code == 404
    assert c.delete("/api/modules/nada").status_code == 404
    assert c.post("/api/modules/financas", headers={"Origin": "https://evil.example"}).status_code == 403


def test_voice_only_offers_pages_that_exist(shop):
    assert "#/financas" not in c.get("/api/voice/commands").json()["pages"]
    assert "#/modulos" in c.get("/api/voice/commands").json()["pages"]
    install()
    assert "#/financas" in c.get("/api/voice/commands").json()["pages"]


def test_catalogue_is_pinned_to_our_repository():
    for id_, m in modules.CATALOG.items():
        assert m.id == id_ and len(m.sha) == 64 and m.size > 0 and m.version in m.file
        assert modules._address(m).startswith("https://github.com/Delwser/AgentsDashboard/releases/download/v")
        assert json.dumps(m.personal)


def test_new_version_is_used_without_restarting_the_dashboard(shop):
    import finance_bridge as fb
    core = {"finance_agent.py": SCRIPT, "ativos.json": "{}", "financecore/__init__.py": "",
            **{f"financecore/{n}.py": "" for n in ("config", "refresh", "sources")}}
    shop.offer({**core, "financecore/view.py": "def build(base): return {'v': 1}\n"})
    install()
    assert c.get("/api/finance").json()["v"] == 1
    shop.offer({**core, "financecore/view.py": "def build(base): return {'v': 22}\n"}, "1.1.0")
    install()
    assert c.get("/api/finance").json()["v"] == 22
    c.delete("/api/modules/financas")
    assert c.get("/api/finance").json() == {"agent_id": None}
    fb._reset_import_state()


def test_package_is_always_the_same_and_has_nothing_personal(tmp_path):
    import subprocess
    import sys
    sys.path.insert(0, str(main.paths.ROOT / "installer"))
    import modulo
    repo = tmp_path / "agente"
    (repo / "financecore").mkdir(parents=True)
    (repo / "tests").mkdir()
    for name in ("finance_agent.py", "financecore/view.py", "tests/test_x.py", "README.md"):
        (repo / name).write_text("x\n")
    (repo / ".gitignore").write_text("ativos.json\n")
    git = ["git", "-C", str(repo), "-c", "user.name=x", "-c", "user.email=x@example.com"]
    for args in (["init", "-q"], ["add", "."], ["commit", "-qm", "x"]):
        subprocess.run([*git, *args], check=True, capture_output=True)
    (repo / "ativos.json").write_text('{"ativos": ["PETR4"]}')  # the person's own, not committed
    one = modulo.pacote(repo, modules.CATALOG["financas"])
    assert one == modulo.pacote(repo, modules.CATALOG["financas"])
    with zipfile.ZipFile(io.BytesIO(one)) as z:
        assert sorted(z.namelist()) == ["README.md", "ativos.json", "finance_agent.py", "financecore/view.py"]
        assert json.loads(z.read("ativos.json"))["ativos"] == []


def test_same_folder_by_another_path_is_still_ours(shop, tmp_path, monkeypatch):
    """Windows may show the data folder by two paths (a link, or an app that keeps its own AppData)."""
    import _winapi
    real, link = tmp_path / "real", tmp_path / "atalho"
    real.mkdir()
    _winapi.CreateJunction(str(real), str(link))
    monkeypatch.setattr(modules, "FOLDER", link / "modulos")
    m = install()
    assert m["own"]
    am.update_agent(m["agent_id"], folder=str(real / "modulos" / "financas"))
    assert look()["own"]
    c.delete("/api/modules/financas")
    assert [f.name for f in (real / "modulos").rglob("*") if f.is_file()] == ["ativos.json"]


# ─── A module that is not an agent (Conversa) ─────────────────────────────────

def chat_module(shop, monkeypatch, files, version):
    shop.body = packed(files)
    monkeypatch.setitem(modules.CATALOG, "conversa", modules.CATALOG["conversa"]._replace(
        version=version, size=len(shop.body), sha=hashlib.sha256(shop.body).hexdigest()))


def chat_look():
    return next(m for m in c.get("/api/modules").json() if m["id"] == "conversa")


def chat_install():
    assert c.post("/api/modules/conversa").status_code == 202
    assert wait_for(lambda: chat_look()["state"] != "downloading")
    return chat_look()


def test_module_without_agent_installs_updates_and_removes(shop, monkeypatch):
    told = []
    monkeypatch.setattr(modules, "changed", [lambda: told.append(1)])
    folder = modules.FOLDER / "conversa"
    chat_module(shop, monkeypatch, {"painel_mcp.py": "V = 1", "velho.py": ""}, "1.0.0")
    assert not chat_look()["installed"] and modules.folder("conversa") is None
    m = chat_install()
    assert (m["state"], m["installed"], m["own"], m["update"], m["agent_id"]) == ("ready", True, True, False, None)
    assert modules.folder("conversa") == folder and am.list_agents() == [] and len(told) == 1
    chat_module(shop, monkeypatch, {"painel_mcp.py": "V = 2"}, "1.1.0")
    assert chat_look()["update"]
    assert not chat_install()["update"] and (folder / "painel_mcp.py").read_text() == "V = 2" and not (folder / "velho.py").exists()
    assert am.list_agents() == [] and len(told) == 2
    assert c.delete("/api/modules/conversa").status_code == 204
    assert not chat_look()["installed"] and not folder.exists() and len(told) == 3


def test_hidden_page_follows_the_module(shop, monkeypatch):
    chat_module(shop, monkeypatch, {"painel_mcp.py": ""}, "1.0.0")
    assert "#/conversa" in modules.hidden_pages()
    chat_install()
    assert "#/conversa" not in modules.hidden_pages()


def test_own_agent_with_the_same_file_is_not_this_module(shop, tmp_path, monkeypatch):
    chat_module(shop, monkeypatch, {"painel_mcp.py": ""}, "1.0.0")
    (tmp_path / "meu").mkdir()
    (tmp_path / "meu" / "painel_mcp.py").write_text(SCRIPT)
    am.create_agent("a1", name="Meu", folder=str(tmp_path / "meu"), script="painel_mcp.py")
    assert not chat_look()["installed"]
    chat_install()
    c.delete("/api/modules/conversa")
    assert [a["id"] for a in am.list_agents()] == ["a1"] and (tmp_path / "meu" / "painel_mcp.py").exists()


def test_half_installed_is_not_installed(shop):
    folder = modules.FOLDER / "conversa"
    folder.mkdir(parents=True)
    (folder / "painel_mcp.py").write_text("")
    (folder / "modulo.json").write_text('{"version": "", "files": ["painel_mcp.py"]}')
    assert not chat_look()["installed"]


def test_agent_modules_say_installed_too(shop):
    assert not look()["installed"]
    assert install()["installed"]
