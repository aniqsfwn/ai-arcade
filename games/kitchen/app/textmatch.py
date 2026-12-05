"""Text normalisation and whole-word term matching shared by the allergen check, the food lexicon and input cleaning.

Matching is deliberately simple and predictable: text is lower-cased, accents are removed, every character that is
not a letter becomes a space, and a term matches only as whole words (so "egg" never matches "eggplant" and "nut"
never matches "nutmeg"). Each term also matches its common plural forms.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable
from functools import lru_cache


def normalise(text: str) -> str:
    """Lower-case, accent-free, letters and single spaces only: "Crème Fraîche!" -> "creme fraiche"."""
    decomposed = unicodedata.normalize("NFKD", text or "")
    no_accents = "".join(ch for ch in decomposed if not unicodedata.combining(ch))
    letters = "".join(ch if ch.isalpha() else " " for ch in no_accents.lower())
    ascii_only = "".join(ch if "a" <= ch <= "z" else " " for ch in letters)
    return " ".join(ascii_only.split())


def plural_forms(term: str) -> set[str]:
    """The term and the plural forms of its last word: tomato -> tomatoes, berry -> berries, loaf -> loaves."""
    term = normalise(term)
    if not term:
        return set()
    head, _, last = term.rpartition(" ")
    prefix = f"{head} " if head else ""
    forms = {last, f"{last}s", f"{last}es"}
    if last.endswith("y") and len(last) > 2 and last[-2] not in "aeiou":
        forms.add(f"{last[:-1]}ies")
    if last.endswith("f"):
        forms.add(f"{last[:-1]}ves")
    if last.endswith("fe"):
        forms.add(f"{last[:-2]}ves")
    return {prefix + form for form in forms}


@lru_cache(maxsize=4096)
def _compile(terms: tuple[str, ...]) -> re.Pattern[str] | None:
    alternatives = sorted({form for term in terms for form in plural_forms(term)}, key=len, reverse=True)
    if not alternatives:
        return None
    body = "|".join(re.escape(form) for form in alternatives)
    return re.compile(rf"(?<![a-z])(?:{body})(?![a-z])")


def find_terms(text: str, terms: Iterable[str]) -> list[str]:
    """Every term (in its normalised base form) that occurs in the text as whole words, plural forms included."""
    normalised = normalise(text)
    found: list[str] = []
    for term in terms:
        pattern = _compile((term,))
        if pattern is not None and pattern.search(normalised) and normalise(term) not in found:
            found.append(normalise(term))
    # Report "peanut butter", not also "peanut": drop a term that only appears as part of a longer term found.
    def inside_longer(term: str) -> bool:
        others = [other for other in found if other != term and len(other) > len(term)]
        pattern = _compile((term,))
        return any(pattern.search(other) for other in others) and not pattern.search(
            _compile(tuple(others)).sub(" ", normalised))

    return [term for term in found if not inside_longer(term)]


def remove_terms(text: str, terms: Iterable[str]) -> str:
    """The normalised text with every occurrence of the given terms blanked out."""
    normalised = normalise(text)
    pattern = _compile(tuple(terms))
    return normalised if pattern is None else " ".join(pattern.sub(" ", normalised).split())


def contains_any(text: str, terms: Iterable[str]) -> bool:
    pattern = _compile(tuple(terms))
    return bool(pattern and pattern.search(normalise(text)))
