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


def test_quantities_by_hand_next_to_plain_codes(tmp_path):
    write(tmp_path, b'{"ativos": ["PETR4", {"codigo": "mxrf11", "quantidade": 100}, {"codigo": "HGLG11", "quantidade": "10"},'
                    b' {"codigo": "VALE3"}, {"codigo": "ITUB4", "quantidade": "dez"}, {"codigo": "BBAS3", "quantidade": -5},'
                    b' {"quantidade": 3}]}')
    s = config.load(tmp_path)
    assert s.ativos == ["PETR4", "MXRF11", "HGLG11", "VALE3", "ITUB4", "BBAS3"]
    assert s.quantidades == {"MXRF11": 100, "HGLG11": 10}
    assert s.sem_quantidade == ("ITUB4", "BBAS3")
    assert s.ignorados == ["None"]


def test_set_quantity(tmp_path):
    def items():
        return json.loads((tmp_path / "ativos.json").read_text("utf-8"))["ativos"]
    write(tmp_path, b'{"ativos": ["MXRF11", {"codigo": "petr4", "obs": "minha"}]}')
    assert config.set_quantity("mxrf11", 100, tmp_path) and config.set_quantity("PETR4", "7", tmp_path)
    assert items() == [{"codigo": "MXRF11", "quantidade": 100}, {"codigo": "PETR4", "obs": "minha", "quantidade": 7}]
    assert config.set_quantity("MXRF11", "", tmp_path) and config.set_quantity("PETR4", 0, tmp_path)
    assert items() == ["MXRF11", {"codigo": "PETR4", "obs": "minha"}]
    assert config.set_quantity("VALE3", 1, tmp_path) is False
    config.set_quantity("MXRF11", 5, tmp_path)
    with pytest.raises(config.ConfigError, match="já está"):
        config.add("MXRF11", tmp_path)
    assert config.remove("MXRF11", tmp_path) and config.load(tmp_path).ativos == ["PETR4"]


@pytest.mark.parametrize("value", [-1, 1.5, "1,5", "dez", True, 10**12, [], "²"])
def test_bad_quantities(tmp_path, value):
    write(tmp_path, b'{"ativos": ["MXRF11"]}')
    with pytest.raises(config.ConfigError, match="número inteiro"):
        config.set_quantity("MXRF11", value, tmp_path)


def test_every_hour_unless_the_person_changes_it(tmp_path):
    config.ensure(tmp_path)
    assert config.load(tmp_path).intervalo == 60
    write(tmp_path, b'{"ativos": ["MXRF11"]}')
    assert config.load(tmp_path).intervalo == 60
