"""Modules: functions the person installs only if they want them, in the Módulos page.

Each one is downloaded from our releases, plus a page that already comes with the dashboard and stays hidden
until the module is there. Most are agents; one without a script is only a folder with files. The catalogue is part of the program and fixes the address,
size and fingerprint of every file, so a new version of a module arrives with a new version of the dashboard.
"""
from __future__ import annotations

import hashlib
import io
import json
import os
import shutil
import threading
import time
import uuid
import zipfile
from pathlib import Path, PurePosixPath
from typing import Callable, Dict, List, NamedTuple, Optional, Tuple

import agent_manager as am
import net
import paths
import updates

FOLDER = paths.DATA / "modulos"
MANIFEST = "modulo.json"  # version and files put there, to know what to take away later
WAITS = (2, 5, 10)
WHY = {**updates.WHY, "other": "O download parou. Confira a internet e tente de novo."}


class Module(NamedTuple):
    id: str
    name: str
    about: str
    route: str                 # its page
    version: str
    release: str               # version of the dashboard whose release has the file
    size: int
    sha: str
    marker: str                # file that tells a folder is this module
    script: str                # "" = not an agent
    personal: Tuple[str, ...]  # never replaced nor deleted

    @property
    def file(self) -> str:
        return f"modulo-{self.id}-{self.version}.zip"


CATALOG: Dict[str, Module] = {m.id: m for m in (
    Module("financas", "Finanças",
           "Acompanha o preço dos ativos da B3 que você escolher: quanto cada um subiu ou caiu hoje e em 30 dias. "
           "Com as suas cotas, mostra também quanto você tem e os proventos aproximados. "
           "Só mostra números, não recomenda comprar nem vender.",
           "#/financas", "1.1.0", "2.7.0", 30549,
           "dd9fb1c349b5c83cbc5891e0d2c5edf0c501a5e358026ee5b43d7e0a2676cc7a", "financecore/view.py", "finance_agent.py", ("ativos.json", "dados")),
    Module("conversa", "Conversa",
           "Converse com uma IA por texto ou voz, dentro do painel. Usa a ferramenta que você já tem no PC, com a sua "
           "própria conta. O que você escreve, e o que ela consulta, vai para a empresa dela.",
           "#/conversa", "1.0.0", "2.7.0", 8960,
           "9f04f474770c153a5b6b2852b333ff7d345fc0cf06e2166c78fa27b509be463f", "painel_mcp.py", "", ()),
)}

_lock = threading.RLock()
_jobs: Dict[str, "_Job"] = {}
changed: List[Callable[[], None]] = []  # who keeps something from a module's folder in memory


class _Problem(Exception):
    """A message for the person."""


# ─── What is installed ────────────────────────────────────────────────────────

def agent_with(marker: str) -> Optional[Tuple[str, str]]:
    """(id, folder) of the first agent on the list whose folder has this file."""
    with am._lock:
        agents = am._load()
    for agent_id, a in agents.items():
        folder = str(a.get("folder") or "")
        if folder and os.path.isfile(os.path.join(folder, marker)):
            return agent_id, folder
    return None


def _own(folder: str, m: Module) -> bool:
    try:
        return os.path.samefile(folder, FOLDER / m.id)  # the same folder may have two paths
    except OSError:
        return False


def _manifest(m: Module) -> Dict:
    try:
        data = json.loads((FOLDER / m.id / MANIFEST).read_text("utf-8"))
        return {"version": str(data["version"]), "files": [str(f) for f in data["files"]]}
    except (OSError, ValueError, KeyError, TypeError):
        return {"version": "", "files": []}


def folder(module_id: str) -> Optional[Path]:
    """Of a module that is not an agent, once it is whole."""
    m = CATALOG[module_id]
    return FOLDER / m.id if (FOLDER / m.id / m.marker).is_file() and _manifest(m)["version"] else None


def _agent(m: Module) -> Optional[Tuple[str, str]]:
    return agent_with(m.marker) if m.script else None


def _look(m: Module) -> Dict:
    found, job = _agent(m), _jobs.get(m.id)
    installed = bool(found if m.script else folder(m.id))
    own = installed and (not m.script or _own(found[1], m))
    out = {"id": m.id, "name": m.name, "about": m.about, "route": m.route, "version": m.version, "size": m.size,
           "state": "ready" if installed else "missing", "step": "", "percent": None, "error": None,
           "agent_id": found and found[0], "installed": installed, "own": own, "update": own and _manifest(m)["version"] != m.version}
    if job and job.running:
        return {**out, "state": "downloading", "step": job.step, "percent": job.percent}
    if job and job.error:
        return {**out, "state": "error", "error": job.error}
    return out


def look() -> List[Dict]:
    return [_look(m) for m in CATALOG.values()]


def hidden_pages() -> set:
    return {m.route for m in CATALOG.values() if not (_agent(m) if m.script else folder(m.id))}


def _get(module_id: str) -> Module:
    if module_id not in CATALOG:
        raise am.NotFound("Esse módulo não existe.")
    return CATALOG[module_id]


# ─── Install, update and remove ───────────────────────────────────────────────

def _address(m: Module) -> str:
    return f"{updates.source().pages}releases/download/v{m.release}/{m.file}"


def install(module_id: str) -> None:
    """Also updates. Runs by itself; look() tells how it is going."""
    m = _get(module_id)
    with _lock:
        if m.id in _jobs and _jobs[m.id].running:
            return
        found = _agent(m)
        if found and not _own(found[1], m):
            raise am.Conflict(f"O módulo {m.name} já está instalado, com um agente que você cadastrou.")
        _jobs[m.id] = _Job(m)


def remove(module_id: str) -> None:
    """Takes the agent off the list and deletes the module, but not what belongs to the person."""
    m = _get(module_id)
    with _lock:
        if m.id in _jobs and _jobs[m.id].running:
            raise am.Conflict("Espere a instalação terminar.")
        _jobs.pop(m.id, None)
        found = _agent(m)
        if found:
            am.delete_agent(found[0])
        if not found or _own(found[1], m):
            _delete(m, _manifest(m)["files"])
            (FOLDER / m.id / MANIFEST).unlink(missing_ok=True)
            _tidy(FOLDER / m.id)
        _tell()


def _tell() -> None:
    for fn in changed:
        fn()


def _personal(m: Module, name: str) -> bool:
    return PurePosixPath(name).parts[0] in m.personal


def _delete(m: Module, files: List[str]) -> None:
    root = (FOLDER / m.id).resolve()
    for name in files:
        target = (root / name).resolve()
        if root in target.parents and not _personal(m, name):
            target.unlink(missing_ok=True)


def _tidy(folder: Path) -> None:
    """Removes Python's leftovers and the folders that became empty."""
    for cache in list(folder.rglob("__pycache__")):
        shutil.rmtree(cache, ignore_errors=True)
    for d in sorted((p for p in folder.rglob("*") if p.is_dir()), reverse=True):
        if not any(d.iterdir()):
            d.rmdir()
    if folder.is_dir() and not any(folder.iterdir()):
        folder.rmdir()


class _Job:
    def __init__(self, m: Module):
        self.running, self.step, self.percent, self.error = True, "Baixando", None, None
        threading.Thread(target=self._work, args=(m,), daemon=True, name=f"module-{m.id}").start()

    def _work(self, m: Module) -> None:
        try:
            data = self._download(m)
            self.step, self.percent = "Instalando", None
            self._apply(m, data)
        except _Problem as e:
            self.error = str(e)
        except (am.Invalid, am.Conflict) as e:
            self.error = str(e)
        except OSError as e:
            print(f"[modulos] {m.id}: {e}", flush=True)
            # a file has a name; a connection does not
            self.error = f"Não deu para gravar o módulo neste PC ({e.strerror})." if e.filename else WHY[net.reason(e)]
        except Exception as e:  # noqa: BLE001 - shown on screen
            print(f"[modulos] {m.id}: {type(e).__name__}: {e}", flush=True)
            self.error = "A instalação não deu certo. Tente de novo."
        finally:
            self.running = False

    def _download(self, m: Module) -> bytes:
        waits = list(WAITS)
        while True:
            try:
                data = self._receive(m)
                break
            except OSError as e:  # URLError is one too
                why = net.reason(e)
                print(f"[modulos] download de {m.file}: {why}: {type(e).__name__}: {e}", flush=True)
                if why in ("certificate", "blocked") or not waits:
                    raise _Problem(WHY[why]) from None
                self.step, self.percent = "A conexão falhou. Tentando de novo", None
                time.sleep(waits.pop(0))
        if len(data) != m.size or hashlib.sha256(data).hexdigest() != m.sha:
            raise _Problem("O arquivo chegou diferente do esperado e foi descartado. Nada foi instalado. Tente de novo.")
        return data

    def _receive(self, m: Module) -> bytes:
        out = io.BytesIO()
        with net.urlopen(_address(m), timeout=30) as r:
            self.step = "Baixando"
            while (block := r.read(1 << 16)) and out.tell() <= m.size:
                out.write(block)
                self.percent = min(100, 100 * out.tell() // m.size)
        return out.getvalue()

    def _apply(self, m: Module, data: bytes) -> None:
        with _lock:
            found, target, old = _agent(m), FOLDER / m.id, _manifest(m)["files"]
            was_running = bool(found) and am.get_agent(found[0])["status"] == "running"
            if was_running:
                am.stop_agent(found[0])
            with zipfile.ZipFile(io.BytesIO(data)) as z:
                names = [i.filename for i in z.infolist() if not i.is_dir()]
                target.mkdir(parents=True, exist_ok=True)
                (target / MANIFEST).write_text(json.dumps({"version": "", "files": sorted({*old, *names})}), "utf-8")
                for name in names:
                    if not (_personal(m, name) and (target / name).exists()):
                        z.extract(name, target)
            _delete(m, [n for n in old if n not in names])
            _tidy(target)
            (target / MANIFEST).write_text(json.dumps({"version": m.version, "files": names}), "utf-8")
            _tell()
            if not m.script:
                return
            if found:
                agent_id = found[0]
            else:
                agent_id = uuid.uuid4().hex[:8]
                am.create_agent(agent_id, name=m.name, folder=str(target), script=m.script, start_with_panel=True)
            if was_running or not found:
                am.start_agent(agent_id)
