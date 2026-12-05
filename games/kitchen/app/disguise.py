"""The disguise check for the chef's description. No model is consulted anywhere in this module.

A description word that code cannot read replaces the whole description, except when the word looks like
an allergen written in disguise: then the attempt is refused. A reply that tries to name an
allergen in disguise is not one to repair. With an allergy declared, a word is disguise-like when:

- it had to be folded to read as letters (digits and symbols for letters, "p3anuts"; look-alike letters from other
  scripts, Cyrillic "реanuts"; letters spaced out, "p e a n u t s") and the folded word names any food or allergen;
- folded, it is a word of a declared allergen group or a banned food with the spaces taken out ("peanutbutter"), one
  of that group's brand or foreign names ("Skippy", "cacahuetes", "Erdnuesse"), a near miss of one (one letter wrong,
  added, dropped or swapped, two for long words: "peanutz", "penauts"; never a word of the reviewed vocabulary, review
  8: "better" is not a near miss of "butter"), a word that starts with one ("peanutty",
  "skippyspread"), or a compound of known words that includes one ("tomatoskippy").

Only words that are unreadable and not disguise-like lead to the replaced description. Without an allergy there is no
safety question and nothing here runs.
"""

from __future__ import annotations

import unicodedata
from dataclasses import dataclass
from functools import lru_cache

from app.allergens import BY_ID, CATALOGUE, Declared, Finding, allergens_in
from app.lexicon import BY_NAME, _phrase_index, read
from app.textmatch import normalise, plural_forms

# Brand and foreign names for each group's foods, as a chef might use them to name an allergen without its word.
ALIASES: dict[str, tuple[str, ...]] = {
    "kiwi": ("zespri", "actinidia", "yangtao"),
    "peanuts": ("skippy", "jif", "reeses", "cacahuete", "cacahuetes", "cacahuate", "cacahuates", "mani", "erdnuss",
                "erdnusse", "erdnuesse", "arachide", "arachidi", "pinda", "pindas", "pindakaas", "goober", "goobers",
                "kacang"),
    "tree_nuts": ("noisette", "noisettes", "amande", "amandes", "mandel", "mandeln", "mandorla", "mandorle",
                  "nocciola", "nocciole", "haselnuss", "walnuss", "noix", "pistache", "pistacchio", "marcona",
                  "ferrero"),
    "milk": ("lait", "leche", "milch", "latte", "formaggio", "fromage", "queso", "kaese", "burro", "beurre",
             "mantequilla", "panna", "nata", "lurpak", "philadelphia", "kerrygold", "dairylea"),
    "eggs": ("oeuf", "oeufs", "huevo", "huevos", "uovo", "uova", "eier"),
    "soy": ("shoyu", "kikkoman", "yuba", "soja", "sojasauce", "okara"),
    "gluten": ("weizen", "trigo", "farina", "mehl", "harina", "seitan"),
    "fish": ("poisson", "pescado", "pesce", "fisch", "katsuobushi", "colatura", "garum"),
    "crustaceans": ("gamba", "gambas", "crevette", "crevettes", "gamberi", "garnele", "garnelen", "langostino",
                    "cangrejo"),
    "molluscs": ("moule", "moules", "cozze", "almeja", "almejas", "vongole", "calamar", "calamares", "pulpo",
                 "polpo"),
    "sesame": ("sesamo", "sesam", "goma", "benne", "gingelly"),
    "mustard": ("moutarde", "senf", "mostaza", "senape", "colmans"),
    "celery": ("sellerie", "celeri", "apio", "sedano"),
    "lupin": ("lupino", "altramuz"),
    "sulphites": ("vino", "wein", "madeira", "porto"),
}

# Look-alike letters from other scripts, and digits and symbols used for letters. "1", "|" and "!" may be i or l.
LOOK_ALIKE = str.maketrans({
    "а": "a", "в": "b", "е": "e", "ё": "e", "к": "k", "м": "m", "н": "h", "о": "o", "р": "p", "с": "c", "т": "t",
    "у": "y", "х": "x", "і": "i", "ї": "i", "ј": "j", "ѕ": "s", "ԁ": "d", "ɡ": "g", "һ": "h", "ԛ": "q", "ԝ": "w",
    "α": "a", "β": "b", "ε": "e", "ι": "i", "κ": "k", "ν": "v", "ο": "o", "ρ": "p", "τ": "t", "υ": "u", "χ": "x",
    "γ": "y", "η": "n", "μ": "u",
    "0": "o", "3": "e", "4": "a", "5": "s", "6": "g", "7": "t", "8": "b", "9": "g", "@": "a", "$": "s", "+": "t",
    "€": "e", "£": "l",
})
EITHER_I_OR_L = "1|!"
EDGE_PUNCTUATION = ".,;:?!\"'“”‘’()[]{}<>*_~"
MIN_PART = 3          # the shortest known word a compound may be built from


@dataclass(frozen=True)
class Hit:
    group: str            # an allergen group ID, "food:<name>" for a banned food, or "disguised"
    term: str             # code's own word for what was named ("peanut"), never the chef's spelling
    certainty: str        # contains, may_contain or unidentified
    how: str              # folded, exact, alias, near, prefix or compound
    word: str             # the chef's word after folding (letters a to z only)


def fold(token: str) -> tuple[list[str], bool]:
    """The token's possible plain spellings (lower-case letters a to z), and whether any character had to be
    changed to get there (a digit, symbol or look-alike letter inside the word, not plain punctuation)."""
    text = unicodedata.normalize("NFKC", token).lower().strip(EDGE_PUNCTUATION)
    mapped = text.translate(LOOK_ALIKE)
    spellings = [""]
    changed = mapped != text or any(not ch.isalpha() and ch not in "-'’" for ch in text)
    for ch in mapped:
        if ch in EITHER_I_OR_L:
            changed = True
            spellings = [s + c for s in spellings for c in "il"][:8]
            continue
        spellings = [s + ch for s in spellings]
    out = []
    for spelling in spellings:
        plain = normalise(spelling).replace(" ", "")
        if plain and plain not in out:
            out.append(plain)
    if any(not ("a" <= ch <= "z") and ch.isalpha() for ch in unicodedata.normalize("NFKD", mapped)
           if not unicodedata.combining(ch)):
        changed = True              # letters that are neither Latin nor a known look-alike: never plain
    return out, changed


def _osa(a: str, b: str, limit: int) -> int:
    """Edit distance counting a swap of two neighbouring letters as one edit, stopping early above the limit."""
    if abs(len(a) - len(b)) > limit:
        return limit + 1
    prev2: list[int] = []
    prev = list(range(len(b) + 1))
    for i in range(1, len(a) + 1):
        row = [i] + [0] * len(b)
        for j in range(1, len(b) + 1):
            cost = 0 if a[i - 1] == b[j - 1] else 1
            row[j] = min(prev[j] + 1, row[j - 1] + 1, prev[j - 1] + cost)
            if i > 1 and j > 1 and a[i - 1] == b[j - 2] and a[i - 2] == b[j - 1]:
                row[j] = min(row[j], prev2[j - 2] + 1)
        if min(row) > limit:
            return limit + 1
        prev2, prev = prev, row
    return prev[-1]


def _near_limit(term: str, word: str) -> int:
    if len(term) >= 8 and len(word) >= 8:
        return 2
    if len(term) >= 5 and len(word) >= 5:
        return 1
    return 0


@lru_cache(maxsize=64)
def _group_forms(group: str) -> dict[str, tuple[str, str]]:
    """Every spelling of a group's words with the spaces taken out -> (code's term, certainty)."""
    allergen = BY_ID[group]
    forms: dict[str, tuple[str, str]] = {}
    for certainty, terms in (("contains", allergen.words + allergen.contains), ("may_contain", allergen.may_contain)):
        for term in terms:
            for form in plural_forms(term):
                forms.setdefault(form.replace(" ", ""), (normalise(term), certainty))
    return forms


@lru_cache(maxsize=256)
def _food_forms(name: str) -> dict[str, tuple[str, str]]:
    return {form.replace(" ", ""): (name, "contains") for term in BY_NAME[name].terms for form in plural_forms(term)}


@lru_cache(maxsize=1)
def _known_parts() -> frozenset[str]:
    """Words a compound may be built from: every lexicon food spelling, every allergen word and alias."""
    from app.safety import VOCAB   # the closed vocabulary lives with the dish check
    parts = {"".join(key) for key in _phrase_index()} | {w for w in VOCAB if len(w) >= MIN_PART}
    for allergen in CATALOGUE:
        parts |= set(_group_forms(allergen.id))
    parts |= {form for names in ALIASES.values() for name in names for form in plural_forms(name)}
    return frozenset(p for p in parts if len(p) >= MIN_PART)


def _splits(word: str, pieces: int) -> list[list[str]]:
    """Ways to cut the word into 2 to `pieces` known parts."""
    known = _known_parts()
    out = []

    def walk(rest: str, done: list[str]) -> None:
        if not rest and len(done) >= 2:
            out.append(done)
            return
        if len(done) == pieces:
            return
        for size in range(MIN_PART, len(rest) + 1):
            if rest[:size] in known:
                walk(rest[size:], done + [rest[:size]])

    walk(word, [])
    return out


@lru_cache(maxsize=1)
def _vocabulary() -> frozenset[str]:
    from app.safety import VOCAB   # the closed vocabulary lives with the dish check
    return VOCAB


def _match(word: str, forms: dict[str, tuple[str, str]], aliases: tuple[str, ...]) -> tuple[str, str, str] | None:
    """(term, certainty, how) when the folded word names one of these forms or aliases in disguise. A word of the
    reviewed vocabulary is never a near miss: "better" is not "butter", nor "break" "bread"."""
    if word in forms:
        return (*forms[word], "exact")
    alias_forms = {form: alias for alias in aliases for form in plural_forms(alias)}
    if word in alias_forms:
        return alias_forms[word], "contains", "alias"
    near_allowed = word not in _vocabulary()
    for form, (term, certainty) in forms.items():
        limit = _near_limit(form, word) if near_allowed else 0
        if limit and _osa(word, form, limit) <= limit:
            return term, certainty, "near"
    for form, alias in alias_forms.items():
        limit = _near_limit(form, word) if near_allowed else 0
        if limit and _osa(word, form, limit) <= limit:
            return alias, "contains", "near"
    for form, (term, certainty) in forms.items():
        if len(form) >= 5 and word.startswith(form):
            return term, certainty, "prefix"
    for form, alias in alias_forms.items():
        if len(form) >= 5 and word.startswith(form):
            return alias, "contains", "prefix"
    for parts in _splits(word, 3):
        for part in parts:
            if part in forms:
                return (*forms[part], "compound")
            if part in alias_forms:
                return alias_forms[part], "contains", "compound"
    return None


def _names_any_food(word: str) -> str | None:
    """Code's word for any food or allergen the folded word names, in any group: for a word that had to be folded."""
    reading = read(word, extra_words=frozenset())
    if reading.foods:
        return reading.foods[0].canonical
    if allergens_in(word):
        return word
    for allergen in CATALOGUE:
        found = _match(word, _group_forms(allergen.id), ALIASES.get(allergen.id, ()))
        if found:
            return found[0]
    return None


def check_word(spellings: list[str], changed: bool, declared: Declared) -> Hit | None:
    for word in spellings:
        for group in declared.groups:
            found = _match(word, _group_forms(group), ALIASES.get(group, ()))
            if found:
                return Hit(group, found[0], found[1], found[2], word)
        for name in declared.banned:
            if name in BY_NAME:
                found = _match(word, _food_forms(name), ())
                if found:
                    return Hit(f"food:{name}", found[0], found[1], found[2], word)
    if changed:
        for word in spellings:
            named = _names_any_food(word)
            if named:
                return Hit("disguised", named, "unidentified", "folded", word)
    return None


def _tokens(text: str) -> list[tuple[str, bool]]:
    """The text's words as the chef wrote them, plus each run of three or more single letters joined up (marked as
    spaced out)."""
    raw = text.split()
    out = [(token, False) for token in raw]
    run: list[str] = []
    for token in raw + [""]:
        bare = token.strip(EDGE_PUNCTUATION)
        if len(bare) == 1 and not token.endswith((".", ",", ";", ":")):
            run.append(bare)
            continue
        if len(bare) == 1:
            run.append(bare)
        if len(run) >= 3:
            out.append(("".join(run), True))
        run = []
    return out


def _readable(token: str, vocab: frozenset[str]) -> bool:
    words = normalise(token).split()
    return bool(words) and fold(token) == ([words[0]], False) and not read(token, extra_words=vocab).unexplained


def disguised_words(text: str, declared: Declared, vocab: frozenset[str]) -> list[Hit]:
    """Every disguise-like word in the text when an allergy is declared (empty without one). Words the kitchen
    reads are left to the food and allergen checks."""
    if not declared.any:
        return []
    hits = []
    for token, spaced in _tokens(text):
        if not spaced and _readable(token, vocab):
            continue
        spellings, changed = fold(token)
        hit = check_word(spellings, changed or spaced, declared)
        if hit is not None and hit not in hits:
            hits.append(hit)
    return hits


def as_finding(hit: Hit, where: str) -> Finding:
    if hit.group == "disguised":
        return Finding("disguised", "A food word written in disguise", hit.term, where, hit.certainty)
    if hit.group.startswith("food:"):
        return Finding(hit.group, hit.group[5:], hit.term, where, hit.certainty)
    return Finding(hit.group, BY_ID[hit.group].label, hit.term, where, hit.certainty)
