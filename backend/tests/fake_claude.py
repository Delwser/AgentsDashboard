"""Stands in for `claude -p`: same lines in and out, as recorded from the real one (2.1.330). No internet."""
import json
import os
import sys
import time

SESSION = sys.argv[sys.argv.index("--resume") + 1] if "--resume" in sys.argv else f"sessao-{os.getpid()}"


def out(**e):
    sys.stdout.buffer.write((json.dumps({**e, "session_id": SESSION}, ensure_ascii=False) + "\n").encode("utf-8"))
    sys.stdout.buffer.flush()


def says(text, pause=0.0):
    out(type="stream_event", event={"type": "message_start"})
    for i in range(0, len(text), 7):
        out(type="stream_event", event={"type": "content_block_delta", "delta": {"type": "text_delta", "text": text[i:i + 7]}})
        time.sleep(pause)
    out(type="assistant", message={"content": [{"type": "text", "text": text}]})


def result(text, error=False):
    out(type="result", subtype="success", is_error=error, result=text)


def main():
    if os.environ.get("FAKE_DEAF"):
        time.sleep(60)
    if "--resume" in sys.argv and os.environ.get("FAKE_LOST"):
        result("No conversation found", True)  # and it takes a while to leave, as the real one
        time.sleep(1.5)
        sys.exit(1)
    for line in sys.stdin.buffer:
        text, _, call = json.loads(line.decode("utf-8"))["message"]["content"].partition("\n\n[")
        out(type="system", subtype="init", tools=[])
        if text == "login":
            out(type="assistant", error="authentication_failed", message={"content": [{"type": "text", "text": "x"}]})
            result("Failed to authenticate", True)
        elif text == "limite":
            result("You've hit your limit", True)
        elif text == "trava":
            says("<fala>Vou pensar")
            time.sleep(60)
        elif text == "morre":
            sys.stderr.buffer.write("erro: opção desconhecida\n".encode("utf-8"))
            sys.stderr.buffer.flush()
            sys.exit(3)
        elif text == "quem":
            result(f"<fala>{os.getpid()}</fala>{SESSION}|{'resumed' if '--resume' in sys.argv else 'new'}")
        elif text == "chave":
            result(",".join(k for k in os.environ if k.endswith(("API_KEY", "AUTH_TOKEN"))) or "nenhuma")
        elif text == "duas":
            says("Vou olhar.")
            says("<fala>Olhei.</fala>\nTudo aqui.")
            result("<fala>Olhei.</fala>\nTudo aqui.")
        elif text == "devagar":
            says("<fala>Já sei.</fala>\n" + "detalhe " * 30, 0.03)
            result("<fala>Já sei.</fala>\n" + "detalhe " * 30)
        elif text.startswith("pergunta"):
            says("<fala>Quer que eu reinicie?</fala>", 0.1)
            result("<fala>Quer que eu reinicie?</fala>")
        elif text.startswith("longa"):
            says("<fala>Um.</fala>\nDois. Três.", 0.1)
            result("<fala>Um.</fala>\nDois. Três.")
        else:
            answer = f"<fala>Você disse {text}.</fala>\nAção feita." + (" Ligação." if call else "")
            says(answer)
            result(answer)


if __name__ == "__main__":
    main()
