"""Spoken project resolution over an immutable-by-convention inventory snapshot."""
import re
from collections import Counter, defaultdict
from dataclasses import dataclass
from difflib import SequenceMatcher
from pathlib import Path

import numpy as np

from . import discovery, metadata
from .config import CONFIG
from .numbers import parse_number
from .spelling import name_pattern

_inventory = None
GOOD = 0.8     # how alike a misheard name must be, from 0 to 1
POSSIBLE = 0.65  # enough for a guess that the user gets to check
MARGIN = 0.08  # projects this close to the best one are too close to call
WORD_BREAK = re.compile(r"[\W_]+|(?<=[a-z0-9])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])")
RELATIVE = re.compile(r"\b(?:connected|related)\s+to\s+(?:this|that|it|the current)\b", re.I)


@dataclass(frozen=True)
class Project:
    name: str  # spoken, such as "Acme POS backend"
    path: Path


def _words(text: str) -> list[str]:
    return [w for w in WORD_BREAK.split(text) if w]


def _sound(name: str) -> str:
    """Equal for names that nobody can tell apart by ear."""
    return "".join(_words(name)).lower()


def _spoken(folder: str) -> str:
    # Speech engines may spell out capitals, which is right for "POS" but not "ENTERPRISE".
    return " ".join(w.lower() if w.isupper() and len(w) > 4 else w for w in _words(folder)) or folder


def _names(paths, settings: dict) -> list[Project]:
    count = Counter(p.name.lower() for p in paths)
    nicknamed = []
    for name, target in settings.get("nicknames", {}).items():
        for folder in settings["folders"] or [Path.home()]:
            path = Path(folder).expanduser().absolute() / Path(target).expanduser()
            if path in paths:
                nicknamed.append(Project(name, path))
                break
    taken = {_sound(p.name) for p in nicknamed}
    named = []
    for p in sorted(paths):
        owner = paths[p].workspace if isinstance(paths, dict) else ""
        if owner:
            label = f"{Path(owner).name} {p.name}"
        else:
            label = p.name if count[p.name.lower()] == 1 else f"{p.parent.name} {p.name}"
        named.append(Project(_spoken(label), p))
    return nicknamed + [p for p in named if _sound(p.name) not in taken]


def _grams(word: str) -> set[str]:
    return {word[i:i+2] for i in range(len(word) - 1)}


class Catalog(list):
    """Build name, token and relationship indexes once for each published revision."""
    PACK_AT = 1000

    def __init__(self, records, settings):
        super().__init__(_names(records, settings))
        self.records = records
        self.metadata_enabled = settings.get("metadata", True)
        self.semantic = None
        self.by_path = {p.path: p for p in self}
        self.labels = {p.path: p for p in distinguish(list(self.by_path.values()))}
        self.recent = sorted([p for p in _unique(self) if not records[p.path].workspace],
                             key=lambda p: records[p.path].changed, reverse=True)
        self.exact = defaultdict(list)
        self.tokens = defaultdict(set)
        self.grams = defaultdict(set)
        self.topics = defaultdict(set)
        self.attributes = defaultdict(set)
        self.links = defaultdict(set)
        self.dependents = defaultdict(set)
        self.variants = {}
        self.parts = {}
        packages, groups = defaultdict(set), defaultdict(set)
        for p in self:
            parts = [w.lower() for w in _words(p.name)]
            self.parts[p] = parts
            self.exact["".join(parts)].append(p)
            for token in parts:
                self.tokens[token].add(p)
            for gram in _grams("".join(parts)):
                self.grams[gram].add(p)
        for path, record in records.items():
            if path not in self.by_path:
                continue
            info = record.info
            if info.package:
                packages[info.package].add(path)
            if info.origin:
                groups["origin", info.origin].add(path)
            if info.container:
                groups["container", info.container].add(path)
                if info.fingerprint:
                    groups[info.container, info.fingerprint].add(path)
            if record.workspace:
                groups["workspace", record.workspace].update((path, Path(record.workspace)))
            keywords = set(info.keywords) | set(info.roles)
            for attr in (*info.languages, *info.roles, *info.frameworks):
                self.attributes[attr.lower()].add(path)
            for field in (info.package, info.origin, info.purpose, info.kind, info.variant, *info.features,
                          *info.languages, *info.frameworks):
                keywords.update(metadata.terms(field))
            for dep in info.dependencies:
                self.attributes[dep].add(path)
            for word in keywords:
                self.topics[word].add(path)
        self.groups = groups
        # At scale repeated tokens can match almost every project. Pack the
        # postings once per catalog and keep the original path/name tie break.
        self._packed = None
        if len(self) >= self.PACK_AT:
            self._ordered = sorted(self, key=lambda p: (p.path, p.name))
            ids = {p: i for i, p in enumerate(self._ordered)}
            self._packed = {gram: np.fromiter((ids[p] for p in group), dtype=np.int32)
                            for gram, group in self.grams.items()}
            self.grams.clear()
        for path, record in records.items():
            if path not in self.by_path:
                continue
            info = record.info
            if info.container and info.fingerprint and info.variant == "compiled":
                sources = [p for p in groups[info.container, info.fingerprint] if records[p].info.variant == "source"]
                if len(sources) == 1:
                    self.variants[path] = sources[0]
            for dep in record.info.dependencies:
                for target in packages.get(dep, ()):
                    if target != path:
                        self.links[path].add(target)
                        self.links[target].add(path)
                        self.dependents[target].add(path)
        self.recent = [p for p in self.recent if p.path not in self.variants]

    def neighbors(self, path: Path) -> set[Path]:
        record = self.records[path]
        connected = set(self.links.get(path, ()))
        for group in [("workspace", record.workspace or str(path)), ("origin", record.info.origin),
                      ("container", record.info.container)]:
            connected.update(self.groups.get(group, ()))
        return connected - {path}

    def shortlist(self, words: list[str]) -> list[Project]:
        """Avoid running edit distance against every installed project."""
        if len(self) <= 64:
            return self
        if self._packed is not None:
            votes = np.zeros(len(self._ordered), dtype=np.int32)
            for gram in _grams("".join(words)):
                ids = self._packed.get(gram)
                if ids is not None:
                    votes[ids] += 1
            order = np.argsort(-votes, kind="stable")[:64]
            return [self._ordered[i] for i in order if votes[i]]
        counts = Counter()
        for gram in sorted(_grams("".join(words))):
            counts.update(self.grams.get(gram, ()))
        return sorted(counts, key=lambda p: (-counts[p], p.path, p.name))[:64]

    def lookup(self, words: list[str], *, fuzzy: bool = True) -> list[Project]:
        sound = "".join(words)
        exact = _unique(self.exact.get(sound, []))
        if len(exact) == 1:
            return exact
        if exact:
            parents = {str(p.path) for p in exact}
            siblings = [p for p, parts in self.parts.items()
                        if self.records[p.path].workspace not in parents
                        and any("".join(parts[:i]) == sound for i in range(1, len(parts)))]
            return _unique(exact + siblings)
        hits = set.intersection(*(self.tokens.get(w, set()) for w in words))
        if hits:
            parents = {str(p.path) for p in hits}
            return _unique(sorted((p for p in hits if self.records[p.path].workspace not in parents),
                                  key=lambda p: p.path))
        if not fuzzy:
            return []
        return _alike(words, [(p, self.parts[p]) for p in self.shortlist(words)], GOOD)

    def suggest(self, description: str, focus: Project | None = None, *, recent=()) -> list[Project]:
        """Augment descriptions with one independent candidate. Preserve exact names,
        explicit filters, family constraints and scoped relationship queries."""
        if not focus and self.exact.get(_sound(description)):
            return _unique([self.labels[p.path] for p in self.exact[_sound(description)]])
        words = metadata.terms(description)
        # A descriptive phrase can contain a word from an unrelated folder.
        # Count independent pieces of evidence before applying name constraints.
        if not focus and not RELATIVE.search(description) and len(words) >= 2 and (
                re.search(r"\b(?:where|that|which|allows|lets|used for|to help)\b", description, re.I)
                or (len(words) >= 3 and not words & self.tokens.keys())):
            return self._description(description, words, recent)
        hits = self.search(description, focus)
        if focus or not self.semantic or RELATIVE.search(description):
            return hits
        if len(words) < 2 or words <= self.attributes.keys() or self.exact.get(_sound(description)):
            return hits
        best = self.semantic.best(description)
        if best is None or best not in self.labels or any(p.path == best for p in hits[:2]):
            return hits
        generic = set().union(*metadata.ROLES.values()) | self.attributes.keys()
        matched = {h.path for h in hits}
        # A leading name or explicit family plus technology is a constraint.
        # An incidental word in a sentence ("control my computer") is not.
        first = next(iter(_words(description.lower())), "")
        for word in (words - generic) if words & generic else {first}:
            names = {p.path for p in self.tokens.get(word, ())}
            if names & matched and best not in names:
                return hits
        # On a tie, prefer the semantic candidate when its description also
        # covers more of the actual words than any of the literal matches.
        def coverage(path):
            return sum(path in self.topics.get(w, ()) or
                       any(p.path == path for p in self.tokens.get(w, ())) for w in words)
        if len(hits) > 1 and coverage(best) > max(coverage(p.path) for p in hits[:2]):
            return _unique([self.labels[best], *hits])
        return _unique(hits[:2] + [self.labels[best]] + hits[2:])

    def _description(self, text, words, recent):
        """An isolated filename overlap is weak evidence in a spoken description."""
        noise = {"where", "does", "what", "allows", "lets", "using", "any", "find", "projects", "can"}
        words = (words - noise) | metadata.roles(words)
        features = defaultdict(set)
        for word in words:
            for p in self.tokens.get(word, ()):
                features[p.path].add(word)
            for p in self.topics.get(word, set()) | self.attributes.get(word, set()):
                features[p].add(word)
        best = self.semantic.best(text) if self.semantic else None
        if best in self.labels:
            features.setdefault(best, set())
        ranks = {}
        for path, evidence in features.items():
            info = self.records[path].info
            penalty = 0
            if (info.variant in {"compiled", "generated", "backup", "archived"} or "demo" in info.kind) and not (
                    {"demo", "sample", "sdk", "compiled", "generated", "backup", "archived"} & words):
                penalty = 1
            score = len(evidence) + (1.5 if best == path else 0) - penalty
            if score > 0:
                ranks[path] = score
        if not ranks:
            return []
        cutoff = max(ranks.values()) - .75
        paths = sorted((p for p in ranks if ranks[p] >= cutoff),
                       key=lambda p: (-ranks[p], p not in recent, -self.records[p].changed, p))
        return [self.labels[p] for p in paths]

    def search(self, description: str, focus: Project | None = None, *,
               candidates: set[Path] | None = None) -> list[Project]:
        """Rank explicit family names ahead of roles and local manifest/README terms."""
        if focus and focus.path not in self.records:
            return []
        if relation := RELATIVE.search(description):
            if not focus:
                return []
            # In "backend connected to this frontend", frontend describes the
            # current project. Only the requested side should influence ranking.
            description = description[:relation.start()]
        description = re.sub(r"\b(?:[a-z]\.\s*){2,}", lambda m: _sound(m[0]) + " ", description.lower())
        words = metadata.terms(re.sub(r"\b(back|front) end\b", r"\1end", description))
        # A technology query is a filter. A folder named after its framework
        # must not crowd out other projects that use that same framework.
        if words and words <= self.attributes.keys() and not focus:
            paths = set.intersection(*(self.attributes[w] for w in words))
            if candidates is not None:
                paths &= candidates
            ranked = sorted(paths, key=lambda p: (-self.records[p].changed, p))
            return [self.labels[p] for p in ranked]
        roles = metadata.roles(words)
        # A family name is a boundary. An unrelated project called "Mobile" must
        # never outrank the mobile member of a family just because its name is short.
        generic = set().union(*metadata.ROLES.values()) | self.attributes.keys()
        scope = candidates
        for word in words - generic:
            hits = {p.path for p in self.tokens.get(word, ()) if candidates is None or p.path in candidates}
            if hits:
                scope = hits if scope is None else scope & hits
        scores = Counter()
        for word in words | roles:
            for path in {p.path for p in self.tokens.get(word, ())}:
                scores[path] += 5
            for path in self.attributes.get(word, ()):
                scores[path] += 4
            if word not in generic:
                for path in self.topics.get(word, ()):
                    scores[path] += 1
        if scope is not None:
            scores = Counter({p: scores[p] for p in scope if p in scores})
        for path in list(scores):
            owner = self.records[path].workspace
            if owner and scores.get(Path(owner), 0) >= scores[path]:
                del scores[path]
        if focus:
            family = metadata.terms(focus.path.name) - set().union(*metadata.ROLES.values())
            connected = self.neighbors(focus.path)
            for path in list(scores):
                if path == focus.path:
                    del scores[path]
                elif path in connected:
                    scores[path] += 8
                elif family.intersection(_words(path.name.lower())):
                    scores[path] += 4
                else:
                    del scores[path]
        if not scores:
            return []
        best = max(scores.values())
        ranked = sorted(scores, key=lambda path: (-scores[path], -self.records[path].changed, path))
        return [self.labels[path] for path in ranked if path in self.labels and scores[path] >= best - 1]


def index_notice() -> str:
    """Explain an empty snapshot while the first background scan is pending."""
    if _inventory is not None and not _inventory.catalog:
        if _inventory.error:
            return "I couldn't refresh the project index. Check the console for details."
        if _inventory.worker and not _inventory.ready.is_set():
            return "I'm still finding projects. Try again in a few seconds."
    return ""


def known() -> list[Project]:
    if _inventory is not None:
        return _inventory.catalog
    # Embedders and tests without the application's background worker.
    settings = CONFIG["projects"]
    paths = {item.path: item for item in discovery.discover(settings, discovery.roots(settings))}
    return _names(paths, settings)


def available(path: Path) -> bool:
    if _inventory is not None:
        return _inventory.available(path)
    return any(p.path == path for p in known())


def recent() -> list[Project]:
    """Each project once, the most recently used first."""
    if _inventory is not None:
        return _inventory.catalog.recent

    def changed(project: Project) -> float:
        try:
            return (project.path / ".git").stat().st_mtime  # git touches it on most commands
        except OSError:
            return 0
    return sorted(_unique(known()), key=changed, reverse=True)


def find(said: str, inventory: list[Project] | None = None) -> list[Project]:
    """The projects a spoken name may mean: one if it is clear, several if the user has to
    choose, none if nothing fits."""
    words = [w.lower() for w in _words(said)]
    if not words:
        return []
    inventory = known() if inventory is None else inventory
    if isinstance(inventory, Catalog):
        return inventory.lookup(words)
    projects = [(p, [w.lower() for w in _words(p.name)]) for p in inventory]
    sound = "".join(words)
    exact = _unique([p for p, name in projects if "".join(name) == sound])
    if len(exact) > 1:
        # Two identical spoken names aren't enough to identify a folder. Include
        # siblings such as "Shop POS backend" so "the back end" can resolve the tie.
        siblings = [p for p, name in projects
                    if any("".join(name[:i]) == sound for i in range(1, len(name)))]
        return _unique(exact + siblings)
    if exact:
        return exact
    partial = [p for p, name in projects if set(words) <= set(name)]
    if partial:
        return _unique(partial)
    return _alike(words, projects, GOOD)


def related(said: str, inventory: list[Project]) -> list[Project]:
    """Retrieve a small family by shared name tokens before interpreting a description."""
    words = {w.lower() for w in _words(said) if len(w) >= 3}
    if len(words) < 2:
        return []
    scores = [(p, len(words.intersection(_words(p.name.lower())))) for p in inventory]
    best = max((score for _, score in scores), default=0)
    return _unique([p for p, score in scores if score == best]) if best else []


def closest(said: str, inventory: list[Project] | None = None) -> Project | None:
    """A guess for a name that find() doesn't know. Ask the user before acting on it."""
    inventory = known() if inventory is None else inventory
    if isinstance(inventory, Catalog):
        inventory = inventory.shortlist([w.lower() for w in _words(said)])
    projects = [(p, [w.lower() for w in _words(p.name)]) for p in inventory]
    alike = _alike([w.lower() for w in _words(said)], projects, POSSIBLE)
    if not alike:
        # Only the confirmed launch flow can use this weaker evidence.
        sound = _sound(said)
        alike = _unique([p for p, parts in projects
                         if re.fullmatch(name_pattern("".join(parts)), sound)])
    return alike[0] if len(alike) == 1 else None


def _alike(words: list[str], projects: list[tuple[Project, list[str]]], enough: float) -> list[Project]:
    scores = [(_likeness(words, name), p) for p, name in projects] if words else []
    best = max((score for score, _ in scores), default=0)
    return _unique([p for score, p in scores if score >= best - MARGIN]) if best >= enough else []


def _likeness(said: list[str], name: list[str]) -> float:
    """Whole against whole for "back end" and "backend", or word by word for part of a name."""
    def ratio(a: str, b: str) -> float:
        return SequenceMatcher(None, a, b).ratio()
    return max(ratio("".join(said), "".join(name)),
               sum(max(ratio(s, n) for n in name) for s in said) / len(said))


def _unique(projects: list[Project]) -> list[Project]:
    return list({p.path: p for p in reversed(projects)}.values())[::-1]


def distinguish(matches: list[Project]) -> list[Project]:
    """Give colliding names audible labels, also used in the task read-back."""
    counts = Counter(_sound(p.name) for p in matches)
    result = []
    for p in matches:
        label = p.name
        if counts[_sound(label)] > 1:
            label = _spoken(p.path.name.replace("-", " dash ").replace("_", " underscore "))
        result.append(Project(label, p.path))
    counts = Counter(_sound(p.name) for p in result)
    return [Project(f"{p.name} in {_spoken(p.path.parent.name)}, option {i}", p.path)
            if counts[_sound(p.name)] > 1 else p for i, p in enumerate(result, 1)]


def which(options: list[Project]) -> str:
    names = [p.name for p in options]
    if len(names) > 3:
        return f"{len(names)} projects fit that, including {', '.join(names[:2])} and {names[2]}. Which one? Say more for others."
    return f"Which one: {', '.join(names[:-1])} or {names[-1]}?"


DELEGATED = {"pick one", "choose one", "either", "either one", "any one", "you choose", "you pick"}


def refine(said: str, matches: list[Project], options: list[Project]) -> list[int]:
    """Resolve a follow-up within the original choices, never a fresh global search."""
    words = said.strip().rstrip(".,!?").lower().removesuffix(" please")
    if words in DELEGATED:
        return [0]
    words = re.sub(r"^(?:the one with |the |i meant |i mean |with |a |an )+", "", words)
    words = re.sub(r" (?:one|project|folder)$", "", words)
    number = re.sub(r"^(option|number) ", "", words)
    ordinal = {"first": 1, "second": 2, "third": 3}
    n = ordinal.get(number) or parse_number(number)
    if n is not None:
        return [int(n) - 1] if n == int(n) and 1 <= n <= len(matches) else []
    sound = _sound(words)
    if not sound:
        return []
    # A complete offered label outranks a shared prefix. Preserve a genuine
    # collision, including projects that sound alike after normalization.
    exact = [i for i, (p, label) in enumerate(zip(matches, options))
             if sound in {_sound(p.name), _sound(label.name)}]
    if exact:
        return exact
    # Word boundaries matter: "api" must not select "capital". Joining adjacent
    # words lets "back end" match "backend" and "P. O. S." match "POS".
    hits = set()
    for i, (project, option) in enumerate(zip(matches, options)):
        for name in (project.name, option.name):
            parts = _words(name.lower())
            if any(sound == "".join(parts[a:b]) for a in range(len(parts)) for b in range(a + 1, len(parts) + 1)):
                hits.add(i)
    if hits:
        return sorted(hits)
    names = [(p, _words(p.name.lower())) for p in matches]
    alike = _alike(_words(words), names, GOOD)
    return [matches.index(p) for p in alike]
