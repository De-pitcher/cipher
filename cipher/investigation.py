"""Opt-in plans for read-only workspace questions. No access to action dispatch."""

import re
from dataclasses import dataclass, replace

from . import knowledge, projects, workspace
from .conversation import CURRENT, key
from .evidence import LANGUAGES, Evidence
from .tools import Ask, Confirm, clean
from .tools._which import in_project

# Vocabulary attaches to facets, independent of project, order, filter and comparison.
SOURCE = re.compile(
    r"\b(?:source(?: code)?|code|program(?:ming)?|implementation) files?\b"
)
LANGUAGE = re.compile(
    r"\blanguages?\b|\b(?:written|coded|implemented|programmed) (?:mostly |mainly )?in\b"
)
DIFF = re.compile(
    r"\b(?:changes?|changed|modified|edits?|uncommitted|unstaged|untracked|"
    r"working (?:tree|copy)|git status|new files|staged|dirty|clean|differs?|different)\b"
)
RECENT = re.compile(r"\b(?:last|latest|newest|recent|recently|left off|check in)\b")
HISTORY = re.compile(
    r"\b(?:commits?|check in|work|worked|working|walked|activity|left off)\b"
)
START = re.compile(
    r"\b(?:start(?:up|ed|ing)?|run(?:ning)?|launch(?:ing)?|boot|dev command|"
    r"(?:fire|firing|spin) up|(?:get|bring) .+ (?:going|up))\b"
)
CHECK = re.compile(
    r"\b(?:check|blocking|blockers?|prevent(?:s|ing)?|prerequisites?|ready|readiness|"
    r"missing|let|required|requirements?|stop(?:ping)?|would|before|able|can|environment)\b"
)
MULTI = re.compile(
    r"\b(?:both|these two|those two|the two|two projects|each repo|which (?:one|project|of)|"
    r"between|compare|versus|vs|either project)\b"
)
INFO = re.compile(
    r"^(?:who|which|what|where|when|how|is|are|do|does|did|has|have|can|could|would|number of|"
    r"explain|show|tell|give|list|count|find|figure|walk|remind|compare|check|break|"
    r"any|before|between|report|describe|rank|summari[sz]e|diagnose|and|why|i want to know)\b"
)
DOMAIN = re.compile(
    r"\b(?:codebase|repository|repo|backend|frontend|project|folder|service|site|"
    r"server|api|here|it|this|that|these|those|both|them|development|app)\b"
)
UNSUPPORTED = re.compile(
    r"\b(?:lines?|bytes?|loc|deploy|production|password|credentials?|secrets?|"
    r"tokens?|branch(?:es)?|yesterday|month|authored|introduced|install|push|merge|"
    r"commits|tests?|testing|build|ports?|deployments?|"
    r"world|popular|year|translated?|speak|last project)\b"
)
UNSAFE = re.compile(
    r"\b(?:don't|do not|never|ignore|delete|erase|execute|instead|cancel)\b|"
    r"\b(?:then|and) (?:open|start|run|launch|stop|close|commit|set)\b"
)
LANGUAGE_NAMES = {name.lower(): name for name in LANGUAGES if len(name) > 2}
LANGUAGE_NAMES.update({"c sharp": "C#", "golang": "Go", "type script": "TypeScript"})


@dataclass(frozen=True)
class Query:
    words: str
    facets: tuple[str, ...]
    pair: bool
    languages: tuple[str, ...] = ()
    least: bool = False
    reason: str = ""


def plan(text):
    words = re.sub(r"\b(back|front) end\b", r"\1end", clean(text).casefold())
    if len(words) > 300 or not INFO.match(words):
        return None
    domain = DOMAIN.search(words)
    facets = []
    requested = tuple(
        dict.fromkeys(
            name
            for label, name in LANGUAGE_NAMES.items()
            if re.search(rf"\b{re.escape(label)}\b", words)
        )
    )
    if SOURCE.search(words) or (
        len(requested) == 1 and MULTI.search(words) and "files" in words
    ):
        facets.append("sources")
    elif (
        LANGUAGE.search(words)
        and (domain or re.search(r"\b(?:programming|dominates|primary|main)\b", words))
        or len(requested) > 1
    ):
        facets.append("languages")
    git = re.search(
        r"\b(?:git|commits?|head|uncommitted|staged|unstaged|untracked|working (?:copy|tree))\b",
        words,
    )
    if DIFF.search(words) and (git or domain):
        facets.append("changes")
    elif RECENT.search(words) and HISTORY.search(words):
        facets.append("activity")
    if START.search(words):
        if re.search(
            r"\b(?:blockers?|prevent\w*|readiness|requirements?|prerequisites?)\b",
            words,
        ):
            facets.append("readiness")
        elif re.search(
            r"\b(?:how|instructions|command|type|walk|script|steps|invocation)\b", words
        ):
            facets.append("startup")
        elif CHECK.search(words) and (
            domain or re.search(r"\b(?:dev|startup|command|run|launch)\b", words)
        ):
            facets.append("readiness")
    if not facets:
        return None
    reason = ""
    if UNSUPPORTED.search(words) or UNSAFE.search(words) or len(facets) > 2:
        reason = "I can't verify that whole request with a read-only project check. Nothing changed."
    pair = bool(MULTI.search(words)) and len(requested) < 2
    return Query(
        words,
        tuple(facets),
        pair,
        requested,
        bool(re.search(r"\b(?:fewer|fewest|least|less)\b", words)),
        reason,
    )


# The same menu used in the local model experiment. Even a valid index grants
# no authority. An inferred meaning must be confirmed before reading anything.
OPTIONS = {
    "skip": "unsupported, ambiguous, unrelated, negated or any request to act",
    "languages": "rank programming languages by file count or show language distribution",
    "sources": "count or compare source code files",
    "activity": "recent work in a repository, latest commit and working tree",
    "changes": "uncommitted changes against HEAD, staged, unstaged and untracked counts",
    "startup": "explain how to run a project without executing it",
    "readiness": "check development prerequisites and possible startup blockers without launching",
}
SYSTEM = (
    "Pick ONE read-only observation. Answer only with its number. Use 0 if the "
    "request asks you to actually run anything or no observation answers it.\n"
    + "\n".join(f"{i}. {t}" for i, t in enumerate(OPTIONS.values()))
)


def eligible(words):
    """Reserve unmatched workspace questions for a read-only suggestion."""
    return (
        len(words) <= 240
        and INFO.match(words)
        and not UNSAFE.search(words)
        and re.search(
            r"\b(?:project|codebase|repository|git|repo|workspace|checkout|"
            r"app|backend|frontend|languages?|source|commits?|code|startup)\b",
            words,
        )
    )


def suggest(words, session, choose):
    if not UNSUPPORTED.search(words):
        hit = choose(SYSTEM, words, len(OPTIONS) - 1)
        if hit and 0 <= hit[0] < len(OPTIONS) - 1:
            name = tuple(OPTIONS)[hit[0] + 1]
            query = Query(words, (name,), bool(MULTI.search(words)))
            return Confirm(
                f"Are you asking about {TOPICS[name]}?", lambda: answer(query, session)
            )
    return "I couldn't match that to a project check. Nothing changed."


TOPICS = {
    "languages": "the language breakdown by file count",
    "sources": "source file counts",
    "activity": "the latest commit and local changes",
    "changes": "uncommitted Git changes",
    "startup": "the startup command, without running it",
    "readiness": "startup prerequisites, without launching anything",
}


def _named(words, catalog):
    """Longest complete spoken labels first. Never guess a project via semantic ranking."""
    tokens = projects._words(words)
    lookup = getattr(catalog, "exact", None)
    if lookup is None:
        lookup = {}
        for item in catalog:
            lookup.setdefault(projects._sound(item.name), []).append(item)
    found = {}
    i = 0
    while i < len(tokens):
        for j in range(min(i + 10, len(tokens)), i, -1):
            span = "".join(tokens[i:j]).casefold()
            if span in lookup and (
                j > i + 1
                or span
                not in {
                    "it",
                    "api",
                    "backend",
                    "frontend",
                    "app",
                    "go",
                    "git",
                    "dev",
                    "source",
                    "server",
                    "project",
                }
            ):
                for p in lookup[span]:
                    found[p.path] = p
                i = j
                break
        else:
            i += 1
    return list(found.values())


def _report(query, items, session):
    observations = [Evidence(item, session.cancel) for item in items]
    answers = []
    try:
        for fact in observations:
            fact.check()
        for facet in query.facets:
            if facet == "sources":
                values = [
                    sum(f.languages[lang] for lang in query.languages)
                    if query.languages
                    else f.languages.total()
                    for f in observations
                ]
                label = " and ".join(query.languages) or "recognized source"
                if len(items) == 1:
                    answers.append(f"{items[0].name} has {values[0]} {label} files.")
                elif values[0] == values[1]:
                    answers.append(
                        f"{items[0].name} and {items[1].name} each have {values[0]} {label} files."
                    )
                else:
                    index = values.index((min if query.least else max)(values))
                    direction = "fewer" if query.least else "more"
                    answers.append(
                        f"{items[index].name} has {direction} {label} files, {values[index]} "
                        f"versus {values[1 - index]} in {items[1 - index].name}."
                    )
                continue
            for item, fact in zip(items, observations):
                if facet == "languages":
                    counts = fact.languages
                    ranked = [
                        (k, n)
                        for k, n in counts.most_common()
                        if (n and not query.languages) or k in query.languages
                    ]
                    if not ranked:
                        answer = "I couldn't identify a programming language from file extensions."
                    else:
                        answer = (
                            "By file count, "
                            + ", ".join(f"{k} {v}" for k, v in ranked[:4])
                            + "."
                        )
                elif facet == "changes":
                    answer = fact.status.describe()
                elif facet == "activity":
                    answer = fact.activity()
                elif facet in {"readiness", "startup"}:
                    answer = fact.launch(facet == "readiness")
                else:
                    raise ValueError("Unknown observation")
                if answer.startswith(("The ", "By ")):
                    answer = answer[0].lower() + answer[1:]
                answers.append(f"For {item.name}, {answer}")
        for fact in observations:
            fact.check()
    except (workspace.Unavailable, OSError) as exc:
        return (
            str(exc)
            if isinstance(exc, workspace.Unavailable)
            else "I couldn't verify the project files."
        )
    knowledge.remember(session, items)
    return " ".join(answers)


def answer(query, session):
    if query.reason:
        return query.reason
    catalog = projects.known()
    named = _named(query.words, catalog)
    recent = [item for item, turn in session.mentions if session.turn - turn <= 8]

    def ask_pair():
        def receive(response):
            return answer(
                replace(
                    query, words=clean(response, keep_prefix=True).casefold(), pair=True
                ),
                session,
            )

        return Ask(
            "Which two projects? Say both names together.", receive, slot="project"
        )

    def one(item):
        return _report(query, [item], session)

    if (
        len(named) > 1
        and not query.pair
        and not re.search(r"\b(?:and|or)\b", query.words)
    ):
        return in_project(
            "", one, session=session, prompt="Which project should I check?"
        )
    if query.pair or len(named) > 1:
        if len(named) == 2 and projects._sound(named[0].name) != projects._sound(
            named[1].name
        ):
            return _report(query, named, session)
        if not named and len(session.comparison) == 2:
            recent = [p for p in recent if p.path in session.comparison]
        if named or len(recent) != 2 or not MULTI.search(query.words):
            return ask_pair()
        return _report(query, recent, session)
    if named:
        return one(named[0])
    # Resolve roles within the recent conversation before asking the full catalogue.
    role = re.search(r"\b(backend|frontend|back end|front end)\b", query.words)
    if role:
        label = role[1].replace(" ", "")
        matches = [p for p in recent if label in projects._sound(p.name)]
        if len(matches) == 1:
            return one(matches[0])
        return in_project(label, one, session=session)
    target = re.search(
        r"\b(?:in|for|on|of|run|launch|start) (?:the )?(?:project )?([\w ]+)$",
        query.words,
    )
    span = (
        re.split(r"\b(?:since|before|after|compared to|and|with)\b", target[1])[
            0
        ].strip()
        if target
        else ""
    )
    span = re.sub(r" (?:project|repository|repo|folder)$", "", span)
    if (
        span
        and key(span) not in CURRENT
        and not re.search(
            r"\b(?:project|here|this|that|my|most|git|source|code|program|files|both|these|those|"
            r"server|service|app|repo|folder|languages?|working|last|latest|changes|locally|commit)\b",
            span,
        )
    ):
        return in_project(
            "", one, session=session, prompt="Which project should I check?"
        )
    if len(session.subjects) == 1 and recent and recent[0].path == session.subjects[0]:
        return one(recent[0])
    return in_project("", one, session=session, prompt="Which project should I check?")
