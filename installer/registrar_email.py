"""Cadastra o Email-Agent no painel e liga ele à aba E-mails.

Usado pelo INSTALAR.bat:  python installer\\registrar_email.py "<pasta do Email-Agent>"
Rodar de novo não duplica: se já existe um agente com essa pasta, ele é reaproveitado.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "backend"))

import agent_manager as am  # noqa: E402
from email_setup import register  # noqa: E402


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
