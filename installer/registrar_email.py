"""Cadastra o Email-Agent no painel e liga ele à aba E-mails.

Usado pelo INSTALAR.bat:  python installer\\registrar_email.py "<pasta do Email-Agent>"
Rodar de novo não duplica: se já existe um agente com essa pasta, ele é reaproveitado.
"""
import os
import sys
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "backend"))

import agent_manager as am  # noqa: E402
import email_bridge as eb  # noqa: E402


def _same(a: str, b: str) -> bool:
    return os.path.normcase(os.path.abspath(a)) == os.path.normcase(os.path.abspath(b))


def register(email_dir: Path) -> tuple:
    """Return (agent id, created?)."""
    folder = str(Path(email_dir).resolve())
    if not (Path(folder) / "emailcore" / "view.py").is_file():
        raise am.Invalid(f"Essa pasta não tem o Email-Agent: {folder}")
    existing = next((a for a in am.list_agents() if _same(a["folder"], folder)), None)
    if existing:
        agent_id, created = existing["id"], False
    else:
        agent_id = uuid.uuid4().hex[:8]
        am.create_agent(agent_id, name="Email-agent", folder=folder, script="email_agent.py",
                        start_with_panel=True, advanced_args="--resumo", default_start="avancado")
        created = True
    eb.set_agent(agent_id)
    return agent_id, created


def main() -> int:
    if len(sys.argv) != 2:
        print('Uso: python installer\\registrar_email.py "<pasta do Email-Agent>"')
        return 2
    try:
        agent_id, created = register(Path(sys.argv[1]))
    except am.Invalid as e:
        print(f"[ERRO] {e}")
        return 1
    print(f"Email-agent {'cadastrado' if created else 'já estava cadastrado'} ({agent_id})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
