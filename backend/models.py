from typing import Annotated, Any, Dict, List, Literal, Optional

from pydantic import BaseModel, Field, SecretStr, StringConstraints, field_validator


class AgentCreate(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    folder: str = Field(min_length=1)
    script: str = Field(min_length=1)
    description: str = ""
    args: str = ""
    auto_restart: bool = False
    start_with_panel: bool = False
    advanced_args: str = ""
    default_start: Literal["normal", "avancado"] = "normal"

    @field_validator("name", "folder", "script", "description", "args", "advanced_args")
    @classmethod
    def _strip(cls, v: str) -> str:
        return v.strip()


class AgentUpdate(BaseModel):
    name: Optional[str] = Field(default=None, min_length=1, max_length=80)
    folder: Optional[str] = None
    script: Optional[str] = None
    description: Optional[str] = None
    args: Optional[str] = None
    auto_restart: Optional[bool] = None
    start_with_panel: Optional[bool] = None
    advanced_args: Optional[str] = None
    default_start: Optional[Literal["normal", "avancado"]] = None

    @field_validator("name", "folder", "script", "description", "args", "advanced_args")
    @classmethod
    def _strip(cls, v: Optional[str]) -> Optional[str]:
        return v.strip() if isinstance(v, str) else v


class AgentAction(BaseModel):
    action: Literal["start", "start_advanced", "stop", "restart"]


class BulkAction(BaseModel):
    action: Literal["start", "stop"]


class TerminalCreate(BaseModel):
    shell: str = "powershell"
    cwd: str = ""
    agent_id: str = ""
    command: str = ""
    run_agent: bool = False   # type the agent's own command (python script args)
    title: str = ""
    cols: int = Field(default=120, ge=10, le=500)
    rows: int = Field(default=30, ge=5, le=200)


class TerminalUpdate(BaseModel):
    title: str = Field(min_length=1, max_length=60)


class CommandCreate(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    command: str = Field(min_length=1, max_length=20000)
    shell: str = "powershell"
    description: str = ""
    cwd: str = ""
    agent_id: str = ""

    @field_validator("name", "description", "cwd", "agent_id")
    @classmethod
    def _strip(cls, v: str) -> str:
        return v.strip()


class EmailConfig(BaseModel):
    agent_id: str = Field(min_length=1)


class EmailRule(BaseModel):
    tipo: Literal["prioridade", "bloqueio"]
    alvo: Literal["remetente", "palavra"]
    valor: str = Field(max_length=200)
    conta: Optional[str] = None


class EmailLimit(BaseModel):
    limite: int = Field(ge=0, le=100)


class EmailProfile(BaseModel):
    texto: str = Field(max_length=4000)


class EmailRescore(BaseModel):
    modo: Literal["todas", "sem-nota"]


class EmailSummary(BaseModel):
    conta: str = Field(default="todas", min_length=1, max_length=40)


class FinanceAsset(BaseModel):
    codigo: str = Field(min_length=1, max_length=20)


class FinanceQuantity(BaseModel):
    quantidade: int = Field(ge=0, le=1_000_000_000)


class CommandUpdate(BaseModel):
    name: Optional[str] = Field(default=None, min_length=1, max_length=80)
    command: Optional[str] = Field(default=None, min_length=1, max_length=20000)
    shell: Optional[str] = None
    description: Optional[str] = None
    cwd: Optional[str] = None
    agent_id: Optional[str] = None


# ─── Tasks ───────────────────────────────────────────────────────────────────

class RepeatIn(BaseModel):
    kind: Literal["none", "daily", "weekdays", "weekly", "monthly"] = "none"
    days: list[int] = []

    @field_validator("days")
    @classmethod
    def _days(cls, v: list[int]) -> list[int]:
        if any(d < 0 or d > 6 for d in v):
            raise ValueError("dias vão de 0 (segunda) a 6 (domingo)")
        return v


Priority = Literal["high", "medium", "low", "none"]


class TaskCreate(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    note: str = Field(default="", max_length=5000)
    date: str = ""
    time: str = ""
    repeat: RepeatIn = RepeatIn()
    remind: Optional[int] = 0
    priority: Priority = "none"


class TaskUpdate(BaseModel):
    title: Optional[str] = Field(default=None, min_length=1, max_length=200)
    note: Optional[str] = Field(default=None, max_length=5000)
    date: Optional[str] = None
    time: Optional[str] = None
    repeat: Optional[RepeatIn] = None
    remind: Optional[int] = None
    priority: Optional[Priority] = None


class TaskSnooze(BaseModel):
    mode: Literal["10m", "1h", "tomorrow"]


class GcalToggle(BaseModel):
    enabled: bool


HexColor = Annotated[str, Field(pattern=r"^#[0-9a-fA-F]{6}$")]


class OfficeLook(BaseModel):
    """Same ids as OPTIONS in frontend/static/js/office-sprites.js."""
    skin: HexColor
    hair: Literal["careca", "curto", "franja", "espetado", "longo", "coque", "cacheado", "moicano"]
    hairColor: HexColor
    top: Literal["camiseta", "moletom", "social", "jaleco", "jaqueta", "regata"]
    topColor: HexColor
    bottom: Literal["calca", "bermuda", "saia"]
    bottomColor: HexColor
    glasses: Literal["nenhum", "redondo", "quadrado", "escuro", "visor"]
    hat: Literal["nenhum", "bone", "gorro", "cartola", "coroa", "capacete"]
    accessory: Literal["nenhum", "fone", "cachecol", "mochila", "cracha", "capa"]
    extraColor: HexColor


class VoiceSettings(BaseModel):
    """Checked by voice_config, which explains what is wrong in plain words."""
    enabled: Optional[bool] = None
    wake: Optional[bool] = None
    name: Optional[str] = None
    mic: Optional[str] = None
    voice: Optional[str] = None
    volume: Optional[int] = None
    model: Optional[str] = None
    device: Optional[str] = None
    brain: Optional[str] = None
    alerts: Optional[Dict[str, Any]] = None


class VoiceRoutines(BaseModel):
    routines: List[Any]


class VoiceAgentSettings(BaseModel):
    nick: str = Field(default="", max_length=200)
    confirm: bool = False


class VoiceListen(BaseModel):
    test: bool = False


class ChatSend(BaseModel):
    text: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=8000)]


class ChatLogin(BaseModel):
    provider: str = Field(min_length=1, max_length=40)


class ChatCheck(BaseModel):
    forgive: bool = True


class ChatConfig(BaseModel):
    provider: Optional[str] = Field(default=None, max_length=40)
    level: Optional[str] = Field(default=None, max_length=40)
    folders: Optional[List[Annotated[str, StringConstraints(max_length=1000)]]] = Field(default=None, max_length=50)
    speak: Optional[bool] = None
    aloud: Optional[str] = Field(default=None, max_length=20)


class ChatOrder(BaseModel):
    """From the bridge: an order for the dashboard, in words."""
    text: str = Field(min_length=1, max_length=500)


class ChatAsk(BaseModel):
    """From the bridge: what the AI wants to do."""
    tool: str = Field(max_length=200)
    input: Dict[str, Any]


class ChatAnswer(BaseModel):
    allow: bool


class AppShow(BaseModel):
    """A page of the dashboard itself, as in "#/tarefas/ab12"; empty = just show the window."""
    route: str = Field(default="", max_length=200, pattern=r"^(#/[A-Za-z0-9_/-]*)?$")


class AppQuit(BaseModel):
    agents: Literal["stop", "keep", "bundled"]


class AppSettings(BaseModel):
    check_updates: Optional[bool] = None
    import_offered: Optional[bool] = None


class LibsInstall(BaseModel):
    folder: str
    rebuild: bool = False


class ExternalModuleInstall(BaseModel):
    caminho: str = Field(min_length=1)


class EmailAccount(BaseModel):
    apelido: str = Field(min_length=1, max_length=40)
    email: str = Field(min_length=1, max_length=200)
    cor: str = Field(default="", max_length=20)
    senha: SecretStr = Field(min_length=1, max_length=100)


class ImportFolder(BaseModel):
    folder: str
