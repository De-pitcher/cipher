"""Questions about indexed projects. Resolve references within the current snapshot."""
import re
from pathlib import Path

from . import projects

COMPARE = re.compile(r"^(?:compare|what(?:'s| is| are) the differences? between|tell me about|describe|"
                     r"where (?:is|are)|what (?:does|do|are|is|about)) (.+?)(?: do| does| do exactly)?$", re.I)
REFERENCE = re.compile(r"\b(?:both|these|those|they|them|it|its|their|that|either|other one|first|second|third|latter|former|"
                       r"this project|the (?:project|source|compiled|demo)|which (?:one|of them))\b")
ORDINALS = {"first": 0, "former": 0, "second": 1, "latter": 1, "third": 2}


def remember(session, found, *, search=False, keep_comparison=False):
    if session:
        session.mention(found)
        session.subjects = tuple(p.path for p in found)
        if session.file_set and session.subjects != (session.file_set.project.path,):
            session.file_set = None
        if not keep_comparison:
            session.comparison = session.subjects if len(found) > 1 else ()
        if search:
            session.search_results = session.subjects
        session.discussed = found[0] if len(found) == 1 else None
        session.last_topic = "project"


def _names(items):
    return " and ".join(p.name for p in items)


def _readme(info):
    return [n for n in info.docs if n.casefold().startswith("read")]


def _kind(info):
    noun = ("an " if info.kind.startswith("SDK") or info.kind[0].lower() in "aeiou" else "a ") + info.kind
    if info.variant == "source":
        return f"the source code for {noun}"
    if info.variant == "compiled":
        return f"the compiled distribution of {noun}"
    if info.variant:
        article = "an" if info.variant[0] in "aeiou" else "a"
        return f"{article} {info.variant} {info.kind}"
    return noun


def _pair(items, catalog):
    if len(items) != 2:
        return None
    for compiled, source in (items, items[::-1]):
        if catalog.variants.get(compiled.path) == source.path:
            return compiled, source


def describe(catalog, items, *, purpose=True):
    pair = _pair(items, catalog)
    if pair:
        compiled, source = pair
        info = catalog.records[source.path].info
        kind = ("ASP.NET " if "ASP.NET" in info.frameworks else "") + info.kind
        explanation = (f"{source.name} contains the source code and {compiled.name} is the compiled "
                       f"distribution of the same {kind}. Their project definitions match.")
        if purpose and info.features:
            explanation += " The source includes pages for " + ", ".join(info.features[:3]) + "."
        return explanation
    parts = []
    for p in items:
        record = catalog.records[p.path]
        info = record.info
        if not catalog.metadata_enabled:
            parts.append(f"I found {p.name}. Project content indexing is off.")
            continue
        if record.workspace:
            parts.append(f"{p.name} belongs to {Path(record.workspace).name}.")
        if info.kind == "project" and info.confidence == "limited":
            parts.append(f"I found {p.name} using {record.marker}. Its purpose is unverified.")
        else:
            parts.append(f"{p.name} appears to be {_kind(info)}.")
        if purpose and info.purpose:
            label = "README" if info.purpose_source.lower().startswith("read") else info.purpose_source
            parts.append(f"Its {label} says, {info.purpose.rstrip('.')}.")
        elif purpose and info.features:
            parts.append("Its pages include " + ", ".join(info.features[:3]) + ".")
        elif info.hint:
            parts.append(f"I found {info.hint}.")
        elif purpose and info.kind not in {"project", "demo", "SDK demo"}:
            parts.append("I couldn't establish its purpose from the indexed files.")
    return " ".join(parts)


def _docs(catalog, items):
    missing, reports, shared = [], [], set()
    for p in items:
        info = catalog.records[p.path].info
        direct = _readme(info)
        if direct:
            reports.append(f"{p.name} has {direct[0]}.")
        else:
            missing.append(p)
        if info.container and info.shared:
            shared.add((info.container, info.shared))
    if missing:
        if len(items) == len(missing) == 2:
            reports.append("Neither folder has a local README.")
        else:
            reports.append(f"I found no local README for {_names(missing)}.")
    for parent, files in sorted(shared):
        ordered = sorted(files, key=lambda s: not s.casefold().startswith("read"))
        label = "The containing folder" if len(shared) == 1 else Path(parent).name
        reports.append(f"{label} has {ordered[0]}.")
    return " ".join(reports)


def _dependency(catalog, items):
    notes = []
    for p in items:
        info = catalog.records[p.path].info
        users = [catalog.labels[q] for q in sorted(catalog.dependents.get(p.path, ()))]
        if users:
            verb = "lists" if len(users) == 1 else "list"
            notes.append(f"{_names(users[:3])} {verb} the package {info.package} as a dependency.")
    if not notes:
        notes.append("I found no indexed manifest linking " + ("them" if len(items) > 1 else "it")
                     + " as a dependency. Other uses are unverified.")
    return " ".join(notes)


def _entry(catalog, p):
    info = catalog.records[p.path].info
    if info.scripts:
        return f"The package manifest for {p.name} defines the {info.scripts[0]} script."
    if info.entrypoints:
        return f"I found {info.entrypoints[0]} as a likely entry point for {p.name}."
    return f"I couldn't verify a startup command for {p.name}."


def _requires(catalog, p):
    packages = catalog.records[p.path].info.dependencies
    if not packages:
        return f"I couldn't verify any dependencies for {p.name} from the indexed manifests."
    extra = f" and {len(packages) - 4} others" if len(packages) > 4 else ""
    return f"{p.name} lists " + ", ".join(packages[:4]) + extra + "."


def _exact(catalog, words):
    name = re.sub(r"^(?:the |my )| (?:project|folder|repo)$", "", words.strip())
    paths = dict.fromkeys(p.path for p in catalog.exact.get(projects._sound(name), ()))
    if len(paths) == 1:
        return catalog.labels[next(iter(paths))]
    return None


def _named(catalog, query):
    match = COMPARE.fullmatch(query)
    subject = match[1] if match else re.sub(r"^(?:does|do|is|are|has|have|how (?:can|do) i (?:start|run|launch)) ", "", query)
    subject = re.sub(r" depend on$| (?:have|has) (?:a )?(?:read ?me|documentation|docs).*|"
                     r" (?:a project or )?(?:an? |the )?(?:dependency|standalone project|library|demo)$", "", subject)
    item = _exact(catalog, subject)
    if item:
        return [item]
    pieces = re.split(r" (?:and|versus|vs|with) ", subject)
    if len(pieces) in (2, 3):
        resolved = [_exact(catalog, name) for name in pieces]
        if all(resolved):
            return list(dict.fromkeys(resolved))
        if any(resolved):
            return []  # never silently answer half a comparison
    return None


def answer(query, catalog, session):
    """None means this is not a grounded project question. Never execute project text."""
    query = query.casefold().strip()
    items = _named(catalog, query)
    explicit = bool(items)
    if items == []:
        return "I couldn't identify every project in that comparison. Please say both names."
    if not items:
        if not session or not (REFERENCE.search(query) or query == "how do you know"):
            return None
        subjects = session.search_results if re.search(r"\bresults?\b", query) else session.subjects
        if re.search(r"\b(?:both|them|they|either|their)\b", query) and session.comparison:
            subjects = session.comparison
        if "other one" in query and (len(session.comparison) != 2 or len(subjects) != 1):
            return "Please say the name of the project you mean."
        if not subjects and session.focus:
            subjects = (session.focus.path,)
        if not subjects:
            return None
        if not all(path in catalog.labels for path in subjects):
            return "One of the projects is no longer indexed. Please name the project again."
        items = [catalog.labels[path] for path in subjects]
        if ordinal := re.search(r"\b(first|second|third|former|latter)\b", query):
            idx = ORDINALS[ordinal[1]]
            options = subjects if "result" in query else session.comparison or subjects
            if idx >= len(options) or options[idx] not in catalog.labels:
                return "I don't have that option. Please say the project name."
            items = [catalog.labels[options[idx]]]
        elif "other one" in query and len(session.comparison) == 2 and len(items) == 1:
            items = [catalog.labels[p] for p in session.comparison if p in catalog.labels and p != items[0].path]
            if len(items) != 1:
                return "I couldn't identify the other project. Please say the name."
        elif not _pair(items, catalog) and len(items) > 1 and re.search(r"\b(?:it|that)\b", query) and not re.search(
                r"\b(?:both|them|they|either)\b", query):
            return "Which project do you mean? " + _names(items[:3]) + "?"
    if not items or len(items) > 5:
        return "Please narrow it down to a few project names."
    if any(not projects.available(p.path) for p in items):
        return "One of those folders is no longer available."
    remember(session, items, keep_comparison=not explicit)
    if not catalog.metadata_enabled:
        return "Project content indexing is off. I can only verify project names and folders."
    if any(not catalog.records[p.path].info.evidence for p in items):
        return "I'm updating the project descriptions. Please ask again in a moment."
    if re.search(r"\b(?:read ?me|documentation|docs)\b", query):
        result = _docs(catalog, items)
        if re.search(r"\b(?:what|purpose|exactly|do they do)\b", query):
            result += " " + describe(catalog, items)
        return result
    if re.search(r"\bdepend on\b|(?:its|their|the project'?s) dependencies\b", query):
        return " ".join(_requires(catalog, p) for p in items)
    if re.search(r"\b(?:dependenc(?:y|ies)|standalone|library|libraries)\b", query):
        return describe(catalog, items, purpose=False) + " " + _dependency(catalog, items)
    if re.search(r"\bentry point\b|^how (?:can|do) i (?:start|launch|run)\b", query):
        return " ".join(_entry(catalog, p) for p in items)
    if re.search(r"\b(?:why|evidence|confidence|how do you know)\b", query):
        return " ".join(f"For {p.name} I found {', '.join(catalog.records[p.path].info.evidence)}. "
                        f"Confidence is {catalog.records[p.path].info.confidence}." for p in items)
    if re.search(r"\b(?:where|location|located)\b", query):
        return " ".join(f"{p.name} is in {p.path.parent.name}." for p in items)
    return describe(catalog, items)
