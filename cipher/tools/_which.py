"""Shared by the tools that work in a project. Not a tool itself."""
from typing import Callable

from .. import projects
from ..conversation import Conversation
from ..projects import Project
from . import Ask, Choice, Question, ToolError


def in_project(said: str, use: Callable[[Project], str | Question], *,
               prompt: str = "In which project?", allow_guess: bool = False,
               session: Conversation | None = None, active: list[Project] | None = None) -> str | Question:
    """Keep the caller's action and the candidate paths together across turns."""
    def answer(words: str) -> str | Question:
        try:
            return in_project(words.strip().rstrip(".!?"), use, prompt=prompt, allow_guess=allow_guess,
                              session=session, active=active)
        except ToolError as error:
            return Ask(f"{error} Which project should I use?", answer, slot="project")

    restart = Ask(prompt, answer, slot="project")
    if not said.strip():
        return restart
    if active is None and (notice := projects.index_notice()):
        return Ask(notice, answer, slot="project")
    found = session.resolve(said, active) if session else None
    description, hints = "", ()
    inventory = None
    if found is None:
        inventory = projects.known() if active is None else active
        indexed = isinstance(inventory, projects.Catalog)
        reference = {"this", "that", "its", "connected", "related"} & set(said.lower().split())
        focus = session.focus if session and reference else None
        if indexed and allow_guess:
            words = [w.lower() for w in projects._words(said)]
            found = inventory.lookup(words, fuzzy=False) if words and not focus else []
        else:
            found = projects.find(said, inventory)
        if not found and indexed and allow_guess:
            found = inventory.suggest(said, focus)
            if len(found) == 1:
                result = use(found[0])
                if isinstance(result, Question):
                    result.question = f"My closest match is {found[0].name}. {result.question}"
                return result
            if found:
                description = said
            elif focus or projects.RELATIVE.search(said):
                return restart
            else:
                found = projects.find(said, inventory)
        if not found and allow_guess:
            family = projects.related(said, inventory)
            if len(family) > 1:
                found, description = family, said
        if not found:
            if allow_guess and (guess := projects.closest(said, inventory)):
                result = use(guess)
                if isinstance(result, Question):
                    result.question = f"I heard {said.strip()}, and guessed {guess.name}. {result.question}"
                return result
            if session:
                return Ask(f"I don't know a project called {said}. Which project should I use?",
                           answer, slot="project")
            raise ToolError(f"I don't know a project called {said}.")
    if not found:
        return restart
    if len(found) == 1:
        return use(found[0])
    remember = None
    if session and allow_guess and not description:
        # Use the shared part of known names, never the user's raw transcription.
        family = " ".join(sorted(set.intersection(*(set(projects._words(p.name.lower())) for p in found))))
        if family:
            found = session.preferences(family, found)

            def remember(i):
                session.selection = (family, found[i].path)

    options = projects.distinguish(found)
    if isinstance(inventory, projects.Catalog):
        hints = tuple(f"{p.name} ({inventory.records[p.path].info.hint})" for p in options)

    def match(words: str) -> list[int]:
        hits = projects.refine(words, found, options)
        if hits or not isinstance(inventory, projects.Catalog) or not allow_guess:
            return hits
        ranked = {p.path for p in inventory.search(words, candidates={p.path for p in options})}
        return [i for i, p in enumerate(options) if p.path in ranked]

    return Choice(question=projects.which(options), options=tuple(p.name for p in options),
                  match=match, select=lambda i: use(options[i]), restart=restart,
                  suggest=allow_guess, description=description, hints=hints, on_explicit=remember)
