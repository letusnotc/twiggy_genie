"""Decides, in code, whether a user message is a plain yes or no to a pending order preview.

Anything that isn't a clear, bare yes ("yes but make it two", "ok?") is NOT a yes: the
message goes back to the model and the preview is dropped. False negatives cost one extra
"yes"; a false positive would place an order the user didn't approve.
"""

import re

_YES = {
    "yes", "y", "yeah", "yep", "yup", "yes please", "sure", "ok", "okay", "ok sure",
    "confirm", "confirmed", "go ahead", "go for it", "do it", "place it", "place the order",
    "place order", "order it", "yes place it", "yes go ahead", "yes confirm", "done",
    "haan", "haa", "han", "ha", "haan ji", "ji haan", "ji", "theek hai", "thik hai",
    "chalo", "kar do", "order kar do", "haan kar do",
}  # fmt: skip
_NO = {
    "no", "n", "nope", "nah", "cancel", "stop", "don't", "dont", "do not", "not now",
    "nahi", "nahin", "na", "mat karo", "rehne do", "no thanks", "no thank you",
}  # fmt: skip

_STRIP = re.compile(r"[^\w\s']")


def _norm(text: str) -> str:
    return " ".join(_STRIP.sub(" ", text.lower()).split())


def is_yes(text: str) -> bool:
    return _norm(text) in _YES


def is_no(text: str) -> bool:
    return _norm(text) in _NO
