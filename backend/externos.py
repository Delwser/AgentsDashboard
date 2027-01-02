"""Módulos externos: instalar um módulo-agente a partir de um .zip local que a
pessoa escolhe, fora do catálogo fixo (modules.py) e das releases públicas.

Mantém seu próprio registro (externos.json) e reaproveita o agent_manager para
rodar o agente. A extração é protegida contra zip-slip: se algum membro do zip
tentar escapar da pasta de destino, nada é extraído.
"""
from __future__ import annotations

import io
import json
import re
import shutil
import uuid
import zipfile
from pathlib import Path
from typing import Dict, List

import agent_manager as am
import modules
import paths

FOLDER = paths.DATA / "modulos"
REGISTRO = paths.DATA / "externos.json"
MANIFESTO = "modulo.json"
_ID = re.compile(r"^[a-z0-9-]+$")


def _ler_registro() -> Dict[str, dict]:
    try:
        return json.loads(REGISTRO.read_text("utf-8"))
    except (OSError, ValueError):
        return {}


def _gravar_registro(reg: Dict[str, dict]) -> None:
    REGISTRO.parent.mkdir(parents=True, exist_ok=True)
    REGISTRO.write_text(json.dumps(reg, ensure_ascii=False, indent=2), "utf-8")


def listar() -> List[dict]:
    return list(_ler_registro().values())


def _membros(z: zipfile.ZipFile) -> List[str]:
    return [i.filename for i in z.infolist() if not i.is_dir()]


def ler_manifesto(dados_zip: bytes) -> dict:
    try:
        z = zipfile.ZipFile(io.BytesIO(dados_zip))
    except zipfile.BadZipFile:
        raise am.Invalid("O arquivo não é um .zip válido.") from None
    with z:
        nomes = _membros(z)
        if MANIFESTO not in nomes:
            raise am.Invalid("O zip não tem um modulo.json na raiz.")
        try:
            dados = json.loads(z.read(MANIFESTO).decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            raise am.Invalid("O modulo.json não é um JSON válido.") from None
    mid = str(dados.get("id") or "")
    nome = str(dados.get("nome") or "").strip()
    script = str(dados.get("script") or "")
    if not _ID.match(mid):
        raise am.Invalid("O 'id' do módulo deve ter só letras minúsculas, números e hífen.")
    if not nome:
        raise am.Invalid("O módulo precisa de um 'nome'.")
    if not script.endswith(".py"):
        raise am.Invalid("O 'script' do módulo precisa ser um arquivo .py.")
    if script not in nomes:
        raise am.Invalid(f"O script '{script}' não está dentro do zip.")
    return {"id": mid, "nome": nome, "script": script,
            "versao": str(dados.get("versao") or ""), "rota": str(dados.get("rota") or "")}


def _dentro(base: Path, nome: str) -> bool:
    """True se `nome`, extraído em `base`, fica dentro de `base` (sem zip-slip)."""
    alvo = (base / nome).resolve()
    return base == alvo or base in alvo.parents


def instalar_zip(caminho_zip: str) -> dict:
    try:
        dados = Path(caminho_zip).read_bytes()
    except OSError as e:
        raise am.Invalid(f"Não deu para ler o arquivo: {e.strerror or e}.") from None
    manifesto = ler_manifesto(dados)
    mid = manifesto["id"]
    if mid in modules.CATALOG:
        raise am.Conflict(f"Já existe um módulo '{mid}' no catálogo do painel.")
    if mid in _ler_registro():
        raise am.Conflict(f"O módulo '{mid}' já está instalado.")

    destino = (FOLDER / mid).resolve()
    with zipfile.ZipFile(io.BytesIO(dados)) as z:
        nomes = _membros(z)
        for nome in nomes:
            if nome.startswith("/") or ".." in Path(nome).parts or not _dentro(destino, nome):
                raise am.Invalid("O zip tem um caminho inseguro e foi recusado. Nada foi instalado.")
        destino.mkdir(parents=True, exist_ok=True)
        for nome in nomes:
            z.extract(nome, destino)

    agent_id = uuid.uuid4().hex[:8]
    am.create_agent(agent_id, name=manifesto["nome"], folder=str(destino),
                    script=manifesto["script"], start_with_panel=False)
    registro = _ler_registro()
    registro[mid] = {"id": mid, "nome": manifesto["nome"], "versao": manifesto["versao"],
                     "rota": manifesto["rota"], "agent_id": agent_id, "pasta": str(destino)}
    _gravar_registro(registro)
    return registro[mid]


def remover(module_id: str) -> None:
    registro = _ler_registro()
    item = registro.get(module_id)
    if not item:
        raise am.NotFound("Esse módulo externo não está instalado.")
    try:
        am.delete_agent(item["agent_id"])
    except am.NotFound:
        pass
    shutil.rmtree(item["pasta"], ignore_errors=True)
    registro.pop(module_id, None)
    _gravar_registro(registro)
