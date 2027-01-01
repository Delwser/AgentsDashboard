"""What the AI of the Conversa page may do, what is spoken, and its settings."""
import os
import subprocess

import pytest

import chat_claude
import chat_config
import chat_rules

FIND = chat_claude.find  # the tests' own setup hides it, so no real tool is opened


@pytest.fixture(autouse=True)
def places(tmp_path, monkeypatch):
    """The temporary folder lives inside AppData, which can't be chosen: here the protected ones are others."""
    monkeypatch.setattr(chat_config, "CONFIG_FILE", tmp_path / "conversa.json")
    for name in ("WINDIR", "PROGRAMFILES", "PROGRAMFILES(X86)", "PROGRAMDATA", "APPDATA", "LOCALAPPDATA", "USERPROFILE"):
        folder = tmp_path / "pc" / name.lower().strip("()")
        folder.mkdir(parents=True)
        monkeypatch.setenv(name, str(folder))
    return tmp_path / "pc"


@pytest.mark.parametrize("text, said, shown", [
    ("<fala>Tudo certo.</fala>\nDois agentes.", "Tudo certo.", "Tudo certo.\n\nDois agentes."),
    ("Dois agentes rodaram.", "Dois agentes rodaram.", "Dois agentes rodaram."),
    ("<fala>Tudo certo.", "Tudo certo.", "Tudo certo."),
    ("<fala>Só isso.</fala>", "Só isso.", "Só isso."),
    ("Veja:\n```py\nx = 1\n```\nPronto.", "Veja: Pronto.", "Veja:\n```py\nx = 1\n```\nPronto."),
    ("Veja:\n```py\nx = 1", "Veja:", "Veja:\n```py\nx = 1"),
    ("## Título\n- **um** `dois`", "Título um dois", "## Título\n- **um** `dois`"),
    ("Olhei.\n<fala>Tudo certo.</fala>", "Tudo certo.", "Olhei.\n\nTudo certo."),
    ("<fala>Tudo cer", "Tudo cer", "Tudo cer"),
    ("<fa", "", ""),
    ("", "", ""),
])
def test_split(text, said, shown):
    assert chat_rules.split(text) == (said, shown)


def test_spoken_without_tag_stops_at_300_characters_at_a_sentence_end():
    said, shown = chat_rules.split("Uma frase de teste aqui. " * 40)
    assert said.endswith("aqui.") and 200 < len(said) <= 300 and len(shown) > 900
    assert len(chat_rules.split("palavra " * 200)[0]) <= 301


def test_spoken_is_ready_when_the_tag_closes():
    assert chat_rules.spoken_ready("<fala>Tudo") is None
    assert chat_rules.spoken_ready("Tudo certo") is None
    assert chat_rules.spoken_ready("<fala>Tudo certo.</fala>\nMais") == "Tudo certo."


def test_only_edit_and_write_inside_the_folders_reach_the_person(tmp_path):
    a, b = tmp_path / "proj", tmp_path / "proj2"
    a.mkdir()
    b.mkdir()

    def judge(tool, path, level="pastas"):
        return chat_rules.judge(tool, {"file_path": str(path)}, level, [str(a)])
    assert judge("Edit", a / "x.py") == "ask"
    assert judge("Write", a / "nova" / "x.py") == "ask"
    for tool, path in (("Edit", b / "x.py"), ("Edit", a / ".." / "proj2" / "x.py"), ("Bash", a / "x.py"),
                       ("Write", a / ".env"), ("Edit", a / "accounts.json"), ("Edit", a / ".codex" / "x.md"),
                       ("Edit", "x.py"), ("Edit", a), ("Write", f"{a}\\x.py:oculto"), ("Write", f"{a}\\.env.")):
        assert judge(tool, path) != "ask", path
    assert judge("Edit", a / "x.py", "consultar") != "ask"
    assert chat_rules.judge("Edit", {}, "pastas", [str(a)]) != "ask"
    assert chat_rules.judge("Edit", {"file_path": 3}, "pastas", [str(a)]) != "ask"


@pytest.mark.skipif(os.name != "nt", reason="atalhos do Windows")
def test_junction_out_of_the_folder_is_refused(tmp_path):
    a, out = tmp_path / "proj", tmp_path / "fora"
    a.mkdir()
    out.mkdir()
    subprocess.run(["cmd", "/c", "mklink", "/J", str(a / "atalho"), str(out)], check=True, capture_output=True)
    assert chat_rules.judge("Write", {"file_path": str(a / "atalho" / "x.py")}, "pastas", [str(a)]) != "ask"


@pytest.mark.parametrize("name, secret", [
    (".env", True), (".ENV.local", True), ("external_tokens.json", True), ("google_token.json", True), ("Accounts.json", True),
    ("sub/.claude/.credentials.json", True), ("minhas senhas.txt", True), ("id_rsa", True), (".Codex/config.toml", True),
    ("Google Passwords.csv", True), ("senhas.md", True), ("senhas.docx", True), ("Senhas.xlsx", True), ("id_ecdsa", True), (".envrc", True),
    (".htpasswd", True), ("x.jks", True), ("token", True), ("token.pickle", True), ("api_key.txt", True), ("apikeys.json", True),
    ("accounts.json.bak", True), ("google_token.json.bak", True), (".env.old", True), ("chave.pem.bak", True), ("logins.json", True),
    ("Login Data", True), ("secrets", True), ("api_keyboard.py", False), ("password_reset.html", False), ("tokens.css", False),
    ("credentials.py", False), ("tokenizer.py", False), ("contas.py", False), ("README.md", False),
])
def test_secret_files(tmp_path, name, secret):
    assert chat_rules.is_secret(str(tmp_path / name)) is secret


def test_a_shortcut_to_a_secret_folder_is_secret_too(tmp_path):
    (tmp_path / ".ssh").mkdir()
    subprocess.run(["cmd", "/c", "mklink", "/J", str(tmp_path / "chaves"), str(tmp_path / ".ssh")], check=True, capture_output=True)
    assert chat_rules.is_secret(str(tmp_path / "chaves" / "config"))


# ─── Settings ─────────────────────────────────────────────────────────────────

def test_config_starts_at_the_safest(tmp_path):
    assert chat_config.load() == {"provider": "", "level": "consultar", "folders": [], "speak": True, "aloud": "tudo", "missing": []}


def test_config_is_kept(tmp_path):
    folder = tmp_path / "proj"
    folder.mkdir()
    chat_config.update(provider="claude", folders=[str(folder), str(folder) + "\\"], level="pastas", speak=False)
    assert chat_config.load() == {"provider": "claude", "level": "pastas", "folders": [str(folder)], "speak": False, "aloud": "tudo", "missing": []}


@pytest.mark.parametrize("path", ["{t}/nada", "proj", "C:\\", "", "{pc}/userprofile", "{pc}", "{pc}/windir", "{pc}/windir/x", "{pc}/programfiles/x",
                                  "{pc}/appdata/x", "{pc}/localappdata", "{pc}/juntas", "{t}/.claude", "{t}/.codex/x", "{t}/.gemini", "{t}/.ssh"])
def test_config_refuses_the_folder(tmp_path, places, path, monkeypatch):
    path = path.format(t=tmp_path, pc=places)
    if path.endswith("juntas"):  # as C:/Users/x/AppData, which holds Local and Roaming
        monkeypatch.setenv("APPDATA", f"{path}\\Roaming")
    if path.startswith(str(tmp_path)) and "nada" not in path:
        os.makedirs(path, exist_ok=True)
    with pytest.raises(chat_config.Invalid):
        chat_config.update(folders=[path])
    assert chat_config.load()["folders"] == []


@pytest.mark.parametrize("fields", [{"level": "pastas"}, {"level": "tudo"}, {"provider": "outra"}, {"speak": 1}, {"aloud": "metade"}, {"folders": "C:\\x"}, {"nada": 1}])
def test_config_refuses(fields):
    with pytest.raises(chat_config.Invalid):
        chat_config.update(**fields)


def test_config_refuses_a_level_the_tool_does_not_have(tmp_path, monkeypatch):
    (tmp_path / "proj").mkdir()
    monkeypatch.setattr(chat_config.chat_tools.ALL["claude"], "levels", ("consultar",))
    with pytest.raises(chat_config.Invalid):
        chat_config.update(provider="claude", folders=[str(tmp_path / "proj")], level="pastas")


@pytest.mark.parametrize("text", ["{", "[]", '{"level": "pastas", "folders": []}', '{"level": "tudo"}', '{"level": "pastas", "folders": ["C:\\\\"]}'])
def test_config_file_broken_falls_back_to_consultar(text):
    chat_config.CONFIG_FILE.write_text(text, "utf-8")
    cfg = chat_config.load()
    assert cfg["level"] == "consultar" and cfg["folders"] == []


# ─── How Claude Code is opened ────────────────────────────────────────────────

def argv(level="consultar", folders=(), session=None):
    return chat_claude.argv("claude.exe", level, list(folders), "m.json", "s.json", "p.txt", session)


def after(args, flag):
    return args[args.index(flag) + 1]


def test_argv_always():
    a = argv()
    for flag in ("-p", "--verbose", "--include-partial-messages", "--restricted", "--strict-mcp-config"):
        assert flag in a
    assert after(a, "--input-format") == after(a, "--output-format") == "stream-json"
    assert after(a, "--mcp-config") == "m.json" and after(a, "--settings") == "s.json"
    assert after(a, "--append-system-prompt-file") == "p.txt"
    assert after(a, "--permission-prompt-tool") == "mcp__painel__aprovar" and after(a, "--model") == "sonnet"
    assert after(a, "--allowedTools") == "mcp__painel__agentes,mcp__painel__registro,mcp__painel__tarefas,mcp__painel__computador,mcp__painel__financas,mcp__painel__comando"
    assert not any("skip-permissions" in x for x in a)


def test_argv_by_level_and_session():
    a = argv()
    assert after(a, "--tools") == "" and "--add-dir" not in a and "--resume" not in a
    b = argv("pastas", ["C:\\um", "D:\\dois"], "abc")
    assert after(b, "--tools") == "Read,Edit,Write,Glob,Grep" and after(b, "--resume") == "abc"
    assert [b[i + 1] for i, x in enumerate(b) if x == "--add-dir"] == ["C:\\um", "D:\\dois"]


def test_settings_deny_every_secret():
    deny = chat_claude.settings()["permissions"]["deny"]
    assert "Read(//**/.env)" in deny and "Read(//**/accounts.json)" in deny and "Read(//**/.codex/**)" in deny
    assert len(deny) == len(chat_rules.SECRET_FILES) + len(chat_rules.SECRET_FOLDERS)


def test_find_looks_beyond_the_path(places, monkeypatch):
    monkeypatch.setattr(chat_claude.shutil, "which", lambda name: None)
    assert FIND() is None
    exe = places / "userprofile" / ".local" / "bin" / "claude.exe"
    exe.parent.mkdir(parents=True)
    exe.write_text("")
    assert FIND() == str(exe)


def test_a_folder_that_went_away_is_not_used_and_not_forgotten(tmp_path):
    one, two = tmp_path / "um", tmp_path / "dois"
    one.mkdir()
    two.mkdir()
    chat_config.update(folders=[str(one), str(two)], level="pastas")
    two.rename(tmp_path / "longe")
    cfg = chat_config.load()
    assert (cfg["level"], cfg["folders"], cfg["missing"]) == ("pastas", [str(one)], [str(two)])
    one.rename(tmp_path / "longe1")
    assert chat_config.load()["level"] == "consultar"
    chat_config.update(speak=False)  # saving something else keeps both
    (tmp_path / "longe1").rename(one)
    (tmp_path / "longe").rename(two)
    cfg = chat_config.load()
    assert (cfg["level"], cfg["folders"], cfg["missing"]) == ("pastas", [str(one), str(two)], [])


def test_a_missing_folder_can_stay_or_go_when_the_list_changes(tmp_path):
    one, two = tmp_path / "um", tmp_path / "dois"
    one.mkdir()
    two.mkdir()
    chat_config.update(folders=[str(one), str(two)], level="pastas")
    two.rmdir()
    assert chat_config.update(folders=[str(one), str(two)])["missing"] == [str(two)]
    assert chat_config.update(folders=[str(one)])["missing"] == []
    with pytest.raises(chat_config.Invalid):
        chat_config.update(folders=[str(one), str(two)])  # no longer known


# ─── The whole answer aloud, and the call ─────────────────────────────────────

LONG = """<fala>São dois agentes. Um falhou.</fala>
## Detalhes
- **Email-agent** rodou às 9h
- O log está em C:\\Users\\V\\proj\\erro.log. Veja https://x.dev/a?b=1 depois

| a | b |
|---|---|
| 1 | 2 |
1. Primeiro passo
```py
x = 1. y
```
Acabou"""


def test_the_whole_answer_aloud_leaves_out_what_only_the_screen_shows():
    assert chat_rules.aloud(LONG, True) == ["São dois agentes.", "Um falhou.", "Detalhes.", "Email-agent rodou às 9h.",
                                            "O log está em erro.log.", "Veja link depois.", "Primeiro passo.", "Acabou."]


def test_aloud_while_it_arrives_never_takes_back_what_was_said():
    whole, said = chat_rules.aloud(LONG, True), 0
    for n in range(len(LONG) + 1):
        now = chat_rules.aloud(LONG[:n], False)
        assert now == whole[:len(now)], LONG[:n]
        assert len(now) >= said
        said = len(now)
    assert said == len(whole) - 1  # only the last one waits for the end


def test_aloud_waits_for_the_tag_while_it_arrives():
    assert chat_rules.aloud("Vou olhar. Já volto. ", False) == []
    assert chat_rules.aloud("Vou olhar. Já volto.", True) == ["Vou olhar.", "Já volto."]


@pytest.mark.parametrize("text, ends", [
    ("Encerrar a chamada.", True), ("Certo, por enquanto encerra a ligação", True), ("pode desligar a chamada, obrigado", True), ("Desligar", True),
    ("Tchau!", True), ("encerrar call por favor", True), ("finaliza essa chamada", True),
    ("não encerra a chamada", False), ("Como faço para desligar o computador?", False), ("encerrar a chamada do Teams trava o PC, sabe por quê?", False),
    ("me fale da chamada de ontem", False), ("", False),
])
def test_what_ends_the_call(text, ends):
    assert chat_rules.ends_call(text) is ends
