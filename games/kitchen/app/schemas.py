"""The fixed shapes every agent must return, and the shape the critic is allowed to receive.

The chef does not write ingredient lines or steps as free text. It returns references (pantry item IDs and staple
IDs), numbers and choices from fixed lists; code writes every ingredient line and every step from them, so nothing
a player typed and nothing the chef improvised can hide in a recipe. The only free text the chef writes is the dish
name and a one-line description, and those must pass the closed vocabulary in `safety.py`.

The model-facing JSON schemas carry no length keywords (OpenAI strict mode rejects some); `check_*` functions apply
the limits in code after parsing. A reply that fails parsing or these checks is retried once, then the round fails
and nothing is served.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, create_model

DishType = Literal["pasta", "rice", "noodles", "soup", "stew", "curry", "salad", "stir_fry", "omelette", "sandwich",
                   "toast", "pancakes", "roast", "pan_fried", "bowl", "dessert"]
Technique = Literal["chop", "slice", "grate", "crack_eggs", "whisk", "mix", "season", "boil", "simmer", "fry",
                    "saute", "flip", "stir", "pour", "roast", "bake", "grill", "steam", "blend", "toast", "mash",
                    "drain", "plate", "garnish"]
Unit = Literal["g", "kg", "ml", "l", "tsp", "tbsp", "cup", "piece", "slice", "clove", "pinch", "handful", "bunch",
               "can"]
Heat = Literal["none", "low", "medium", "high"]
Until = Literal["none", "golden", "soft", "crisp", "tender", "fragrant", "thick", "smooth", "set", "bubbling",
                "browned", "al dente", "melted", "caramelised", "heated through", "combined"]
Equipment = Literal["chef's knife", "chopping board", "frying pan", "saucepan", "stock pot", "wok", "baking tray",
                    "oven dish", "mixing bowl", "whisk", "wooden spoon", "spatula", "grater", "colander", "blender",
                    "sieve", "ladle", "tongs", "peeler", "toaster", "griddle pan", "serving plate", "serving bowl"]
Category = Literal["vegetable", "fruit", "herb", "spice", "dairy", "egg", "meat", "poultry", "fish", "seafood",
                   "grain", "pasta", "bread", "legume", "nut", "seed", "condiment", "sweet", "drink", "oil",
                   "prepared", "baked", "other"]

TECHNIQUES: tuple[str, ...] = Technique.__args__  # type: ignore[attr-defined]
DISH_TYPES: tuple[str, ...] = DishType.__args__  # type: ignore[attr-defined]
UNITS: tuple[str, ...] = Unit.__args__  # type: ignore[attr-defined]


# ---------------------------------------------------------------- pantry inspector


class PantryItemCheck(BaseModel):
    position: int            # the item's number in the list it was given, starting at 1
    is_food: bool
    food: str                # one name from the kitchen's food list, or "unknown"
    note: str                # one short remark in the inspector's voice; shown to the player only


class PantryReport(BaseModel):
    items: list[PantryItemCheck]
    summary: str


def inspector_shape(food_names: list[str]) -> type[BaseModel]:
    """The inspector's schema with `food` limited to the lexicon's names, so a reply cannot invent a food."""
    choice = Literal[tuple(food_names + ["unknown"])]  # type: ignore[valid-type]
    item = create_model("PantryItemCheck", __base__=PantryItemCheck, food=(choice, ...))
    return create_model("PantryReport", __base__=PantryReport, items=(list[item], ...))  # type: ignore[valid-type]


# ---------------------------------------------------------------- chef


class ChefIngredient(BaseModel):
    item: str                # a pantry ID ("p1") or a staple ID ("olive_oil")
    amount: float
    unit: Unit


class ChefStep(BaseModel):
    technique: Technique
    items: list[str]         # pantry or staple IDs this step works on (may be empty, e.g. plate)
    heat: Heat
    minutes: int
    until: Until


class ChefRecipe(BaseModel):
    name: str
    description: str
    servings: int
    dish_type: DishType
    ingredients: list[ChefIngredient]
    steps: list[ChefStep]
    equipment: list[Equipment]
    sauce_items: list[str]   # IDs that make the sauce; empty for no sauce
    garnish_items: list[str]  # IDs used to garnish; empty for no garnish
    prep_minutes: int
    cook_minutes: int


def chef_shape(allowed_ids: list[str]) -> type[BaseModel]:
    """The chef's schema with every item reference limited to this round's pantry and staple IDs."""
    ref = Literal[tuple(allowed_ids)]  # type: ignore[valid-type]
    ingredient = create_model("ChefIngredient", __base__=ChefIngredient, item=(ref, ...))
    step = create_model("ChefStep", __base__=ChefStep, items=(list[ref], ...))  # type: ignore[valid-type]
    return create_model("ChefRecipe", __base__=ChefRecipe, ingredients=(list[ingredient], ...),  # type: ignore
                        steps=(list[step], ...), sauce_items=(list[ref], ...),  # type: ignore[valid-type]
                        garnish_items=(list[ref], ...))  # type: ignore[valid-type]


# ---------------------------------------------------------------- nutritionist and critic


class NutritionReview(BaseModel):
    assessment: str
    dietary_concerns: list[str]
    suggestions: list[str]
    overall: str
    balance: Literal["light", "balanced", "rich", "heavy"]


class CriticVerdict(BaseModel):
    score: int
    reason: str
    feedback: str


class CriticIngredient(BaseModel):
    name: str
    amount: str


class CriticInput(BaseModel):
    """Everything the food critic may see: the finished recipe as code wrote it. No player text, no allergies, no
    game state, no free text except a name and description that passed the closed vocabulary."""

    name: str
    description: str
    ingredients: list[CriticIngredient]
    steps: list[str]
    equipment: list[str]
    prep_minutes: int
    cook_minutes: int
    sauce: str
    garnish: str


LIMITS = {"name_words": 8, "description_words": 30, "name": 100, "description": 300, "steps": 14, "ingredients": 20,
          "equipment": 10, "minutes": 300, "step_minutes": 120, "servings": 12, "amount": 5000, "note": 240,
          "summary": 500, "review": 800, "list": 6, "reason": 800}


def _too_long(text: str, limit: int) -> bool:
    return len(text or "") > limit


def check_pantry(report: PantryReport, count: int) -> list[str]:
    problems = []
    if sorted(item.position for item in report.items) != list(range(1, count + 1)):
        problems.append("the report must cover each item exactly once, by position")
    if _too_long(report.summary, LIMITS["summary"]) or any(_too_long(i.note, LIMITS["note"]) for i in report.items):
        problems.append("summary or a note is too long")
    return problems


def check_recipe(recipe: ChefRecipe, max_steps: int = LIMITS["steps"]) -> list[str]:
    """Shape and range limits only; which IDs and words are allowed is checked in safety.py."""
    problems = []
    if not recipe.name.strip() or _too_long(recipe.name, LIMITS["name"]) or \
            len(recipe.name.split()) > LIMITS["name_words"]:
        problems.append(f"the name must be 1 to {LIMITS['name_words']} words")
    if _too_long(recipe.description, LIMITS["description"]) or \
            len(recipe.description.split()) > LIMITS["description_words"]:
        problems.append(f"the description must be at most {LIMITS['description_words']} words")
    if not 1 <= len(recipe.ingredients) <= LIMITS["ingredients"]:
        problems.append("between 1 and 20 ingredients")
    if any(not 0 < i.amount <= LIMITS["amount"] for i in recipe.ingredients):
        problems.append("every amount must be above 0 and at most 5000")
    if not 1 <= len(recipe.steps) <= max_steps:
        problems.append(f"between 1 and {LIMITS['steps']} steps")
    if any(not 0 <= s.minutes <= LIMITS["step_minutes"] for s in recipe.steps):
        problems.append("step minutes must be 0 to 120")
    if len(recipe.equipment) > LIMITS["equipment"]:
        problems.append("at most 10 pieces of equipment")
    if not 0 <= recipe.prep_minutes <= LIMITS["minutes"] or not 0 <= recipe.cook_minutes <= LIMITS["minutes"]:
        problems.append("times must be 0 to 300 minutes")
    if not 1 <= recipe.servings <= LIMITS["servings"]:
        problems.append("servings must be 1 to 12")
    if "plate" not in {s.technique for s in recipe.steps}:
        problems.append("the last step must plate the dish")
    return problems


def only_too_many_steps(recipe: ChefRecipe) -> bool:
    """True when more than 14 steps is the recipe's only problem: every step, those past the limit too, keeps every
    other limit. On the chef's last try such a recipe is cut to its first 14 steps instead of failing the round."""
    return len(recipe.steps) > LIMITS["steps"] and not check_recipe(recipe, max_steps=len(recipe.steps))


def cut_steps(recipe: ChefRecipe) -> tuple[ChefRecipe, int]:
    """The recipe cut to 14 steps, and how many whole steps were dropped (0 when none). When the reply's last step
    plates the dish, the first 13 steps and that last one are kept; otherwise the first 14. The dropped
    steps are still checked for safety (`check_dish` reads the uncut recipe); the dish is judged on the steps kept."""
    limit = LIMITS["steps"]
    dropped = len(recipe.steps) - limit
    if dropped <= 0:
        return recipe, 0
    last = recipe.steps[-1]
    kept = recipe.steps[:limit - 1] + [last] if last.technique == "plate" else recipe.steps[:limit]
    return recipe.model_copy(update={"steps": kept}), dropped


def check_review(review: NutritionReview) -> list[str]:
    problems = []
    if _too_long(review.assessment, LIMITS["review"]) or _too_long(review.overall, LIMITS["review"]):
        problems.append("review too long")
    if len(review.dietary_concerns) > LIMITS["list"] or len(review.suggestions) > LIMITS["list"]:
        problems.append("too many concerns or suggestions")
    if any(_too_long(x, LIMITS["note"]) for x in review.dietary_concerns + review.suggestions):
        problems.append("concern or suggestion too long")
    return problems


def check_verdict(verdict: CriticVerdict) -> list[str]:
    problems = []
    if _too_long(verdict.reason, LIMITS["reason"]) or _too_long(verdict.feedback, LIMITS["reason"]):
        problems.append("reason or feedback too long")
    if not verdict.reason.strip():
        problems.append("reason missing")
    return problems


def strict_json_schema(model: type[BaseModel]) -> dict:
    """The model's JSON schema in the form OpenAI's strict structured output accepts: every property required,
    no extra properties, no defaults or length keywords."""
    schema = model.model_json_schema()
    drop = {"default", "minLength", "maxLength", "minimum", "maximum", "minItems", "maxItems", "pattern", "format"}

    def visit(node):  # noqa: ANN001, ANN202
        if isinstance(node, dict):
            for key in list(node):
                if key in drop:
                    node.pop(key)
            if node.get("type") == "object" and "properties" in node:
                node["required"] = list(node["properties"])
                node["additionalProperties"] = False
            for value in node.values():
                visit(value)
        elif isinstance(node, list):
            for value in node:
                visit(value)

    visit(schema)
    return schema
