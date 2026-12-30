"""Extract bounded local search terms without running builds or storing source documents."""
import re
import tomllib
from dataclasses import dataclass
from pathlib import Path

from .discovery import Location, json_object, read
from . import profiles

LANGUAGES = {"package.json": "JavaScript", "tsconfig.json": "TypeScript", "pyproject.toml": "Python",
             "setup.py": "Python", "cargo.toml": "Rust", "go.mod": "Go", "composer.json": "PHP",
             "pubspec.yaml": "Dart", "pom.xml": "Java", "build.gradle": "Java", "build.gradle.kts": "Kotlin"}
FRAMEWORKS = {
    "fastapi": "backend", "django": "backend", "flask": "backend", "express": "backend",
    "@nestjs/core": "backend", "fastify": "backend", "laravel/framework": "backend",
    "spring-boot": "backend", "gin-gonic/gin": "backend", "actix-web": "backend",
    "react": "frontend", "next": "frontend", "vue": "frontend", "@angular/core": "frontend",
    "svelte": "frontend", "react-native": "mobile", "flutter": "mobile", "expo": "mobile",
}
ROLES = {
    "backend": {"backend", "api", "server", "endpoints", "requests", "rest", "graphql"},
    "frontend": {"frontend", "web", "browser", "website", "ui", "interface"},
    "mobile": {"mobile", "phone", "phones", "android", "ios"},
    "infrastructure": {"infrastructure", "deployment", "deployments", "provisioning", "terraform", "devops"},
}
NOISE = set("a an and app as at by for from i in is it of on one project repo that the this to use "
            "used with my which handles code service application version install setup development".split())


def terms(text: str) -> set[str]:
    # Index ordinary words, not links, assignments, email addresses or long identifiers.
    if re.search(r"(?i)\b(password|secret|token|api[_ -]?key|private key|bearer)\b", text):
        return set()
    text = re.sub(r"\S*(?:[:=@/\\]|\d{4})\S*", " ", text)
    return set(re.findall(r"\b[a-z]{2,22}\b", text.lower().replace("_", " "))) - NOISE


def roles(words: set[str]) -> set[str]:
    return {role for role, hints in ROLES.items() if words & hints}


def introduction(path: Path, filename="") -> str:
    """Short, filtered README prose for local retrieval and explicit project inquiries."""
    raw = (read(path / filename, 4096) if filename else
           read(path / "README.md", 4096) or read(path / "README.rst", 4096))
    return _introduction(raw)


def _introduction(raw: str) -> str:
    parts = []
    for line in raw.splitlines():
        if len(" ".join(parts)) >= 320:
            break
        if not line or line.startswith(("#", "!", "[", "<", " ", "|", "\x60", ">", "- ", "$")):
            continue
        line = line[:250]
        if not terms(line) or re.search(r"(?i)https?://|[@=\\]|\w{28,}|(?:api|access)[_ -]?key", line):
            continue
        words = re.sub(r"[*_\x60]", "", line).strip()
        if len(words.split()) >= 3:
            parts.append(words)
    return " ".join(parts)[:440]


def _identifier(value) -> str:
    if isinstance(value, str) and re.fullmatch(r"(?:@[\w.-]+/)?[\w.-]{1,72}", value):
        return value.casefold()
    return ""


def _origin(path: Path) -> str:
    # Extract a repo slug only. URLs can contain credentials.
    section = ""
    for line in read(path / ".git/config").splitlines():
        if line.strip().startswith("["):
            section = line.strip().lower()
        elif section == '[remote "origin"]' and re.match(r"\s*url\s*=", line):
            slug = line.strip().rstrip("/").rsplit("/", 1)[-1].removesuffix(".git")
            return _identifier(slug)
    return ""


@dataclass(frozen=True)
class Metadata:
    languages: tuple[str, ...] = ()
    frameworks: tuple[str, ...] = ()
    roles: tuple[str, ...] = ()
    keywords: tuple[str, ...] = ()
    package: str = ""
    origin: str = ""
    dependencies: tuple[str, ...] = ()
    kind: str = "project"
    variant: str = ""
    container: str = ""
    shared: tuple[str, ...] = ()
    docs: tuple[str, ...] = ()
    fingerprint: str = ""
    evidence: tuple[str, ...] = ()
    entrypoints: tuple[str, ...] = ()
    scripts: tuple[str, ...] = ()
    structure: tuple[str, ...] = ()
    features: tuple[str, ...] = ()
    confidence: str = "limited"
    purpose: str = ""
    purpose_source: str = ""

    @property
    def hint(self) -> str:
        # Only fixed vocabulary goes into the model, never README text or manifest instructions.
        return ", ".join((*self.roles, *self.languages, *self.frameworks))[:120]


def extract(item: Location) -> Metadata:
    languages = {LANGUAGES[name] for name in item.files if name in LANGUAGES}
    deps, keywords, frameworks = set(), set(), set()
    package = package_type = purpose = purpose_source = ""
    scripts = set()
    for name, actual in sorted(item.files.items()):
        path = item.path / actual
        if name.endswith((".csproj", ".sln", ".fsproj")):
            languages.add(".NET")
        if name.startswith("read"):
            raw = read(path, 4096)
            excerpt = profiles.summary(_introduction(raw), terms)
            if excerpt and (not purpose or name == "readme.md"):
                purpose, purpose_source = excerpt, actual
            for line in raw.splitlines():
                if line and not line.startswith(("!", "[", "<", "\x60", " ")) and len(keywords) < 32:
                    keywords.update(terms(line[:250]))
            continue
        if name in {"package.json", "composer.json"}:
            doc = json_object(path, 256 << 10)
        elif name in {"pyproject.toml", "cargo.toml"}:
            try:
                raw = tomllib.loads(read(path, 256 << 10))
            except (ValueError, RecursionError):
                continue
            doc = raw.get("project", raw.get("package", {}))
            if isinstance(raw.get("dependencies"), dict):
                deps.update(raw["dependencies"])
        else:
            if name in {"pubspec.yaml", "pom.xml", "go.mod", "build.gradle", "build.gradle.kts"}:
                content = read(path).lower()
                frameworks.update(f for f in FRAMEWORKS if f in content)
            continue
        if not isinstance(doc, dict):
            continue
        package = _identifier(doc.get("name")) or package
        if doc.get("type") == "library" or (name == "package.json" and doc.get("exports") and not doc.get("private")):
            package_type = "library"
        if name == "package.json" and isinstance(doc.get("scripts"), dict):
            scripts.update({"dev", "start", "serve"}.intersection(doc["scripts"]))
        if isinstance(doc.get("description"), str):
            keywords.update(terms(doc["description"][:500]))
            if not purpose:
                purpose = profiles.summary(doc["description"][:500], terms)
                if purpose:
                    purpose_source = actual
        for field in ("dependencies", "devDependencies", "require"):
            entries = doc.get(field)
            if isinstance(entries, dict):
                deps.update(entries)
            elif isinstance(entries, list):
                deps.update(re.split(r"[\s<>=!~\[]", d)[0] for d in entries if isinstance(d, str))
    deps = {_identifier(d) for d in deps} - {""}
    frameworks.update(deps.intersection(FRAMEWORKS))
    tags = roles(terms(item.path.name))
    tags.update(FRAMEWORKS[f] for f in frameworks)
    if "react-native" in frameworks:
        tags.discard("frontend")
    profile = profiles.evidence(item, package, package_type, scripts)
    if any(name.endswith(".aspx") for name in item.files):
        frameworks.add("ASP.NET")
    return Metadata(tuple(sorted(languages)), tuple(sorted(frameworks)), tuple(sorted(tags)),
                    tuple(sorted(keywords)[:64]), package, _origin(item.path) if item.marker == ".git" else "",
                    tuple(sorted(deps)[:256]), purpose=purpose, purpose_source=purpose_source, **profile)
