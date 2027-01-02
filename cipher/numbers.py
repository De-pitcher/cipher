"""Numbers, durations and levels as people say them and speech-to-text writes them.

Everything here is strict: text that is not fully understood gives None, never a guess.
"""
import re


def intact(raw: str, cleaned: str, *, duration: bool = False) -> bool:
    """Check numeric evidence before punctuation removal can change its meaning.

    Used only for quantity-bearing operations. A decimal or a hyphen before a
    time unit is meaningful, as is a percent unit separated by a space.
    """
    suffix = r"(?:-?(?:hours?|hrs?|minutes?|mins?|seconds?|secs?))?" if duration else r"%?"
    values = []
    for token in raw.split():
        if re.search(r"\d", token):
            match = re.fullmatch(r"([0-9]+(?:\.[0-9]+)?)" + suffix + r"[.!?,]?", token, re.I)
            if not match:
                return False
            values.append(match[1])
        elif re.fullmatch(r"[^\w\s]+", token):
            if duration or not re.fullmatch(r"%[.!?,]?", token):
                return False
    return values == re.findall(r"\d+(?:\.\d+)?", cleaned)

ONES = {w: i for i, w in enumerate(
    "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen "
    "fifteen sixteen seventeen eighteen nineteen".split())} | {"a": 1, "an": 1}
TENS = {w: i * 10 for i, w in enumerate(
    "twenty thirty forty fifty sixty seventy eighty ninety".split(), start=2)}
HALF = {"half", "a half", "half a", "half an"}

SECONDS = {"hour": 3600, "hr": 3600, "minute": 60, "min": 60, "second": 1, "sec": 1}
DURATION_PART = re.compile(
    r"(?:and )?(?P<count>.+?) ?(?P<unit>hour|hr|minute|min|second|sec)s?\b(?P<half> and a half\b)? ?")


def _normal(text: str) -> str:
    return " ".join(re.sub(r"(?<=[a-z0-9])-(?=[a-z])", " ", text.lower()).split())


def _below_hundred(words: list[str]) -> int | None:
    if len(words) == 1:
        return ONES.get(words[0], TENS.get(words[0]))
    if len(words) == 2 and words[0] in TENS and 1 <= ONES.get(words[1], 0) <= 9:
        return TENS[words[0]] + ONES[words[1]]
    return None


def parse_number(text: str) -> float | None:
    """'5', '1.5', 'twenty five', 'a hundred and ten', 'two and a half', 'half an'."""
    text = _normal(text)
    if text in HALF:
        return 0.5
    if re.fullmatch(r"[0-9]{1,9}(?:\.[0-9]{1,9})?", text):
        return float(text)
    if text.endswith(" and a half"):
        whole = parse_number(text.removesuffix(" and a half"))
        return None if whole is None else whole + 0.5
    words = text.split()
    if "hundred" not in words:
        return _below_hundred(words)
    i = words.index("hundred")
    hundreds, rest = _below_hundred(words[:i] or ["one"]), words[i + 1:]
    if rest[:1] == ["and"] and len(rest) > 1:
        rest = rest[1:]
    remainder = _below_hundred(rest) if rest else 0
    if hundreds is None or remainder is None or not 1 <= hundreds <= 9:
        return None
    return hundreds * 100 + remainder


def parse_duration(text: str) -> float | None:
    """Seconds in '5 minutes', 'an hour and a half', '1 hour 20 minutes', 'half an hour'."""
    text, pos, total, last = _normal(text), 0, 0.0, float("inf")
    while pos < len(text):
        m = DURATION_PART.match(text, pos)
        count = parse_number(m["count"]) if m else None
        # Units must get smaller, so a stuttered "5 minutes 5 minutes" is not 10 minutes.
        if count is None or SECONDS[m["unit"]] >= last:
            return None
        last = SECONDS[m["unit"]]
        total += (count + (0.5 if m["half"] else 0)) * last
        pos = m.end()
    return total or None


def say_duration(seconds: float) -> str:
    """'1 hour and 30 minutes'. Rounds to whole seconds."""
    left, parts = round(seconds), []
    for unit in ("hour", "minute", "second"):
        n, left = divmod(left, SECONDS[unit])
        if n:
            parts.append(f"{n} {unit}{'s' if n != 1 else ''}")
    if not parts:
        return "0 seconds"
    return " and ".join(filter(None, [", ".join(parts[:-1]), parts[-1]]))


STEP = 10
LEVELS = {"max": 100, "maximum": 100, "full": 100, "half": 50, "min": 0, "minimum": 0}


def parse_level(change: str, current: int) -> int | None:
    """The new percentage for '40', 'forty percent', 'max', 'up', or 'down by 20'."""
    text = _normal(change.replace("%", " percent")).removesuffix(" percent")
    m = re.fullmatch(r"(up|down)(?:(?: by)? (.+))?", text)
    number = parse_number(m[2]) if m and m[2] else STEP if m else LEVELS.get(text, parse_number(text))
    if number is None or number != int(number) or number > 100:
        return None
    if m:
        number = current + number if m[1] == "up" else current - number
    return max(0, min(100, int(number)))
