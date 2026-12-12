"""Leitura diária: últimos e-mails de cada conta → notas da IA local → dados/AAAA-MM-DD.json.

Uso:
  python email_agent.py                         leitura automática (uma vez por dia)
  python email_agent.py --forcar                lê de novo agora (botão Atualizar)
  python email_agent.py --reavaliar todas       refaz as notas sem ler o Gmail
  python email_agent.py --reavaliar sem-nota    dá nota só a quem ainda não tem
  python email_agent.py --resumo                no fim, mostra os destaques e o resumo da IA
                                                (só e-mails não lidos e ainda não reportados)
"""
from __future__ import annotations

import argparse
import sys
import time
from datetime import datetime
from pathlib import Path

from emailcore import credentials, filters, store
from emailcore.config import BASE, load_accounts, load_filters, load_profile, load_settings
from emailcore.imap_reader import LoginError, fetch_latest
from emailcore.llm import Ollama, OllamaUnavailable

FIRST_RETRY_S = 5


def _say(text: str) -> None:
    print(text, flush=True)


def set_low_priority() -> None:
    try:
        import psutil
        p = psutil.Process()
        p.nice(psutil.BELOW_NORMAL_PRIORITY_CLASS if hasattr(psutil, "BELOW_NORMAL_PRIORITY_CLASS") else 10)
    except Exception:
        pass


def _fetch_with_retry(fetch, email: str, password: str, n: int, max_wait: float, sleep) -> list[dict]:
    """Network errors are retried (5, 10, 20… s) while the total wait stays within max_wait."""
    delay, waited = FIRST_RETRY_S, 0
    while True:
        try:
            return fetch(email, password, n=n)
        except LoginError:
            raise
        except OSError:
            if waited + delay > max_wait:
                raise
            _say(f"  sem conexão; nova tentativa em {delay}s")
            sleep(delay)
            waited += delay
            delay *= 2


def _score_all(mails: list[dict], llm, profile: str, rules: list[dict]) -> int:
    scored = 0
    for m in mails:
        if m.get("lido") or filters.classify(m, rules) == "bloqueio":
            continue
        try:
            result = llm.score(m, profile)
        except OllamaUnavailable:
            raise
        except Exception as e:  # odd reply for one e-mail: leave it unscored, keep going
            _say(f"  aviso: a IA falhou em um e-mail ({e.__class__.__name__}); ficou sem nota")
            result = None
        m["nota"] = result["nota"] if result else None
        m["etiqueta"] = result["etiqueta"] if result else None
        scored += 1
    return scored


def _report(day: dict, *, base: Path, now, llm, settings: dict) -> None:
    """--resumo: the priority list with one AI sentence per e-mail, printed to the output.

    A failure here never changes the exit code: the reading itself already succeeded.
    """
    import resumo  # the same code as the dashboard's "Resumo" button

    out = sys.stdout
    if resumo.news_view(day, "todas", base)[1] and not llm.wait(settings["espera_max_s"]):
        _say(resumo.OLLAMA_DOWN + " O resumo fica para depois (botão Resumo no painel).")
        return
    if resumo.write_summary(day, "todas", base=base, now=now, llm=llm, out=out, header=True) == 3:
        _say("\n" + resumo.OLLAMA_DOWN + " O resumo fica para depois (botão Resumo no painel).")


def _reevaluate(mode: str, *, base: Path, now, llm, settings: dict) -> int:
    today = now().date()
    day = store.load_day(today, base) or store.latest_day(base)
    if day is None:
        _say("Nenhuma leitura disponível para reavaliar. Use Atualizar primeiro.")
        return 1
    if not llm.wait(settings["espera_max_s"]):
        _say("A IA local (Ollama) não está respondendo; nada foi reavaliado.")
        return 1
    rules = load_filters(base)["regras"]
    targets = [m for m in day["emails"]
               if not m.get("lido") and (mode == "todas" or m.get("nota") is None)]
    _say(f"Reavaliando {len(targets)} e-mail(s)…")
    try:
        _score_all(targets, llm, load_profile(base), rules)
    except OllamaUnavailable:
        _say("A IA local (Ollama) parou de responder; notas parciais salvas.")
    day["ia"] = True
    store.save_day(day, base)
    _say("Pronto.")
    return 0


def run(argv: list[str], *, base: Path = BASE, now=datetime.now, fetch=fetch_latest,
        get_password=credentials.get_password, llm=None, sleep=time.sleep) -> int:
    parser = argparse.ArgumentParser(description="Leitura diária de e-mails")
    parser.add_argument("--forcar", action="store_true", help="lê de novo mesmo que já tenha lido hoje")
    parser.add_argument("--reavaliar", choices=["todas", "sem-nota"], help="refaz notas sem ler o Gmail")
    parser.add_argument("--resumo", action="store_true",
                        help="no fim, mostra os destaques e o resumo da IA dos e-mails novos")
    args = parser.parse_args(argv)

    set_low_priority()
    settings = load_settings(base)
    if llm is None:
        llm = Ollama(settings["ollama_url"], settings["modelo"])

    if args.reavaliar:
        return _reevaluate(args.reavaliar, base=base, now=now, llm=llm, settings=settings)

    start = now()
    today = start.date()
    previous = store.load_day(today, base)
    if not args.forcar and store.day_was_read(previous):
        _say("Já lido hoje. Use Atualizar no painel para ler de novo.")
        if args.resumo:
            _report(previous, base=base, now=now, llm=llm, settings=settings)
        return 0

    accounts = load_accounts(base)
    if not accounts:
        _say("Nenhuma conta cadastrada. Rode: venv\\Scripts\\python configurar.py")
        return 1

    day = store.new_day(today, start)
    if previous:
        day["resumos"] = previous.get("resumos", {})
    previous_mails = previous.get("emails", []) if previous else []

    for acc in accounts:
        _say(f"Conta {acc.apelido}: lendo…")
        status = {"apelido": acc.apelido, "email": acc.email, "cor": acc.cor, "status": "ok", "erro": None, "total": 0}
        try:
            try:
                password = get_password(acc.email)
            except Exception:
                raise LoginError("Não foi possível ler a senha no Cofre do Windows") from None
            if not password:
                raise LoginError("Senha não encontrada — rode configurar.py")
            items = _fetch_with_retry(fetch, acc.email, password, settings["max_emails"],
                                      settings["espera_max_s"], sleep)
        except LoginError as e:
            status.update(status="erro", erro=str(e))
        except OSError:
            status.update(status="erro", erro="Sem conexão com o Gmail")
        except Exception as e:  # never let one account take the others down
            status.update(status="erro", erro=f"Erro inesperado ({e.__class__.__name__})")
        else:
            for it in items:
                it.update(id=f"{acc.apelido}:{it['uid']}", conta=acc.apelido, nota=None, etiqueta=None)
            day["emails"].extend(items)
            status["total"] = len(items)
        if status["status"] == "erro":
            kept = [m for m in previous_mails if m.get("conta") == acc.apelido]
            day["emails"].extend(kept)
            _say(f"Conta {acc.apelido}: {status['erro']}")
        else:
            _say(f"Conta {acc.apelido}: {status['total']} e-mail(s)")
        day["contas"].append(status)

    rules = load_filters(base)["regras"]
    known = store.known_scores(base)
    pending = []
    for m in day["emails"]:
        if m.get("nota") is not None:
            continue
        old = known.get(m.get("message_id"))
        if old:
            m.update(nota=old["nota"], etiqueta=old["etiqueta"])
        elif not m.get("lido") and filters.classify(m, rules) != "bloqueio":
            pending.append(m)

    _say("Aguardando a IA local…" if pending else "Nenhum e-mail novo para a IA.")
    if not pending or llm.wait(settings["espera_max_s"]):
        day["ia"] = True
        _say(f"IA avaliando {len(pending)} e-mail(s) novo(s)…")
        try:
            _score_all(pending, llm, load_profile(base), rules)
        except OllamaUnavailable:
            day["ia"] = False
            _say("A IA local parou de responder; e-mails salvos sem nota.")
    else:
        _say("A IA local (Ollama) não respondeu; e-mails salvos sem nota.")

    day["fim"] = now().isoformat(timespec="seconds")
    store.save_day(day, base)
    removed = store.purge_old(today, settings["dias_retencao"], base)
    if removed:
        _say(f"Apagado(s) {len(removed)} arquivo(s) com mais de {settings['dias_retencao']} dias.")
    ok = store.day_was_read(day)
    _say("Leitura concluída." if ok else "Nenhuma conta pôde ser lida.")
    if ok and args.resumo:
        _report(day, base=base, now=now, llm=llm, settings=settings)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(run(sys.argv[1:]))
