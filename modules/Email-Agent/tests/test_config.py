import json

from emailcore.config import (Account, atomic_write_json, load_accounts, load_filters,
                              load_profile, load_settings, save_accounts, save_profile)


def test_atomic_write_json_roundtrip_and_no_tmp_left(tmp_path):
    path = tmp_path / "sub" / "x.json"
    atomic_write_json(path, {"a": "ção", "n": [1, 2]})
    assert json.loads(path.read_text(encoding="utf-8")) == {"a": "ção", "n": [1, 2]}
    assert [p.name for p in path.parent.iterdir()] == ["x.json"]


def test_atomic_write_retries_when_target_is_briefly_locked(tmp_path, monkeypatch):
    # Windows: os.replace fails while another process (the dashboard) has the file open
    import emailcore.config as config
    real_replace = config.os.replace
    attempts = []

    def flaky_replace(src, dst):
        attempts.append(1)
        if len(attempts) < 3:
            raise PermissionError("arquivo em uso")
        real_replace(src, dst)

    monkeypatch.setattr(config.os, "replace", flaky_replace)
    monkeypatch.setattr(config.time, "sleep", lambda s: None)
    atomic_write_json(tmp_path / "x.json", {"ok": True})
    assert json.loads((tmp_path / "x.json").read_text(encoding="utf-8")) == {"ok": True}
    assert len(attempts) == 3


def test_load_settings_defaults_when_missing(tmp_path):
    s = load_settings(tmp_path)
    assert s["modelo"] == "qwen2.5:3b"
    assert s["max_emails"] == 100
    assert s["dias_retencao"] == 7
    assert s["espera_max_s"] == 180
    assert s["ollama_url"] == "http://127.0.0.1:11434"


def test_load_settings_merges_user_file(tmp_path):
    (tmp_path / "config.json").write_text('{"modelo": "x"}', encoding="utf-8")
    s = load_settings(tmp_path)
    assert s["modelo"] == "x"
    assert s["max_emails"] == 100


def test_load_filters_default(tmp_path):
    assert load_filters(tmp_path) == {"versao": 1, "limite": 60, "regras": []}


def test_accounts_roundtrip(tmp_path):
    accs = [Account("Pessoal", "a@gmail.com", "#7c9dff"), Account("Outra", "b@gmail.com", "#3dd68c")]
    save_accounts(accs, tmp_path)
    assert load_accounts(tmp_path) == accs


def test_accounts_missing_is_empty(tmp_path):
    assert load_accounts(tmp_path) == []


def test_profile_missing_is_empty(tmp_path):
    assert load_profile(tmp_path) == ""


def test_profile_roundtrip(tmp_path):
    save_profile("me importam prazos", tmp_path)
    assert load_profile(tmp_path) == "me importam prazos"
