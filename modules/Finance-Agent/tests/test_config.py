import json

import pytest

from financecore import config


def write(base, text):
    (base / "ativos.json").write_bytes(text)


def test_hand_edited_list(tmp_path):
    write(tmp_path, b'\xef\xbb\xbf{"ativos": ["mxrf11", " MXRF11 ", "PETR4.SA", "b3sa3", 7, "nao sei"], "intervalo_minutos": 0}')
    s = config.load(tmp_path)
    assert s.ativos == ["MXRF11", "PETR4", "B3SA3"]
    assert s.ignorados == ["7", "nao sei"]
    assert s.intervalo == 1


def test_broken_file_says_where_and_is_never_overwritten(tmp_path):
    raw = b'{\n "ativos": ["MXRF11",]\n}'
    write(tmp_path, raw)
    with pytest.raises(config.ConfigError, match="linha 2"):
        config.load(tmp_path)
    for change in (config.add, config.remove):
        with pytest.raises(config.ConfigError):
            change("PETR4", tmp_path)
    assert (tmp_path / "ativos.json").read_bytes() == raw


@pytest.mark.parametrize("text", [b"[]", b"{}", b'{"ativos": "MXRF11"}'])
def test_wrong_shape(tmp_path, text):
    write(tmp_path, text)
    with pytest.raises(config.ConfigError, match="precisa ter uma lista"):
        config.load(tmp_path)


def test_wrong_encoding(tmp_path):
    write(tmp_path, '{"ativos": [], "obs": "ação"}'.encode("cp1252"))
    with pytest.raises(config.ConfigError, match="UTF-8"):
        config.load(tmp_path)


def test_add_and_remove_keep_the_rest_of_the_file(tmp_path):
    write(tmp_path, b'{"ativos": ["MXRF11"], "intervalo_minutos": 10, "obs": "minha"}')
    assert config.add(" petr4 ", tmp_path) == "PETR4"
    with pytest.raises(config.ConfigError, match="já está"):
        config.add("PETR4", tmp_path)
    assert config.remove("mxrf11", tmp_path) is True
    assert config.remove("MXRF11", tmp_path) is False
    assert json.loads((tmp_path / "ativos.json").read_text("utf-8")) == {
        "ativos": ["PETR4"], "intervalo_minutos": 10, "obs": "minha"}


@pytest.mark.parametrize("code", ["", "MXRF", "../X11", "MXRF11?x=1", "MXRF 11", "MXRF111"])
def test_bad_codes(tmp_path, code):
    with pytest.raises(config.ConfigError):
        config.add(code, tmp_path)


def test_ensure_creates_once(tmp_path):
    config.ensure(tmp_path)
    assert config.load(tmp_path).ativos == ["MXRF11"]
    write(tmp_path, b'{"ativos": []}')
    config.ensure(tmp_path)
    assert config.load(tmp_path).ativos == []
