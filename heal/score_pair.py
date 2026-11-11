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
    """D7: split a field name or a full path into lowercase words joined by spaces."""
    words = []
    for chunk in _SEPARATORS.split(name):
        words.extend(_WORDS.findall(chunk))
    return " ".join(w.lower() for w in words)


def _last_part(path: str) -> str:
    return path.split(PATH_SEP)[-1]


def name_similarity(old_name: str, new_name: str) -> float:
    """D7: token_set_ratio, with ratio as a small-weight tie-break. Returns 0..1."""
    a, b = split_name(old_name), split_name(new_name)
    primary = fuzz.token_set_ratio(a, b)
    tiebreak = fuzz.ratio(a, b)
    return (primary + TIE_WEIGHT * tiebreak) / (100 * (1 + TIE_WEIGHT))


def score_pair(old_path: str, old_type: str, new_path: str, new_type: str) -> float:
    # D6: types are a hard filter. A type change is never a rename.
    if old_type != new_type:
        return 0.0

    if old_path == new_path:
        return EXACT_SCORE

    old_leaf, new_leaf = _last_part(old_path), _last_part(new_path)

    # D8: compare both the full path and the last part.
    if split_name(old_path) == split_name(new_path) or split_name(old_leaf) == split_name(new_leaf):
        return STRUCTURAL_SCORE

    return FUZZY_CAP * max(
        name_similarity(old_path, new_path),
        name_similarity(old_leaf, new_leaf),
    )
