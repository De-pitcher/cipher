"""Resolve a turn before a pending question or a registered tool can consume it."""
import re
from dataclasses import dataclass

from . import numbers, recovery, tools
from .intent import Intent, valid

GREETING = re.compile(r"(?:hello|hi|hey)(?: cipher)?", re.I)
RESOURCE = re.compile(r"\b(?:terminals?|windows?|shells?|consoles?|claude|agents?|servers?)\b", re.I)
ENDING = re.compile(r"^(?:exit|quit|end|stop|close|terminate|kill|shut down|cancel)\b", re.I)
PROTECT = re.compile(r"\b(?:without|except|keep|leave|don't|never|not|instead|but)\b", re.I)
QUESTION = re.compile(r"^(?:who|what|when|why|where|how|is|are|which|did|has|have|do you)\b", re.I)
IDENTITY = re.compile(r"\b(?:github|gh|git|origin|upstream|commits?)\b", re.I)
WORKSPACE = re.compile(r"\b(?:dev site|development site|listener|listening port|powershell|coding assistant)\b", re.I)
REQUEST = re.compile(r"^(?:would|could|can|get|bring|leave|take|give|show|tell|shut|drop|quit|exit|start|run|open|close|stop)\b", re.I)
# An interrupt can report state or request a separate confirmation. No implicit
# device or process changes while the user may still be dictating an assignment.
CONTROLS = {"terminal_status", "check_agent", "stop_agent", "stop_in_shell", "close_terminal",
            "file_count", "git_identity", "server_status", "stop_server", "start_server",
            "parent_projects", "list_projects", "find_projects", "get_time", "get_system_info"}
LAUNCH = {"open_terminal", "open_app", "initialize_agent", "start_agent", "start_server"}
QUANTITIES = {"set_timer", "cancel_timer", "set_volume", "set_brightness"}
READ_ONLY = {"file_count", "get_time", "get_system_info", "check_agent", "terminal_status",
             "server_status", "check_timers", "parent_projects", "list_projects",
             "find_projects", "describe_project", "project_facts"}
CONFIRMED = {"close_terminal", "stop_agent", "stop_in_shell", "stop_server", "start_server",
             "start_agent", "initialize_agent", "cancel_timer"}
NEGATED = re.compile(r"\b(?:no|not|never|don't|didn't|shouldn't)\b", re.I)
QUANTITY_WARNING = "I couldn't verify that number. Please say one value with its unit."


def intact_quantity(plan, raw, cleaned):
    if plan.name not in QUANTITIES:
        return True
    return numbers.intact(raw, cleaned, duration=plan.name.endswith("_timer"))


def requested_quantity(words):
    """Resolve an indirect measurement only if its entire value and unit parse.

    Return an unapproved proposal. Ranges, corrections and unrelated clauses
    cannot be reduced to the first number that happens to match.
    """
    words = words.casefold()
    desire = re.fullmatch(r"(?:i (?:would like|want|need)|i'd like|give me) (.+)", words)
    reminder = re.fullmatch(r"(?:alert me|notify me|let me know|tell me) in (.+)", words)
    if reminder:
        plan = Intent("set_timer", {"duration": reminder[1]})
    elif desire:
        value = desire[1]
        match = re.fullmatch(r"(.+?) (?:screen )?(volume|brightness)", value)
        if match:
            plan = Intent("set_" + match[2], {"change": match[1]})
        elif match := re.fullmatch(r"(?:my |the )?(?:screen )?(volume|brightness) (?:at|to) (.+)", value):
            plan = Intent("set_" + match[1], {"change": match[2]})
        elif match := re.fullmatch(r"(?:a )?(.+?) timer", value):
            plan = Intent("set_timer", {"duration": match[1]})
        else:
            return None
    else:
        return None
    return plan if valid(plan) else None


@dataclass(frozen=True)
class Turn:
    text: str
    words: str
    candidates: tuple[Intent, ...]
    refusal: str = ""
    read_back: bool = False

    def onset_policy(self):
        """Preserve safe queries and existing confirmations. Review immediate effects."""
        if not self.candidates:
            return "repeat"
        if all(p.name in READ_ONLY or p.name in CONFIRMED or
               p.name in {"set_volume", "set_brightness"} and not p.args.get("change")
               for p in self.candidates):
            return "normal"
        if len(self.candidates) == 1 and self.candidates[0].name in {
                "set_timer", "set_volume", "set_brightness", "open_app"}:
            return "review"
        return "repeat"

    def interrupts(self, pending, conversational=False):
        if not pending or isinstance(pending, tools.Confirm):
            return False
        if isinstance(pending, tools.Ask) and pending.slot not in {"project", "task", "identity"}:
            return False  # opaque free dictation, e.g. a note
        if self.refusal or self.read_back or conversational or GREETING.fullmatch(self.words):
            return True
        if any(p.name in CONTROLS for p in self.candidates):
            return True
        if isinstance(pending, tools.Ask) and pending.slot == "task":
            return bool((not self.candidates and options(self.words)) or QUESTION.match(self.words) and
                        (RESOURCE.search(self.words) or WORKSPACE.search(self.words) or IDENTITY.search(self.words)))
        return bool(self.candidates or QUESTION.match(self.words) or
                    REQUEST.match(self.words) and (RESOURCE.search(self.words) or WORKSPACE.search(self.words)))

    def allows_model(self, plan):
        """An inferred tool cannot reverse direction, erase constraints or grant consent."""
        if plan.name == "answer":
            return True
        # Preserve the actual target. The language model sometimes copies a
        # project from an example in its prompt even when none was spoken.
        if project := plan.args.get("project"):
            target = " ".join(re.findall(r"\w+", project.casefold().replace("_", " ")))
            spoken = " ".join(re.findall(r"\w+", self.text.casefold().replace("_", " ")))
            if not target or f" {target} " not in f" {spoken} ":
                return False
        if not intact_quantity(plan, self.text, self.words):
            return False
        if NEGATED.search(self.words):
            return False
        if plan.name in QUANTITIES:
            # A generated value cannot silently replace an explicit spoken digit.
            digits = re.findall(r"\d+(?:\.\d+)?", self.text)
            if digits and digits != re.findall(r"\d+(?:\.\d+)?", " ".join(plan.args.values())):
                return False
        if plan.name in {"stop_agent", "stop_server", "stop_in_shell", "close_terminal"}:
            if re.search(r"\b(?:launch|start|open up|get .+ running|spin up|fire up)\b", self.words, re.I):
                return False
        if plan.name in LAUNCH and re.search(r"\b(?:exit|quit|shut down|terminate|stop|close)\b", self.words, re.I):
            return False
        if (ENDING.match(self.words) or QUESTION.match(self.words)) and plan.name in LAUNCH:
            return False
        if QUESTION.match(self.words) and plan.name in {"stop_agent", "close_terminal", "stop_server", "stop_in_shell"}:
            return False
        if plan.name in {"stop_agent", "close_terminal", "stop_server"} and PROTECT.search(self.words):
            return False
        return True


def options(words):
    """Offer bound operations for indirect requests. The model can select an
    index or abstain. It cannot supply arguments, credentials or permission.
    """
    if not (QUESTION.match(words) or REQUEST.match(words)) or len(words) > 200:
        return {}
    if re.search(r"\b(?:project|repository|repo|folder|directory|files?)\b", words, re.I):
        return {}  # explicit names and filters need the general parser
    if IDENTITY.search(words):
        return {
            "repository owner of the GitHub origin remote": Intent("git_identity", {"kind": "owner"}),
            "effective Git author name for commits": Intent("git_identity", {"kind": "author"}),
            "active GitHub CLI login": Intent("git_identity", {"kind": "account"}),
        }
    if not (RESOURCE.search(words) or WORKSPACE.search(words)):
        return {}
    if not re.search(r"\b(?:it|this|here|there|my|current|last|latest|recent|still|back|that|these|those|every)\b", words, re.I):
        return {}
    latest = re.search(r"\b(?:last|latest|most recent)\b", words, re.I)
    window = re.search(r"\b(?:terminal|shell|console|powershell|here)\b", words, re.I)
    location = "last terminal" if latest else "current terminal" if window else ""
    choices = {
        "report which terminal sessions are open": Intent("terminal_status", {}),
        "report agent progress": Intent("check_agent", {}),
        "check a development server's listening port": Intent("server_status", {}),
    }
    if not QUESTION.match(words):
        choices["exit only the coding agent and preserve PowerShell"] = Intent("stop_in_shell", {"request": words})
        if not PROTECT.search(words):
            choices["stop a managed development server"] = Intent("stop_server", {})
            if not ENDING.match(words):
                choices["start the development server"] = Intent("start_server", {"location": location} if location else {})
            if re.search(r"\b(?:all|every)\b", words, re.I):
                choices["close every terminal"] = Intent("close_terminal", {"project": "all"})
            elif re.search(r"\b(?:agent|claude)\b", words, re.I):
                choices["close the agent's whole terminal"] = Intent("close_terminal", {"project": "agent"})
    return choices


def ranked(text):
    """Resolve competing claims by specificity. No tool is executed during ranking."""
    candidates = {}
    for plan in tools.proposals(text):
        if valid(plan):
            candidates.setdefault(plan.encode(), plan)
    plans = list(candidates.values())
    names = {p.name for p in plans}
    if any(p.name == "start_server" and "location" in p.args for p in plans):
        return tuple(p for p in plans if p.name == "start_server" and "location" in p.args)
    if any(p.name == "close_terminal" and not p.args for p in plans):
        plans = [p for p in plans if p.name != "close_terminal" or not p.args]
    # A constrained operation disqualifies the broader command entirely.
    for primary in ("stop_in_shell", "stop_server", "start_server", "server_status",
                    "file_count", "git_identity"):
        if primary in names:
            return tuple(p for p in plans if p.name == primary)
    if "initialize_agent" in names and "open_terminal" in names:
        chosen = "open_terminal" if re.match(r"^open (?:it|this|that) in\b", tools.clean(text), re.I) else "initialize_agent"
        return tuple(p for p in plans if p.name == chosen)
    if "initialize_agent" in names:
        plans = [p for p in plans if p.name != "start_agent"]
    return tuple(plans)


def inspect(text):
    words = tools.clean(text)
    verb, _, rest = words.partition(" ")
    if (rest and verb.lower() != "exit" and recovery.similarity(verb.lower(), "exit") >= .85
            and re.fullmatch(tools.agents.STOP_IN_SHELL, "exit " + rest, re.I)):
        # Only propose a constrained stop which always requires separate approval.
        text = words = "exit " + rest
    # Collapse only repetitions of the same close request. Conflicting targets
    # get a clarification and can never become a long synthetic project name.
    if re.match(r"^(?:close|shut|exit)\b", words, re.I) and len(re.findall(
            r"\b(?:close|shut|exit)\b", words, re.I)) > 1 and RESOURCE.search(words):
        clauses = re.split(r"[.!?;,]+\s*| (?=(?:close|shut|exit) )", words, flags=re.I)
        targets = set()
        for clause in clauses:
            if not clause:
                continue
            matches = [p for p in ranked(clause) if p.name == "close_terminal"]
            if len(matches) != 1:
                return Turn(text, words, (), "Which single terminal do you want to close?")
            targets.add(matches[0].args.get("project", "").casefold())
        if not targets <= {"", "claude", "agent"}:
            return Turn(text, words, (), "Which single terminal do you want to close?")
        text = "close the agent terminal" if targets - {""} else "close the terminal"
        words = text
    plans = ranked(text)
    indirect = requested_quantity(words) if not plans else None
    if indirect:
        plans = (indirect,)
    if any(not intact_quantity(p, text, words) for p in plans):
        return Turn(text, words, (), QUANTITY_WARNING)
    if not plans and recovery.constrained_exit(words):
        plans = (Intent("stop_in_shell", {"request": words}),)
    if ENDING.match(words) and RESOURCE.search(words):
        protected = any(p.name == "stop_in_shell" or
                        (p.name == "stop_server" and not PROTECT.search(p.args.get("project", "")))
                        for p in plans)
        if PROTECT.search(words) and not protected:
            return Turn(text, words, (), "I couldn't verify what should stay open. I didn't stop anything.")
        if not plans and re.search(r"\b(?:terminals?|shells?|windows?|agents?|claude|servers?)"
                                   r"(?:$| (?:where|in|which|without|from|on|that|for|but)\b)", words, re.I):
            return Turn(text, words, (), "Should I stop an agent or close a terminal? Please name the target.")
    if re.match(r"^(?:don't|do not|never)\b", words, re.I) and RESOURCE.search(words):
        return Turn(text, words, (), "Okay, I won't.")
    return Turn(text, words, plans, read_back=bool(indirect))
