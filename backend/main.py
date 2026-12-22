import asyncio
import json
import uuid
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Set

import uvicorn
from fastapi import FastAPI, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles

import agent_manager as am
import commands as cmds
import email_bridge as eb
import gcal_sync
import office
import reminders
import tasks as tk
import terminal as term
from models import (AgentAction, AgentCreate, AgentUpdate, BulkAction, CommandCreate,
                    CommandUpdate, EmailConfig, EmailLimit, EmailProfile, EmailRescore,
                    EmailRule, EmailSummary, GcalToggle, OfficeLook, TaskCreate, TaskSnooze,
                    TaskUpdate, TerminalCreate, TerminalUpdate)

HOST = "127.0.0.1"  # local only: this API starts processes on this machine
PORT = 51555
FRONTEND_DIR = Path(__file__).parent.parent / "frontend"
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


@asynccontextmanager
async def lifespan(_app: FastAPI):
    term.set_loop(asyncio.get_running_loop())
    task = asyncio.create_task(status_broadcaster())
    rem_task = asyncio.create_task(reminders.reminder_loop())  # Windows notifications for tasks
    gcal_task = asyncio.create_task(gcal_sync.sync_loop())  # tasks → Google Calendar
    started = await asyncio.to_thread(am.autostart_agents)  # "Iniciar junto com o painel"
    if started:
        print(f"[autostart] iniciados: {', '.join(started)}")
    yield
    task.cancel()
    rem_task.cancel()
    gcal_task.cancel()
    term.close_all()  # don't leave shells running after the dashboard exits


app = FastAPI(title="AgentsDashboard", version="2.0.0", lifespan=lifespan)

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


@app.exception_handler(am.Conflict)
async def _conflict(_r, e):
    return JSONResponse({"detail": str(e)}, status_code=409)


@app.exception_handler(eb.NotConfigured)
async def _email_not_configured(_r, _e):
    return JSONResponse({"detail": "Escolha qual agente é o agente de e-mail."}, status_code=409)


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
    await broadcast_agents()
    return agent


@app.delete("/api/agents/{agent_id}", status_code=204)
async def api_delete_agent(agent_id: str):
    await asyncio.to_thread(am.delete_agent, agent_id)
    await asyncio.to_thread(office.remove, agent_id)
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
    return eb.get_config()


@app.put("/api/email/config")
def api_email_set_config(body: EmailConfig):
    return eb.set_agent(body.agent_id)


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
        while True:
            msg = json.loads(await ws.receive_text())
            if msg.get("type") == "ping":
                await ws.send_json({"type": "pong"})
    except (WebSocketDisconnect, json.JSONDecodeError):
        pass
    finally:
        manager.disconnect(ws)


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
    uvicorn.run("main:app", host=HOST, port=PORT, reload=False)
