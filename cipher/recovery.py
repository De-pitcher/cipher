"""Recover a single noisy command verb, using the existing tool grammar and real targets."""
import re
from difflib import SequenceMatcher

from . import projects, resources, spelling, tools
from .intent import valid

# Only non-destructive intents with a verifiable target are eligible.
VERBS = ("open", "start", "launch", "initialize", "find", "show", "list")
REQUESTS = {"open_terminal", "open_app", "start_agent", "initialize_agent", "list_projects", "find_projects"}
QUESTION = re.compile(r"^(?:is|are|do|does|did|can|will|why|what|how|which|where|when|who|if|would|should)\b", re.I)


def _skeleton(word):
    return tuple(spelling.EQUIVALENTS.get(c, c) for c in word if c not in "aeiouwy")


def constrained_exit(words):
    """Join split syllables only in a complete, shell-preserving exit request.

    Require a unique live child, the same sound pattern for the whole action
    and agent name, and a separate confirmation through stop_in_shell.
    """
    if " from " not in words.casefold():
        return False
    match = re.fullmatch(rf"([a-z]+(?: [a-z]+){{1,3}}) from {tools.agents.SHELL}", words, re.I)
    if not match or re.search(r"\b(?:no|not|never|don't)\b", words, re.I):
        return False
    live = resources.registry.running()
    if len(live) != 1 or not live[0].agent or live[0].agent.process is live[0].process:
        return False
    def sounds(phrase):
        joined = "".join(phrase.casefold().split()).replace("th", "t").replace("x", "s")
        return _skeleton(joined)
    return sounds(match[1]) == sounds("exit " + live[0].agent.adapter.name)


def similarity(heard, expected):
    a, b = _skeleton(heard), _skeleton(expected)
    letters = SequenceMatcher(None, heard, expected).ratio()
    # A leading glide and a different vowel can move both matching letters.
    vowel_onset = heard[:1] in "aeiouwy" and expected[:1] in "aeiouwy"
    if len(a) >= 2 and a == b and (letters >= .5 or (vowel_onset and abs(len(heard) - len(expected)) <= 2)):
        return max(letters, .85)
    return letters


def _target(name):
    known = projects.known()
    sound = projects._sound(name)
    exact = (known.exact.get(sound, ()) if isinstance(known, projects.Catalog)
             else [p for p in known if projects._sound(p.name) == sound])
    paths = {p.path for p in exact}
    return next(iter(paths)) if len(paths) == 1 else None


def propose(words, session=None):
    """Never execute during recovery. Return nothing when candidates disagree."""
    heard, _, rest = words.partition(" ")
    heard = heard.casefold()
    if heard == "open" and len(words) <= 160:
        match = re.fullmatch(r"(?:the |my )?project (.+)", rest, re.I)
        if match:
            name = match[1]
            target = _target(name)
            if not target:
                prefix, _, tail = name.rpartition(" ")
                if prefix and similarity(tail.casefold(), "terminal") >= .69:
                    name = prefix
                    target = _target(name)
            if target:
                from .intent import Intent
                chosen = projects.Project(name, target)
                def open_selected():
                    if _target(name) != target or not projects.available(target):
                        return "That project changed. Please ask again."
                    return tools.terminal._open(chosen, session)
                return (Intent("open_terminal", {"project":name}),
                        tools.Confirm(f"Open {name} in a terminal?", open_selected, verb="open", target=chosen))
            return _request_project(session)
    if (not rest or not heard.isalpha() or not 3 <= len(heard) <= 13 or heard in VERBS
            or QUESTION.match(words) or len(words) > 160
            or re.search(r"\b(?:no|not|never|don't|except|instead|without)\b", words, re.I)):
        return None
    candidates = {}
    for verb in VERBS:
        confidence = similarity(heard, verb)
        if confidence < .78:
            continue
        for plan in tools.proposals(verb + " " + rest):
            if plan.name not in REQUESTS or plan.args.get("task") or not valid(plan):
                continue
            project = plan.args.get("project")
            target = _target(project) if project else None
            if project and target is None:
                if notice := projects.index_notice():
                    return plan, notice  # a cold inventory cannot verify a target yet
                continue
            candidates[plan.encode()] = (plan, f"Did you mean {verb} {rest}?", target)
    if len(candidates) != 1:
        return None
    plan, prompt, target = next(iter(candidates.values()))

    def approved():
        if target is not None:
            name = plan.args["project"]
            if _target(name) != target or not projects.available(target):
                return "That project changed. Please ask again."
            if session and session.resolve(name) is not None:
                return "Please say the full project name again."
        return tools.run(plan.name, plan.args, session)

    return plan, tools.Confirm(prompt, approved)


def _request_project(session):
    """An open request without a verified destination needs clarification."""
    from .intent import Intent
    return (Intent("open_terminal", {}), tools.Ask(
        "Which project should I open in a terminal?",
        lambda words: tools.terminal.open_terminal(words, _session=session), slot="project"))
