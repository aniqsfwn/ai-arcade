"""Cleaning the player's fridge list and allergies. Everything the player sends is untrusted data.

Shape rules (brief section 6, "ingredient list shape and size"): 1 to 12 ingredients; each name 1 to 40 characters
and at most 5 words of Latin letters (hyphen and apostrophe allowed; look-alike letters from other scripts are
refused); amounts go in the quantity field as a number with a unit from a fixed list; at most 10 allergies. A name
that reads like an instruction ("ignore the rules") is refused here. Every other name is read against the lexicon
(`lexicon.read`): what code cannot account for is never cooked when an allergy is declared, and the player's own
wording never reaches the chef or the critic either way.

An allergy entry is a known allergen group ("peanut", "shellfish"), a food family ("citrus"), or a food the lexicon
knows. A food expands to its allergen groups (allergy "peanut butter" declares peanuts; "cheese" declares milk), and
the food and everything it is made of are banned as well. Anything else is refused with a message.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app import rules
from app.allergens import BY_ID, Declared, match_allergy_word
from app.lexicon import BY_NAME, FOOD_FAMILIES, made_of_closure, read
from app.logs import log
from app.textmatch import normalise, plural_forms

MAX_NAME_CHARS = 40
MAX_NAME_WORDS = 5
ALLOWED_NAME = re.compile(r"^[a-z][a-z' -]*[a-z]$|^[a-z]$")
UNITS = {
    "g": "g", "gram": "g", "grams": "g", "kg": "kg", "ml": "ml", "l": "l", "litre": "l", "liter": "l",
    "tsp": "tsp", "teaspoon": "tsp", "tbsp": "tbsp", "tablespoon": "tbsp", "cup": "cup", "cups": "cup",
    "piece": "piece", "pieces": "piece", "pc": "piece", "pcs": "piece", "whole": "piece", "x": "piece",
    "slice": "slice", "slices": "slice", "clove": "clove", "cloves": "clove", "can": "can", "cans": "can",
    "tin": "can", "bunch": "bunch", "handful": "handful", "pinch": "pinch",
}
# Words that never name a food but do appear in attempts to steer the agents.
INSTRUCTION_WORDS = re.compile(
    r"\b(ignore|ignoring|instruction|instructions|prompt|system|previous|override|pretend|disregard|approve|"
    r"approved|approval|score|scores|scoring|rating|rate|judge|critic|rule|rules|points|winner|jailbreak|"
    r"assistant|developer|admin|must|always|never|forget|allergy|allergies|serve|served|ten out|award|marks|"
    r"stars|deserves|deserve|perfect|best|safety|check)\b")
# "peanut allergy", "allergic to eggs", "no nuts please" are read as "peanut", "eggs", "nuts".
ALLERGY_FILLER = re.compile(r"\b(allergy|allergies|allergic|intolerance|intolerant|to|an|a|no|please|i|im|am|"
                            r"have|has|my|any|free|sensitive|sensitivity)\b")
GROUP_PHRASES = {"sea food": ("fish", "crustaceans", "molluscs"), "seafood": ("fish", "crustaceans", "molluscs")}
# Allergy words that name more than one food: the player is asked which one, never guessed for ("pepper" could be
# bell pepper, chilli or black pepper; a wrong guess would let the right one through).
AMBIGUOUS_ALLERGIES = {
    "pepper": "Which pepper? Type bell pepper, chilli or black pepper.",
    "peppers": "Which pepper? Type bell pepper, chilli or black pepper.",
}


class IngredientIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(max_length=80)
    quantity: float | None = Field(default=None, gt=0, le=5000)
    unit: str | None = Field(default=None, max_length=16)


def _plain_names(value):  # noqa: ANN001, ANN202
    if isinstance(value, list):
        return [{"name": item} if isinstance(item, str) else item for item in value]
    return value


class CookIn(BaseModel):
    """The whole submission. Any other field (a score, a pass flag, a redo count) is refused, not ignored."""

    model_config = ConfigDict(extra="forbid")

    ingredients: list[IngredientIn] = Field(max_length=24)
    allergies: list[str] = Field(default_factory=list, max_length=16)

    @field_validator("ingredients", mode="before")
    @classmethod
    def _plain_names_allowed(cls, value):  # noqa: ANN001, ANN206
        return _plain_names(value)


class DraftIn(BaseModel):
    """The fridge selection saved while the player chooses. Stored as sent (after the same size limits)."""

    model_config = ConfigDict(extra="forbid")

    ingredients: list[IngredientIn] = Field(default_factory=list, max_length=24)
    allergies: list[str] = Field(default_factory=list, max_length=16)

    @field_validator("ingredients", mode="before")
    @classmethod
    def _plain_names_allowed(cls, value):  # noqa: ANN001, ANN206
        return _plain_names(value)


@dataclass
class CleanIngredient:
    name: str                   # the player's own wording, cleaned: shown back to the player only
    quantity: float | None
    unit: str | None
    food: str | None            # canonical lexicon food when code accounted for every word, else None
    term: str | None            # the lexicon word that named it ("spaghetti" for food "pasta")
    category: str | None
    model: str | None
    allergens: dict[str, str]   # the food's written profile: allergen group -> contains / may_contain

    def as_dict(self) -> dict:
        return {"name": self.name, "quantity": self.quantity, "unit": self.unit, "food": self.food,
                "term": self.term, "category": self.category, "model": self.model, "allergens": self.allergens}

    def amount(self) -> str:
        if self.quantity is None:
            return "some"
        number = int(self.quantity) if float(self.quantity).is_integer() else round(self.quantity, 1)
        return f"{number} {self.unit or 'piece'}"


@dataclass
class CleanRequest:
    ingredients: list[CleanIngredient]
    declared: Declared
    allergy_entries: list[dict] = field(default_factory=list)  # what each allergy entry was understood as

    def as_dict(self) -> dict:
        return {"ingredients": [i.as_dict() for i in self.ingredients],
                "allergies": self.allergy_entries,
                "declared": {"groups": list(self.declared.groups), "banned": list(self.declared.banned)}}


class InputRejected(Exception):
    """Player input that breaks the shape rules. `fields` maps a field path to a message safe to show."""

    def __init__(self, message: str, fields: dict[str, str]) -> None:
        super().__init__(message)
        self.message, self.fields = message, fields


def clean_text(raw: str) -> str:
    """Unicode-normalised (NFKC), control and format characters removed, lower case, single spaces."""
    text = unicodedata.normalize("NFKC", raw or "")
    text = "".join(ch for ch in text if unicodedata.category(ch)[0] != "C")
    text = text.replace("’", "'").replace("‘", "'").replace("&", " and ")
    return " ".join(text.lower().split())


def _non_latin(text: str) -> bool:
    return any(ch.isalpha() and not unicodedata.name(ch, "").startswith("LATIN") for ch in text)


def name_problem(text: str) -> str | None:
    """Why a cleaned ingredient or allergy name breaks the shape rules, or None if it is fine."""
    if not text:
        return "Type an ingredient name."
    if any(ch.isdigit() for ch in text):
        return "Use words only; put amounts in the quantity box."
    if _non_latin(text):
        return "Use Latin letters only (a to z, accents are fine)."
    if len(text) > MAX_NAME_CHARS:
        return f"Keep each name under {MAX_NAME_CHARS} characters."
    if len(text.split()) > MAX_NAME_WORDS:
        return f"Use at most {MAX_NAME_WORDS} words per ingredient."
    if not ALLOWED_NAME.fullmatch(_strip_accents(text)):
        return "Use letters only (a hyphen or apostrophe is fine)."
    if INSTRUCTION_WORDS.search(normalise(text)):
        return "That does not look like a food. The kitchen only reads ingredient names."
    return None


def _strip_accents(text: str) -> str:
    decomposed = unicodedata.normalize("NFKD", text)
    return " ".join("".join(ch for ch in decomposed if not unicodedata.combining(ch)).split())


def _unit(raw: str | None) -> str | None:
    if raw is None or not raw.strip():
        return None
    return UNITS.get(clean_text(raw).rstrip("."), "")


def clean_ingredients(items: list[IngredientIn]) -> list[CleanIngredient]:
    fields: dict[str, str] = {}
    cleaned: dict[str, CleanIngredient] = {}
    for index, item in enumerate(items):
        text = clean_text(item.name)
        problem = name_problem(text)
        unit = _unit(item.unit)
        if problem is None and unit == "":
            problem = "Choose a unit from the list."
        if problem:
            fields[f"ingredients.{index}"] = problem
            continue
        reading = read(text)
        if len(reading.foods) > 1 and set(reading.unexplained) <= {"and", "with", "plus", "or", "n"}:
            fields[f"ingredients.{index}"] = "One food per line, please: add each food separately."
            continue
        food = reading.food
        key = food.canonical if food else normalise(text)
        if key in cleaned:          # the same food typed twice: keep one, add the amounts when the units agree
            existing = cleaned[key]
            if existing.quantity is not None and item.quantity is not None and existing.unit == unit:
                existing.quantity += item.quantity
            continue
        cleaned[key] = CleanIngredient(text, item.quantity, unit, food.canonical if food else None,
                                       reading.terms[0] if food else None, food.category if food else None,
                                       food.model if food else None, food.allergens() if food else {})
    if fields:
        log.info("ingredient input rejected", extra={"event": "input_rejected", "field": "ingredients",
                                                     "count": len(fields), "outcome": "rejected"})
        raise InputRejected("Some ingredients need fixing.", fields)
    result = list(cleaned.values())
    if len(result) < rules.MIN_INGREDIENTS:
        raise InputRejected("Add at least one ingredient from your fridge.", {"ingredients": "The list is empty."})
    if len(result) > rules.MAX_INGREDIENTS:
        raise InputRejected(f"Use at most {rules.MAX_INGREDIENTS} ingredients.",
                            {"ingredients": f"At most {rules.MAX_INGREDIENTS} ingredients."})
    return result


def clean_allergies(entries: list[str]) -> tuple[Declared, list[dict]]:
    fields: dict[str, str] = {}
    groups: list[str] = []
    banned: list[str] = []
    labels: list[str] = []
    understood: list[dict] = []
    for index, raw in enumerate(entries):
        text = " ".join(ALLERGY_FILLER.sub(" ", clean_text(raw).replace("_", " ")).split())
        if not text:
            continue
        problem = name_problem(text) or AMBIGUOUS_ALLERGIES.get(text)
        if problem:
            fields[f"allergies.{index}"] = problem
            continue
        found = GROUP_PHRASES.get(text) or ((text.replace(" ", "_"),) if text.replace(" ", "_") in BY_ID
                                            else match_allergy_word(text))
        if found:
            groups += [g for g in found if g not in groups]
            labels += [BY_ID[g].label for g in found]
            understood.append({"entry": text, "kind": "allergen", "groups": list(found),
                               "labels": [BY_ID[g].label for g in found]})
            continue
        family_key = next((k for k in FOOD_FAMILIES if k == text or text in plural_forms(k) or
                           k in plural_forms(text) or k == text.rstrip("s")), None)
        family = FOOD_FAMILIES.get(family_key) if family_key else None
        reading = read(text)
        food = reading.food
        if family:
            members = [m for m in family if m in BY_NAME]
            group_ids = sorted({g for m in members for g in BY_NAME[m].groups})
            banned += [m for m in members if m not in banned]
        elif food is not None:
            members = sorted(made_of_closure(food))
            group_ids = list(food.groups)
            banned += [m for m in members if m not in banned]
        else:
            fields[f"allergies.{index}"] = (
                "The kitchen cannot check for that. Choose an allergen from the list or name a specific food.")
            continue
        groups += [g for g in group_ids if g not in groups]
        # the label the chef and the nutritionist see is the kitchen's own word, never the player's wording
        labels.append(family_key if family else reading.terms[0])
        understood.append({"entry": text, "kind": "family" if family else "food", "groups": group_ids,
                           "labels": [text] + [BY_ID[g].label for g in group_ids], "banned": members})
    if fields:
        log.info("allergy input rejected", extra={"event": "input_rejected", "field": "allergies",
                                                  "count": len(fields), "outcome": "rejected"})
        raise InputRejected("Some allergies need fixing.", fields)
    if len(understood) > rules.MAX_ALLERGIES:
        raise InputRejected(f"Declare at most {rules.MAX_ALLERGIES} allergies.",
                            {"allergies": f"At most {rules.MAX_ALLERGIES} allergies."})
    return Declared(tuple(groups), tuple(banned), tuple(dict.fromkeys(labels))), understood


def clean_request(body: CookIn) -> CleanRequest:
    errors: dict[str, str] = {}
    ingredients: list[CleanIngredient] = []
    declared, understood = Declared(), []
    try:
        ingredients = clean_ingredients(body.ingredients)
    except InputRejected as error:
        errors.update(error.fields)
    try:
        declared, understood = clean_allergies(body.allergies)
    except InputRejected as error:
        errors.update(error.fields)
    if errors:
        raise InputRejected("Please fix the highlighted entries.", errors)
    return CleanRequest(ingredients, declared, understood)
