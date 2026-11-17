import re

from rapidfuzz import fuzz

EXACT_SCORE = 1.0
STRUCTURAL_SCORE = 0.9
FUZZY_CAP = 0.8
TIE_WEIGHT = 0.01

PATH_SEP = "."

assert FUZZY_CAP < STRUCTURAL_SCORE < EXACT_SCORE

_SEPARATORS = re.compile(r"[._\-\s/\[\]]+")

_WORDS = re.compile(r"[A-Z]+(?=[A-Z][a-z])|[A-Z]?[a-z]+|[A-Z]+|\d+")


def split_name(name: str) -> str:
    words = []
    for chunk in _SEPARATORS.split(name):
        words.extend(_WORDS.findall(chunk))
    return " ".join(w.lower() for w in words)


def _last_part(path: str) -> str:
    return path.split(PATH_SEP)[-1]


def _strip_common_parent(old_path: str, new_path: str) -> tuple[str, str]:
    old_parts, new_parts = old_path.split(PATH_SEP), new_path.split(PATH_SEP)
    shared = 0
    while shared < min(len(old_parts), len(new_parts)) - 1 and old_parts[shared] == new_parts[shared]:
        shared += 1
    return PATH_SEP.join(old_parts[shared:]), PATH_SEP.join(new_parts[shared:])


def name_similarity(old_name: str, new_name: str) -> float:
    a, b = split_name(old_name), split_name(new_name)
    primary = fuzz.token_set_ratio(a, b)
    tiebreak = fuzz.ratio(a, b)
    return (primary + TIE_WEIGHT * tiebreak) / (100 * (1 + TIE_WEIGHT))


def score_pair(old_path: str, old_type: str, new_path: str, new_type: str) -> float:
    if old_type != new_type:
        return 0.0

    if old_path == new_path:
        return EXACT_SCORE

    old_leaf, new_leaf = _last_part(old_path), _last_part(new_path)

    if split_name(old_path) == split_name(new_path) or split_name(old_leaf) == split_name(new_leaf):
        return STRUCTURAL_SCORE

    old_rest, new_rest = _strip_common_parent(old_path, new_path)
    return FUZZY_CAP * max(
        name_similarity(old_rest, new_rest),
        name_similarity(old_leaf, new_leaf),
    )
