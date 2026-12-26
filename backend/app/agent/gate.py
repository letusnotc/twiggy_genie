"""Decides, in code, whether a user message is a plain yes or no to a pending order preview.

Anything that isn't a clear, bare yes ("yes but make it two", "ok?") is NOT a yes: the
message goes back to the model and the preview is dropped. A question mark anywhere means it
is a question, not an answer; ambiguous words ("done", "ji", "ha") are not yes. False
negatives cost one extra "yes"; a false positive would place an order the user didn't approve.
"""

import re

_YES = {
    "yes", "y", "yeah", "yep", "yup", "yes please", "sure", "ok", "okay", "ok sure",
    "confirm", "confirmed", "go ahead", "go for it", "do it", "place it", "place the order",
    "place order", "order it", "yes place it", "yes go ahead", "yes confirm",
    "haan", "haa", "han", "haan ji", "ji haan", "theek hai", "thik hai",
    "chalo", "kar do", "order kar do", "haan kar do", "kar dijiye", "haan kar dijiye",
    "order karo", "haan order karo", "place karo", "haan place karo", "mangwa do", "bilkul",
    "haan order kar do", "place kar do", "haan place kar do", "haan mangwa do",
}  # fmt: skip
_NO = {
    "no", "n", "nope", "nah", "cancel", "stop", "don't", "dont", "do not", "not now",
    "nahi", "nahin", "na", "mat karo", "rehne do", "rehne dijiye", "nahi chahiye",
    "cancel karo", "cancel kar do", "no thanks", "no thank you",
}  # fmt: skip

_STRIP = re.compile(r"[^\w\s']")


def _norm(text: str) -> str:
    return " ".join(_STRIP.sub(" ", text.lower()).split())


def is_yes(text: str) -> bool:
    return "?" not in text and _norm(text) in _YES


def is_no(text: str) -> bool:
    return _norm(text) in _NO


def is_question(text: str) -> bool:
    asks = {"kya", "kitna", "kitni", "kitne", "kaisa", "kaisi"}  # often typed without a "?"
    return "?" in text or bool(asks.intersection(_norm(text).split()))


_MONEY = {
    "limit", "budget", "price", "cost", "matter", "expensive", "mehenga", "mehnga", "paisa",
    "paise", "kharcha",
}  # fmt: skip


_AMOUNT = r"(?:₹|rs\.?|inr)?\s*([0-9][0-9,]*)(?![0-9,]*\s*(?:min|hour|hr|km|k?cal|g\b|gram|%))"
_LIMIT = re.compile(
    rf"\b(?:under|below|within|less than|at most|max|maximum|up ?to|budget(?: is| of)?)\s*{_AMOUNT}"
    r"|(?:₹|\brs\.?\s?)?\b([0-9][0-9,]*)\s*(?:rupees|rs|rupaye)?\s*"
    r"(?:se kam|ke andar|ke neeche|tak)\b",
    re.IGNORECASE,
)


def stated_limit(text: str) -> int | None:
    """An order limit in the user's words ("under ₹300", "300 se kam"), so that it holds even if
    the model forgets to pass it on. Below 50 it's a count or a time ("max 2 rotis", "8 tak")."""
    amounts = (int((m[1] or m[2]).replace(",", "")) for m in _LIMIT.finditer(text))
    return next((n for n in amounts if n >= 50), None)


def loosens_limit(text: str, new_limit: int) -> bool:
    """Whether the user's own words allow a higher limit, or none (0), than they set before."""
    numbers = {int(n) for n in re.findall(r"[0-9]+", text.replace(",", ""))}
    return new_limit in numbers or bool(_MONEY.intersection(_norm(text).split()))


# Common Hindi words in Latin script that aren't also English words.
_HINDI = {
    "mujhe", "mera", "meri", "mere", "aap", "tum", "hum", "chahiye", "hai", "hain", "hoon", "hu",
    "kya", "kaise", "kitna", "kitne", "kab", "kahan", "kuch", "kuchh", "koi", "aur", "bhi", "nahi",
    "nahin", "haan", "khana", "khaana", "khaani", "khane", "bhook", "karo", "kardo", "karna",
    "dijiye", "dena", "dedo", "batao", "dikhao", "mangao", "mangwao", "mangwa", "chalo", "wala",
    "wali", "waala", "yaar", "bhai", "accha", "acha", "theek", "thik", "jaldi", "sasta", "teekha",
    "tikha", "meetha", "zyada", "thoda", "abhi", "aaj", "raat", "subah", "ek", "teen", "rehne",
    "bilkul", "liye", "saath", "bina", "ise", "isse", "isko", "iska", "iski", "usko", "yeh", "woh",
    "kar", "karke", "hatao", "ka", "ki", "ko",
}  # fmt: skip


def is_hinglish(text: str) -> bool | None:
    """Whether to reply in Hinglish; None when a short message ("ok", "2") doesn't tell."""
    words = _norm(text).split()
    if _HINDI.intersection(words) or re.search(r"[\u0900-\u097f]", text):
        return True
    return False if len(words) >= 3 else None
