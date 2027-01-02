import asyncio
import json
import threading
import uuid
import webbrowser
from contextlib import asynccontextmanager
from datetime import datetime
from typing import Set

import uvicorn
from fastapi import APIRouter, Depends, FastAPI, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles

import agent_libs
import agent_manager as am
import commands as cmds
import email_bridge as eb
import email_ai
import email_setup
import chat
import chat_config
import chat_provider
import computer
import finance_bridge as fb
import gcal_sync
import import_data
import modules
import externos
import office
import paths
import program
import reminders
import tasks as tk
import terminal as term
import update_install
import updates
import voice
import voice_commands
import voice_config
import voice_models
from models import (AgentAction, AgentCreate, AgentUpdate, AppQuit, AppSettings, AppShow, BulkAction, CommandCreate,
                    CommandUpdate, EmailAccount, EmailConfig, EmailLimit, EmailProfile, EmailRescore,
                    ChatAnswer, ChatAsk, ChatCheck, ChatConfig, ChatLogin, ChatOrder, ChatSend, EmailRule, EmailSummary, ExternalModuleInstall, FinanceAsset, FinanceQuantity, GcalToggle, ImportFolder, LibsInstall, OfficeLook, TaskCreate, TaskSnooze,
                    TaskUpdate, TerminalCreate, TerminalUpdate, VoiceAgentSettings, VoiceListen,
                    VoiceRoutines, VoiceSettings)
from version import VERSION

HOST = "127.0.0.1"  # local only: this API starts processes on this machine
PORT = 51555
FRONTEND_DIR = paths.ROOT / "frontend"
ALLOWED_ORIGINS = {f"http://localhost:{PORT}", f"http://127.0.0.1:{PORT}"}


# ─── WebSocket connection manager ────────────────────────────────────────────

class ConnectionManager:
    def __init__(self):
        self.active: Set[WebSocket] = set()

    async def connect(self, ws: WebSocket):
        await ws.accept()
        self.active.add(ws)

    def disconnect(self, ws: WebSocket):
        self.active.discard(ws)

    async def broadcast(self, data: dict):
        dead = set()
        for ws in list(self.active):
            try:
                await ws.send_json(data)
            except Exception:
                dead.add(ws)
        self.active -= dead


manager = ConnectionManager()
voice_service = voice.VoiceService()
chat_service = chat.ChatService(
    speak=lambda text: voice_service.speak(text),
    hear=voice_service.hear_call, hang=voice_service.end_call,
    obey=voice_service.order, more=voice_service.hear_answer,
    bridge=lambda: (f := modules.folder("conversa")) and str(f / modules.CATALOG["conversa"].marker),
    url=f"http://127.0.0.1:{PORT}")


voice_service.link(chat_service.asked, chat_service.stop, lambda: bool(modules.folder("conversa")))


def chat_module_changed():
    if not modules.folder("conversa"):
        chat_service.new()


modules.changed.append(chat_module_changed)


async def broadcast_agents():
    agents = await asyncio.to_thread(am.list_agents)
    await manager.broadcast({"type": "agents_update", "agents": agents})


async def status_broadcaster():
    """Push agent status (and CPU/memory) to every open dashboard every 2 s."""
    while True:
        await asyncio.sleep(2)
        if manager.active:
            try:
                await broadcast_agents()
            except Exception as e:  # keep the loop alive no matter what
                print(f"[broadcaster] {e}")


def end_hidden_call():
    """No page shows that the microphone is open."""
    if not manager.active:
        chat_service.hang_up()


async def voice_ticker():
    """Routines with a time, and agents that failed, told by the voice assistant."""
    while True:
        await asyncio.sleep(10)
        try:
            await asyncio.to_thread(voice_service.tick, datetime.now())
        except Exception as e:  # keep the loop alive no matter what
            print(f"[voz] {e}")
        try:
            await asyncio.to_thread(end_hidden_call)
            await asyncio.to_thread(chat_service.tick)
        except Exception as e:  # nor may the conversation end the routines
            print(f"[conversa] {type(e).__name__}")


@asynccontextmanager
async def lifespan(_app: FastAPI):
    term.set_loop(asyncio.get_running_loop())
    task = asyncio.create_task(status_broadcaster())
    rem_task = asyncio.create_task(reminders.reminder_loop())  # Windows notifications for tasks
    gcal_task = asyncio.create_task(gcal_sync.sync_loop())  # tasks → Google Calendar
    if paths.PROGRAM:
        try:
            await asyncio.to_thread(email_setup.seed, paths.ROOT / "email-agent")
        except Exception as e:  # noqa: BLE001 - without e-mail the rest still opens
            print(f"[emails] agente embutido não preparado: {e!r}")
    started = await asyncio.to_thread(am.autostart_agents)  # "Iniciar junto com o painel"
    if started:
        print(f"[autostart] iniciados: {', '.join(started)}")
    loop = asyncio.get_running_loop()

    def from_thread(coro):  # the voice service works in its own threads
        asyncio.run_coroutine_threadsafe(coro, loop)

    def show_voice(snap):
        from_thread(manager.broadcast({"type": "voice", **snap}))
        program.voice_changed(snap)

    await asyncio.to_thread(voice_service.start,
                            show_voice,
                            lambda: from_thread(broadcast_agents()))

    def navigate(route):
        """"Mudar para tarefas": in the program's window, or in the pages open in the browser."""
        if paths.PROGRAM:
            program.show(route)
        elif manager.active:
            from_thread(manager.broadcast({"type": "navigate", "route": route}))
        else:
            webbrowser.open(f"{reminders.PANEL_URL}/{route}")

    chat_service.show = lambda snap: from_thread(manager.broadcast({"type": "chat", **snap}))
    voice_service.actions.navigate = navigate
    voice_service.actions.tasks_changed = lambda: from_thread(manager.broadcast({"type": "tasks"}))
    reminders.spoken = voice_service.reminder
    voice_task = asyncio.create_task(voice_ticker())
    closing = threading.Event()
    if paths.PROGRAM:
        await asyncio.to_thread(update_install.resume)
        threading.Thread(target=updates.check_forever, args=(closing.wait,), daemon=True).start()
    yield
    closing.set()
    await asyncio.to_thread(chat_service.close)
    await asyncio.to_thread(voice_service.stop)
    task.cancel()
    voice_task.cancel()
    rem_task.cancel()
    gcal_task.cancel()
    await asyncio.to_thread(agent_libs.stop_all)
    term.close_all()  # don't leave shells running after the dashboard exits


app = FastAPI(title="AgentsDashboard", version=VERSION, lifespan=lifespan)

# Blocks DNS-rebinding: a web page can't reach the API through another hostname.
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1"])


@app.middleware("http")
async def same_site_writes_only(request: Request, call_next):
    """Blocks cross-site requests that change something (CSRF): another web page
    must not be able to POST here, e.g. to wipe the Google calendar. Reads stay
    open (the Chrome extension polls /api/status)."""
    if request.url.path.startswith("/api/") and request.method not in ("GET", "HEAD", "OPTIONS"):
        origin = request.headers.get("origin")
        cross = request.headers.get("sec-fetch-site") == "cross-site"
        if cross or (origin and origin not in ALLOWED_ORIGINS):
            return JSONResponse({"detail": "Pedido de outro site recusado."}, status_code=403)
    return await call_next(request)


@app.middleware("http")
async def no_cache_static(request: Request, call_next):
    response = await call_next(request)
    if request.url.path.startswith("/static/") or request.url.path == "/":
        response.headers["Cache-Control"] = "no-cache"  # always pick up new JS/CSS
    return response


@app.exception_handler(RequestValidationError)
async def _bad_request(_r, e):
    # FastAPI's own answer repeats what was sent, and that may be a password.
    return JSONResponse({"detail": [{k: d[k] for k in ("type", "loc", "msg")} for d in e.errors()]}, status_code=422)


@app.exception_handler(am.NotFound)
async def _not_found(_r, e):
    return JSONResponse({"detail": str(e)}, status_code=404)


@app.exception_handler(am.Invalid)
async def _invalid(_r, e):
    return JSONResponse({"detail": str(e)}, status_code=400)


@app.exception_handler(term.TerminalError)
async def _terminal_error(_r, e):
    return JSONResponse({"detail": str(e)}, status_code=400)


@app.exception_handler(cmds.NotFound)
async def _command_not_found(_r, e):
    return JSONResponse({"detail": str(e)}, status_code=404)


@app.exception_handler(tk.NotFound)
async def _task_not_found(_r, e):
    return JSONResponse({"detail": str(e)}, status_code=404)


@app.exception_handler(tk.Invalid)
async def _task_invalid(_r, e):
    return JSONResponse({"detail": str(e)}, status_code=400)


@app.exception_handler(gcal_sync.Invalid)
async def _gcal_invalid(_r, e):
    return JSONResponse({"detail": str(e)}, status_code=400)


@app.exception_handler(gcal_sync.Offline)
async def _gcal_offline(_r, _e):
    return JSONResponse({"detail": "Sem conexão com o Google. Tente de novo em instantes."}, status_code=503)


@app.exception_handler(gcal_sync.Reauth)
async def _gcal_reauth(_r, _e):
    return JSONResponse({"detail": "Reconecte a conta Google."}, status_code=409)


@app.exception_handler(voice_config.Invalid)
async def _voice_invalid(_r, e):
    return JSONResponse({"detail": str(e)}, status_code=400)


@app.exception_handler(voice.Unavailable)
async def _voice_unavailable(_r, e):
    return JSONResponse({"detail": str(e)}, status_code=409)


@app.exception_handler(chat_config.Invalid)
async def _chat_invalid(_r, e):
    return JSONResponse({"detail": str(e)}, status_code=400)


@app.exception_handler(chat_provider.Problem)
async def _chat_problem(_r, e):
    return JSONResponse({"detail": str(e)}, status_code=409)


@app.exception_handler(chat.Refused)
async def _chat_refused(_r, _e):
    return JSONResponse({"detail": "Pedido recusado."}, status_code=403)


@app.exception_handler(am.Conflict)
async def _conflict(_r, e):
    return JSONResponse({"detail": str(e)}, status_code=409)


@app.exception_handler(eb.NotConfigured)
async def _email_not_configured(_r, _e):
    return JSONResponse({"detail": "Escolha qual agente é o agente de e-mail."}, status_code=409)


@app.exception_handler(fb.NotConfigured)
async def _finance_not_configured(_r, _e):
    return JSONResponse({"detail": "Instale o módulo Finanças, na aba Módulos."}, status_code=409)


@app.exception_handler(fb.Unavailable)
async def _finance_unavailable(_r, e):
    return JSONResponse({"detail": str(e)}, status_code=503)


app.mount("/static", StaticFiles(directory=FRONTEND_DIR / "static"), name="static")


# ─── REST API ─────────────────────────────────────────────────────────────────

@app.get("/api/agents")
def api_list_agents():
    return am.list_agents()


@app.post("/api/agents", status_code=201)
async def api_create_agent(body: AgentCreate):
    agent = await asyncio.to_thread(
        am.create_agent, uuid.uuid4().hex[:8], **body.model_dump()
    )
    await asyncio.to_thread(voice_service.refresh)
    await broadcast_agents()
    return agent


@app.get("/api/agents/{agent_id}")
def api_get_agent(agent_id: str):
    return am.get_agent(agent_id)


@app.patch("/api/agents/{agent_id}")
async def api_update_agent(agent_id: str, body: AgentUpdate):
    agent = await asyncio.to_thread(
        am.update_agent, agent_id, **body.model_dump(exclude_unset=True)
    )
    await asyncio.to_thread(voice_service.refresh)
    await broadcast_agents()
    return agent


@app.delete("/api/agents/{agent_id}", status_code=204)
async def api_delete_agent(agent_id: str):
    await asyncio.to_thread(am.delete_agent, agent_id)
    await asyncio.to_thread(office.remove, agent_id)
    await asyncio.to_thread(voice_config.remove_agent, agent_id)
    await asyncio.to_thread(voice_service.refresh)
    await broadcast_agents()


@app.post("/api/agents/{agent_id}/action")
async def api_agent_action(agent_id: str, body: AgentAction):
    fn = {"start": am.start_agent, "stop": am.stop_agent, "restart": am.restart_agent,
          "start_advanced": lambda aid: am.start_agent(aid, mode="avancado")}[body.action]
    result = await asyncio.to_thread(fn, agent_id)
    await broadcast_agents()
    return result


@app.post("/api/agents/bulk")
async def api_bulk_action(body: BulkAction):
    """Start every stopped agent, or stop every running one."""
    agents = await asyncio.to_thread(am.list_agents)
    done, errors = 0, []
    for a in agents:
        running = a["status"] == "running"
        if (body.action == "start") == running:
            continue
        try:
            fn = am.start_default if body.action == "start" else am.stop_agent
            await asyncio.to_thread(fn, a["id"])
            done += 1
        except Exception as e:
            errors.append({"id": a["id"], "name": a["name"], "error": str(e)})
    await broadcast_agents()
    return {"done": done, "errors": errors}


@app.get("/api/agents/{agent_id}/logs")
def api_agent_logs(agent_id: str, offset: int = 0):
    return am.get_logs(agent_id, offset)


@app.get("/api/agents/{agent_id}/logs/download")
def api_agent_logs_download(agent_id: str):
    agent = am.get_agent(agent_id)
    path = am.log_path(agent_id)
    if not path.exists():
        raise HTTPException(404, "Este agente ainda não tem log")
    safe = "".join(c if c.isalnum() or c in "-_" else "_" for c in agent["name"]) or agent_id
    return FileResponse(path, media_type="text/plain; charset=utf-8", filename=f"{safe}.log")


@app.get("/api/office")
def api_office():
    return {"looks": office.list_looks()}


@app.put("/api/office/{agent_id}")
def api_office_set_look(agent_id: str, body: OfficeLook):
    am.get_agent(agent_id)  # 404 for an unknown agent
    return office.set_look(agent_id, body.model_dump())


# ─── Voice ───────────────────────────────────────────────────────────────────

@app.get("/api/voice")
def api_voice():
    return voice_service.snapshot()


@app.put("/api/voice")
def api_voice_set(body: VoiceSettings):
    voice_config.update(**body.model_dump(exclude_none=True))
    voice_service.refresh()
    return voice_service.snapshot()


@app.get("/api/voice/commands")
def api_voice_commands():
    """What can be said, and what a routine can do."""
    hidden = modules.hidden_pages()
    return {"commands": [{"id": c.id, "group": c.group, "title": c.title, "examples": c.examples, "step": c.step}
                         for c in voice_commands.COMMANDS],
            "pages": {route: title for route, title in voice_commands.PAGE_TITLES.items() if route not in hidden}}


@app.put("/api/voice/routines")
def api_voice_set_routines(body: VoiceRoutines):
    voice_service.set_routines(body.routines)
    return voice_service.snapshot()


@app.put("/api/voice/agents/{agent_id}")
def api_voice_set_agent(agent_id: str, body: VoiceAgentSettings):
    am.get_agent(agent_id)  # 404 for an unknown agent
    voice_config.set_agent(agent_id, body.nick, body.confirm, {a["id"]: a["name"] for a in am.list_agents()})
    voice_service.refresh()
    return voice_service.snapshot()


@app.post("/api/voice/listen")
def api_voice_listen(body: VoiceListen):
    voice_service.listen(test=body.test)
    return voice_service.snapshot()


@app.post("/api/voice/cancel")
def api_voice_cancel():
    voice_service.cancel()
    return voice_service.snapshot()


@app.post("/api/voice/natural")
def api_voice_natural():
    voice_service.download_natural()
    return voice_service.snapshot()


@app.post("/api/voice/download/{what}")
def api_voice_download(what: str):
    """The precise model, or what the video card needs."""
    if what not in voice_models.PACKS:
        raise HTTPException(404, "Esse download não existe")
    voice_service.download(what)
    return voice_service.snapshot()


@app.post("/api/voice/sample")
def api_voice_sample():
    voice_service.sample()
    return voice_service.snapshot()


@app.get("/api/libs")
def api_libs(folder: str = "", offset: int = 0):
    return agent_libs.state(folder, offset)


@app.post("/api/libs")
def api_libs_install(body: LibsInstall):
    agent_libs.install(body.folder, body.rebuild)
    return agent_libs.state(body.folder)


@app.get("/api/browse")
def api_browse(path: str = ""):
    return am.browse_folder(path)


@app.get("/api/inspect")
def api_inspect(folder: str):
    return am.inspect_folder(folder)


# ─── Status endpoint (used by the Chrome extension) ──────────────────────────

@app.get("/api/status")
def api_status():
    agents = am.list_agents()
    running = sum(1 for a in agents if a["status"] == "running")
    crashed = sum(1 for a in agents if a["status"] == "crashed")
    return {
        "total": len(agents),
        "running": running,
        "crashed": crashed,
        "stopped": len(agents) - running - crashed,
        "agents": [{"id": a["id"], "name": a["name"], "status": a["status"]} for a in agents],
    }


# ─── E-mails (Email-Agent) ───────────────────────────────────────────────────

UNKNOWN_FORMAT = "Formato do arquivo de e-mails desconhecido — atualize o painel ou o agente."


@app.get("/api/email/config")
def api_email_config():
    return {**eb.get_config(), "accounts_ui": email_setup.supported()}


@app.put("/api/email/config")
def api_email_set_config(body: EmailConfig):
    return {**eb.set_agent(body.agent_id), "accounts_ui": email_setup.supported()}


@app.post("/api/email/accounts", status_code=201)
def api_email_add_account(body: EmailAccount):
    email_setup.add_account(body.apelido, body.email, body.cor, body.senha.get_secret_value())
    return {"ok": True}


@app.delete("/api/email/accounts/{apelido:path}", status_code=204)
def api_email_remove_account(apelido: str):
    email_setup.remove_account(apelido)


@app.get("/api/email/ai")
def api_email_ai():
    return email_ai.state()


@app.post("/api/email/ai")
def api_email_ai_install():
    email_ai.install()
    return email_ai.state()


@app.get("/api/email/view")
def api_email_view(conta: str = ""):
    try:
        return eb.get_view(conta or None)
    except ValueError as e:
        if eb.is_unknown_format(e):
            return JSONResponse({"detail": UNKNOWN_FORMAT}, status_code=409)
        raise


@app.get("/api/email/filters")
def api_email_filters():
    return eb.get_filters()


@app.post("/api/email/filters/rules")
def api_email_add_rule(body: EmailRule):
    return eb.add_rule(body.tipo, body.alvo, body.valor, body.conta)


@app.delete("/api/email/filters/rules/{rule_id}", status_code=204)
def api_email_delete_rule(rule_id: str):
    eb.delete_rule(rule_id)


@app.put("/api/email/filters/limit")
def api_email_limit(body: EmailLimit):
    return eb.set_limit(body.limite)


@app.get("/api/email/profile")
def api_email_profile():
    return {"texto": eb.get_profile()}


@app.put("/api/email/profile")
def api_email_save_profile(body: EmailProfile):
    eb.save_profile(body.texto)
    return {"texto": body.texto}


@app.post("/api/email/refresh")
async def api_email_refresh():
    result = await asyncio.to_thread(eb.refresh)
    await broadcast_agents()
    return result


@app.post("/api/email/rescore")
async def api_email_rescore(body: EmailRescore):
    result = await asyncio.to_thread(eb.rescore, body.modo)
    await broadcast_agents()
    return result


@app.post("/api/email/summary")
def api_email_summary(body: EmailSummary):
    eb.check_configured()  # errors must happen before the stream starts
    return StreamingResponse(eb.summary_stream(body.conta), media_type="text/plain; charset=utf-8")


# ─── Modules ─────────────────────────────────────────────────────────────────

@app.get("/api/modules")
def api_modules():
    return modules.look()


@app.get("/api/modules/externos")
def api_external_modules():
    return externos.listar()


@app.post("/api/modules/externos")
async def api_external_module_install(body: ExternalModuleInstall):
    item = await asyncio.to_thread(externos.instalar_zip, body.caminho)
    await asyncio.to_thread(voice_service.refresh)
    await broadcast_agents()
    return item


@app.delete("/api/modules/externos/{module_id}", status_code=204)
async def api_external_module_remove(module_id: str):
    await asyncio.to_thread(externos.remover, module_id)
    await asyncio.to_thread(voice_service.refresh)
    await broadcast_agents()


@app.post("/api/modules/{module_id}", status_code=202)
def api_module_install(module_id: str):
    modules.install(module_id)


@app.delete("/api/modules/{module_id}", status_code=204)
def api_module_remove(module_id: str):
    modules.remove(module_id)


# ─── Finance (Finance-Agent) ─────────────────────────────────────────────────

@app.get("/api/finance")
def api_finance():
    return fb.get_view()


@app.post("/api/finance/assets", status_code=201)
def api_finance_add(body: FinanceAsset):
    return fb.add(body.codigo)


@app.put("/api/finance/assets/{code}")
def api_finance_quantity(code: str, body: FinanceQuantity):
    return fb.set_quantity(code, body.quantidade)


@app.delete("/api/finance/assets/{code}")
def api_finance_remove(code: str):
    return fb.remove(code)


@app.post("/api/finance/refresh")
def api_finance_refresh():
    return fb.refresh()


# ─── Conversa ────────────────────────────────────────────────────────────────

def chat_here(request: Request):
    """Only our own page, and only with the module. Unlike the others, not even reading is open."""
    origin = request.headers.get("origin")
    if request.headers.get("sec-fetch-site") == "cross-site" or (origin and origin not in ALLOWED_ORIGINS):
        raise HTTPException(403, "Pedido de outro site recusado.")
    if not modules.folder("conversa"):
        raise HTTPException(404, "Instale o módulo Conversa.")


chat_routes = APIRouter(prefix="/api/chat", dependencies=[Depends(chat_here)])


@chat_routes.get("")
def api_chat():
    return chat_service.snapshot()


@chat_routes.post("/send")
def api_chat_send(body: ChatSend):
    chat_service.send(body.text)
    return chat_service.snapshot()


@chat_routes.post("/dictate")
def api_chat_dictate():
    voice_service.dictate(chat_service.hear, chat_service.keep)
    return chat_service.snapshot()


@chat_routes.post("/call")
def api_chat_call():
    chat_service.call()
    return chat_service.snapshot()


@chat_routes.post("/interrupt")
def api_chat_interrupt():
    chat_service.interrupt()
    return chat_service.snapshot()


@chat_routes.post("/hang-up")
def api_chat_hang_up():
    chat_service.hang_up()
    return chat_service.snapshot()


@chat_routes.get("/computer")
def api_chat_computer():
    """For the bridge: what the AI may know about this PC."""
    return computer.read()


@chat_routes.post("/stop")
def api_chat_stop():
    voice_service.cancel()
    chat_service.stop()
    return chat_service.snapshot()


@chat_routes.post("/new")
def api_chat_new():
    voice_service.cancel()  # it may be reading an answer aloud
    chat_service.new()
    return chat_service.snapshot()


@chat_routes.post("/check")
def api_chat_check(body: ChatCheck = ChatCheck()):
    chat_service.check(forgive=body.forgive)
    return chat_service.snapshot()


@chat_routes.post("/login")
def api_chat_login(body: ChatLogin):
    chat_service.login(body.provider)
    return chat_service.snapshot()


@chat_routes.put("/config")
def api_chat_config(body: ChatConfig):
    chat_service.configure(**body.model_dump(exclude_none=True))
    return chat_service.snapshot()


@chat_routes.post("/ask")
def api_chat_ask(body: ChatAsk, request: Request):
    """From the bridge, never from the page: waits for the person's click."""
    return chat_service.ask(request.headers.get("x-chat-token", ""), body.tool, body.input)


@chat_routes.post("/order")
def api_chat_order(body: ChatOrder, request: Request):
    """From the bridge, never from the page."""
    return chat_service.order(request.headers.get("x-chat-token", ""), body.text)


@chat_routes.post("/ask/{ask_id}")
def api_chat_answer(ask_id: str, body: ChatAnswer):
    chat_service.answer(ask_id, body.allow)
    return chat_service.snapshot()


app.include_router(chat_routes)


# ─── Terminals ────────────────────────────────────────────────────────────────

@app.get("/api/shells")
def api_shells():
    return [{"id": s["id"], "name": s["name"]} for s in term.available_shells()]


@app.get("/api/terminals")
def api_terminals():
    return {"default_cwd": term.default_cwd(), "sessions": term.list_sessions()}


@app.post("/api/terminals", status_code=201)
async def api_terminal_create(body: TerminalCreate):
    command = body.command
    if body.run_agent and body.agent_id:
        command = term.run_command_for_agent(am.get_agent(body.agent_id))
    return await asyncio.to_thread(
        term.create, body.shell, body.cwd, body.agent_id, command, body.title, body.cols, body.rows
    )


@app.patch("/api/terminals/{session_id}")
def api_terminal_rename(session_id: str, body: TerminalUpdate):
    return term.rename(session_id, body.title)


@app.delete("/api/terminals/{session_id}", status_code=204)
async def api_terminal_close(session_id: str):
    await asyncio.to_thread(term.close, session_id)


# ─── Saved commands ──────────────────────────────────────────────────────────

@app.get("/api/commands")
def api_commands():
    return cmds.list_commands()


@app.post("/api/commands", status_code=201)
def api_command_create(body: CommandCreate):
    return cmds.create(**body.model_dump())


@app.patch("/api/commands/{cid}")
def api_command_update(cid: str, body: CommandUpdate):
    return cmds.update(cid, **body.model_dump(exclude_unset=True))


@app.delete("/api/commands/{cid}", status_code=204)
def api_command_delete(cid: str):
    cmds.delete(cid)


@app.post("/api/commands/{cid}/ran")
def api_command_ran(cid: str):
    """Called by the page after running a command (keeps the run count)."""
    return cmds.mark_run(cid)


# ─── Tasks ───────────────────────────────────────────────────────────────────

@app.get("/api/tasks")
def api_tasks():
    return tk.list_view()


@app.post("/api/tasks", status_code=201)
def api_task_create(body: TaskCreate):
    return tk.create(**body.model_dump())


@app.patch("/api/tasks/{tid}")
def api_task_update(tid: str, body: TaskUpdate):
    return tk.update(tid, **body.model_dump(exclude_unset=True))


@app.delete("/api/tasks/done")
def api_tasks_clear_done():
    return {"removed": tk.clear_done()}


@app.delete("/api/tasks/{tid}", status_code=204)
def api_task_delete(tid: str):
    tk.delete(tid)


@app.post("/api/tasks/{tid}/complete")
def api_task_complete(tid: str):
    return tk.complete(tid)


@app.post("/api/tasks/{tid}/reopen")
def api_task_reopen(tid: str):
    return tk.reopen(tid)


@app.post("/api/tasks/{tid}/snooze")
def api_task_snooze(tid: str, body: TaskSnooze):
    return tk.snooze(tid, body.mode)


# ─── Google Calendar sync ────────────────────────────────────────────────────

@app.get("/api/gcal")
def api_gcal():
    return gcal_sync.status()


@app.put("/api/gcal")
def api_gcal_toggle(body: GcalToggle):
    if body.enabled and not gcal_sync.status()["connected"]:
        return JSONResponse({"detail": "Conecte a conta Google primeiro."}, status_code=409)
    return gcal_sync.set_enabled(body.enabled)


@app.post("/api/gcal/connect")
def api_gcal_connect():
    return gcal_sync.start_connect()


@app.post("/api/gcal/clear")
def api_gcal_clear():
    client = gcal_sync.load_client() if gcal_sync.status()["connected"] else None
    gcal_sync.clear_calendar(client)
    return gcal_sync.status()


@app.websocket("/ws/term/{session_id}")
async def terminal_socket(ws: WebSocket, session_id: str):
    # A shell is full control of this PC: only the dashboard's own page may attach.
    if ws.headers.get("origin") not in ALLOWED_ORIGINS:
        await ws.close(code=1008)
        return
    try:
        session = term.get(session_id)
    except term.TerminalError:
        await ws.accept()
        await ws.close(code=4404)
        return

    await ws.accept()
    queue, replay = session.attach()
    if replay:
        await ws.send_json({"t": "o", "d": replay, "replay": True})
    if not session.alive:
        await ws.send_json({"t": "x", "code": session.exit_code})

    async def pump_out():
        while True:
            await ws.send_json(await queue.get())

    sender = asyncio.create_task(pump_out())
    try:
        while True:
            msg = json.loads(await ws.receive_text())
            kind = msg.get("t")
            if kind == "i":
                session.write(str(msg.get("d", "")))
            elif kind == "r":
                session.resize(int(msg.get("c", 0)), int(msg.get("r", 0)))
    except (WebSocketDisconnect, json.JSONDecodeError, ValueError, RuntimeError):
        pass
    finally:
        sender.cancel()
        session.detach(queue)


# ─── WebSocket ────────────────────────────────────────────────────────────────

@app.websocket("/ws")
async def websocket_endpoint(ws: WebSocket):
    origin = ws.headers.get("origin")
    if origin and origin not in ALLOWED_ORIGINS:
        await ws.close(code=1008)  # other websites can't watch your agents
        return
    await manager.connect(ws)
    try:
        agents = await asyncio.to_thread(am.list_agents)
        await ws.send_json({"type": "agents_update", "agents": agents})
        await ws.send_json({"type": "voice", **await asyncio.to_thread(voice_service.snapshot)})
        if await asyncio.to_thread(modules.folder, "conversa"):
            await ws.send_json({"type": "chat", **await asyncio.to_thread(chat_service.snapshot)})
        while True:
            msg = json.loads(await ws.receive_text())
            if msg.get("type") == "ping":
                await ws.send_json({"type": "pong"})
    except (WebSocketDisconnect, json.JSONDecodeError):
        pass
    finally:
        manager.disconnect(ws)


# ─── Installed program ────────────────────────────────────────────────────────

def _program_only():
    if not paths.PROGRAM:
        raise HTTPException(404, "Só existe no programa instalado")


@app.get("/api/app")
def api_app():
    return {"app": "agents-dashboard", "version": VERSION, "program": paths.PROGRAM, "settings": program.settings(),
            "update": updates.available()}


@app.post("/api/app/show", status_code=204)
def api_app_show(body: AppShow):
    _program_only()
    program.show(body.route)


@app.post("/api/app/quit", status_code=204)
def api_app_quit(body: AppQuit):
    _program_only()
    program.request_quit(body.agents)


@app.put("/api/app/settings")
def api_app_settings(body: AppSettings):
    _program_only()
    return program.update_settings(**body.model_dump(exclude_none=True))


@app.post("/api/app/update/check")
def api_app_update_check():
    return updates.check_now()


@app.get("/api/app/update")
def api_app_update_state():
    return update_install.state()


@app.get("/api/app/update/agents")
def api_app_update_agents():
    _program_only()
    return program.stopped_by_update()


@app.post("/api/app/update")
def api_app_update():
    _program_only()
    update_install.start()
    return update_install.state()


@app.delete("/api/app/update", status_code=204)
def api_app_update_seen():
    _program_only()
    update_install.seen()


@app.post("/api/app/import/look")
def api_app_import_look(body: ImportFolder):
    _program_only()
    return import_data.look(body.folder)


@app.post("/api/app/import")
async def api_app_import(body: ImportFolder):
    _program_only()
    backup = await asyncio.to_thread(import_data.run, body.folder)
    await asyncio.to_thread(voice_service.refresh)
    await broadcast_agents()
    return {"backup": str(backup) if backup else None}


# ─── Frontend ─────────────────────────────────────────────────────────────────

@app.get("/")
async def serve_index():
    return FileResponse(FRONTEND_DIR / "index.html")


@app.get("/{path:path}")
async def serve_spa(path: str):
    if path.startswith("api/"):
        raise HTTPException(404, "Rota não encontrada")
    return FileResponse(FRONTEND_DIR / "index.html")


if __name__ == "__main__":
    uvicorn.run("main:app", host=HOST, port=PORT, reload=False, timeout_graceful_shutdown=5)
