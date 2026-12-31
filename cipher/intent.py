"""Structured, side-effect-free interpretations of a single turn."""
import inspect
import json
import re
from dataclasses import dataclass

from . import apps, tools
from .config import CONFIG
from .numbers import parse_duration, parse_level


@dataclass(frozen=True)
class Intent:
    name: str
    args: dict[str, str]

    def encode(self) -> str:
        return json.dumps({"intent": self.name, **self.args}, ensure_ascii=False)


def _fields(tool: tools.Tool) -> list[str]:
    return [key for key in inspect.signature(tool.func).parameters
            if key not in tool.dictated and not key.startswith("_")]


def _available() -> dict[str, tools.Tool]:
    # A required human-only parameter makes a tool voice-only.
    return {name: tool for name, tool in tools._registry.items()
            if not any(inspect.signature(tool.func).parameters[k].default is inspect.Parameter.empty
                       for k in tool.dictated)}


def schema() -> dict:
    """The active registry is the source of valid intent names and argument keys."""
    available = _available()
    fields = {key: {"type": "string"} for tool in available.values() for key in _fields(tool)}
    return {"type": "object", "additionalProperties": False, "required": ["intent"],
            "properties": {"intent": {"type": "string", "enum": [*available, "answer"]},
                           **fields, "text": {"type": "string"}}}


def system_prompt() -> str:
    catalog, examples = [], []
    for name, tool in _available().items():
        fields = _fields(tool)
        summary, _, docs = inspect.getdoc(tool.func).partition("\n\nArgs:\n")
        params = " ".join(line.strip() for line in docs.splitlines() if line.strip().partition(":")[0] in fields)
        catalog.append(f"{name}: {summary} {params}".strip())
        for request, value in tool.examples.items():
            args = dict(zip(fields, value.split(" | "))) if value else {}
            examples.append(f"{request} -> {Intent(name, args).encode()}")
    return "\n".join([
        "You are Cipher, a Windows voice assistant. Interpret only the user's latest request. "
        "Choose one intent and supply only its listed arguments as strings. Omit unstated fields. "
        "Never invent an action, project or agent task. For project references use 'it' or 'other'. "
        "Opening a project to run its server is one start_server request. For other multiple actions, "
        "ask for one at a time. For general conversation and unsupported requests "
        "use answer with text of one or two short spoken sentences. Never claim to have taken action. "
        "Always use a status tool for facts about local sessions, projects or resource counts.",
        *catalog, "Allowed apps: " + ", ".join(CONFIG["apps"]), *examples,
        'who wrote Hamlet -> {"intent": "answer", "text": "William Shakespeare wrote Hamlet."}',
        'turn off the lights -> {"intent": "answer", "text": "I cannot control the lights."}',
    ])


def _unique(pairs: list[tuple]) -> dict:
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError("duplicate field")
    return obj


def decode(content: str) -> Intent | None:
    """Reject malformed output even if the inference server ignores the schema."""
    try:
        obj = json.loads(content, object_pairs_hook=_unique)
    except (ValueError, RecursionError):
        return None
    if not isinstance(obj, dict) or not all(isinstance(v, str) for v in obj.values()):
        return None
    name = obj.pop("intent", "")
    if name == "answer":
        if set(obj) != {"text"} or not obj["text"].strip() or obj["text"].lstrip().startswith("/"):
            return None
        return Intent(name, obj)
    tool = tools._registry.get(name)
    if not tool or not obj.keys() <= set(_fields(tool)):
        return None
    if any(re.search(r"[<>|/\\\x00-\x1f]", v) or len(v) > 256 for v in obj.values()):
        return None
    intent = Intent(name, {k: v.strip() for k, v in obj.items() if v.strip()})
    return intent if valid(intent) else None


def valid(intent: Intent) -> bool:
    """Check the signature and supported values before accessing any device."""
    name, args = intent.name, intent.args
    tool = tools._registry.get(name)
    if not tool:
        return False
    try:
        inspect.signature(tool.func).bind(**args)
    except TypeError:
        return False
    if name == "open_app":
        return apps.find(args["name"]) is not None
    if name == "terminal_status":
        return args.get("detail", "live") in {"live", "total", "last"}
    if name == "start_server" and args.get("location"):
        return bool(re.fullmatch(tools.service.LOCATION, args["location"], re.I))
    if name == "set_timer":
        return parse_duration(args["duration"]) is not None
    if name == "cancel_timer" and args.get("which"):
        return args["which"].lower() == "all" or parse_duration(args["which"]) is not None
    if name in {"set_brightness", "set_volume"} and args.get("change"):
        change = args["change"].lower()
        if name == "set_volume" and change in {"mute", "unmute", *tools.volume.WORDS}:
            return True
        return parse_level(change, 50) is not None
    if name == "get_system_info":
        return args.get("part", "all").lower() in {"all", *tools.system.PARTS, *tools.system.ALIASES}
    return True


def review(plan: Intent, spoken: str) -> str | None:
    """Model inference can get the direction, time or application wrong even with valid JSON."""
    if plan.name == "open_terminal" and plan.args.get("project"):
        return f"Open a terminal for {plan.args['project']}?"
    if plan.name == "git_identity" and re.search(r"\b(?:account|login|cli|gh|github)\b", plan.args["kind"], re.I):
        return "Check the active GitHub CLI login? This may contact GitHub."
    if plan.name in {"set_volume", "set_brightness"} and plan.args.get("change"):
        device = plan.name.removeprefix("set_")
        value = plan.args["change"].lower()
        value = tools.volume.WORDS.get(value, value)
        if value in {"mute", "unmute"}:
            return f"Should I {value} the speakers?"
        if value.startswith(("up", "down")):
            return f"Turn the {device} {value}?"
        return f"Set the {device} to {parse_level(value, 50)} percent?"
    if plan.name == "set_timer":
        return f"Start a timer for {plan.args['duration']}?"
    if plan.name == "lock_computer":
        return "Lock the screen?"
    if plan.name == "open_website":
        return f"Open {plan.args['site']}?"
    if plan.name == "search_web":
        return f"Search the web for {plan.args['query']}?"
    if plan.name == "remind_me":
        return f"Remind you in {plan.args['duration']}: {plan.args['about']}?"
    if plan.name == "open_app":
        app = plan.args["name"].replace("_", " ").lower()
        if app not in spoken.lower():
            return f"Open {app}?"
    return None


def generate(client, history: list[dict], *, model: str | None = None, limit: int | None = None):
    cfg = CONFIG["llm"]
    return client.chat(
        model=model or cfg["model"], stream=True, think=False, keep_alive=cfg["keep_alive"],
        messages=[{"role": "system", "content": system_prompt()}, *history], format=schema(),
        options={"num_thread": cfg["threads"], "num_ctx": cfg["context"],
                 "num_predict": limit or cfg["max_tokens"], "temperature": 0})
