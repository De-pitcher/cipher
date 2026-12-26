"""Puts the user's technical words back the way they are spelled: "graph QL" is GraphQL.

Works on the text, so it helps with any speech engine. It only changes words that look almost
the same; "byte test" stays, because guessing further would damage ordinary sentences.
"""
import re
from difflib import SequenceMatcher

ALIKE = 0.83  # "Cypher" and "Cipher"
SHORTEST = 5  # shorter words resemble too many others, so they have to match exactly
WORD = re.compile(r"[^\W_]+")


def _letters(text: str) -> str:
    return "".join(WORD.findall(text)).lower()


def _same(heard: str, word: str) -> bool:
    if heard == word:
        return True
    return (min(len(heard), len(word)) >= SHORTEST and heard[0] == word[0] and abs(len(heard) - len(word)) <= 1
            and heard != word + "s" and SequenceMatcher(None, heard, word).ratio() >= ALIKE)


def fix(text: str, words: list[str]) -> str:
    targets = [(word, _letters(word), len(WORD.findall(word)) + 1) for word in words if _letters(word)]
    found = list(WORD.finditer(text))
    result, done, i = [], 0, 0
    while i < len(found):
        for size in range(min(3, len(found) - i), 0, -1):
            part = found[i:i + size]
            if any(text[a.end():b.start()] not in (" ", "-") for a, b in zip(part, part[1:])):
                continue  # never across a comma or a full stop
            heard = _letters(text[part[0].start():part[-1].end()])
            word = next((w for w, letters, most in targets if size <= most and _same(heard, letters)), None)
            if word:
                result += [text[done:part[0].start()], word]
                done, i = part[-1].end(), i + size - 1
                break
        i += 1
    return "".join(result) + text[done:]
