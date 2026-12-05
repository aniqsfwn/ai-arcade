"""How a finished recipe is presented in the 3D studio. Pure code: the plan follows the accepted recipe only.

The page draws the dish from this plan (vessel, base, main items, sauce colour, garnish) and plays the cooking
actions in `actions`, which are the recipe's own step techniques in kitchen order. A technique the recipe does not use
is never in the plan, so the chef is never shown frying a dish that is not fried.
"""

from __future__ import annotations

from app.lexicon import BY_NAME, STAPLES
from app.safety import PantryItem
from app.schemas import ChefRecipe

VESSEL = {"pasta": "pasta_bowl", "noodles": "pasta_bowl", "rice": "bowl", "soup": "soup_bowl", "stew": "soup_bowl",
          "curry": "bowl", "salad": "salad_bowl", "stir_fry": "bowl", "omelette": "plate", "sandwich": "board",
          "toast": "board", "pancakes": "plate", "roast": "plate", "pan_fried": "plate", "bowl": "bowl",
          "dessert": "dessert_plate"}
BASE_CATEGORIES = ("pasta", "grain", "bread")
MAIN_PRIORITY = ("poultry", "meat", "fish", "seafood", "egg", "legume", "vegetable", "fruit", "dairy", "nut",
                 "prepared", "baked")
ORDER = ("chop", "slice", "grate", "crack_eggs", "whisk", "mix", "season", "boil", "simmer", "steam", "fry", "saute",
         "flip", "stir", "pour", "roast", "bake", "grill", "toast", "blend", "mash", "drain", "plate", "garnish")
SAUCE_COLOUR = {"tomato": "red", "ketchup": "red", "salsa": "red", "chilli": "red", "bell pepper": "red",
                "pesto": "green", "basil": "green", "spinach": "green", "parsley": "green", "coriander": "green",
                "cream": "cream", "cheese": "cream", "milk": "cream", "yoghurt": "cream", "butter": "cream",
                "soy sauce": "brown", "gravy": "brown", "mushroom": "brown", "hoisin sauce": "brown",
                "curry powder": "yellow", "egg": "yellow", "lemon": "yellow", "mustard": "yellow",
                "peanut butter": "orange", "carrot": "orange", "sweet chilli sauce": "orange", "orange": "orange"}


def _food(ref: str, pantry: dict[str, PantryItem]) -> dict | None:
    if ref in pantry:
        food = BY_NAME[pantry[ref].food]
    elif ref in STAPLES:
        food = BY_NAME[STAPLES[ref]]
    else:
        return None
    return {"food": food.canonical, "category": food.category, "model": food.model}


def plan(recipe: ChefRecipe, pantry_items: list[PantryItem]) -> dict:
    pantry = {p.id: p for p in pantry_items}
    foods: list[dict] = []
    for ingredient in recipe.ingredients:
        food = _food(ingredient.item, pantry)
        if food and food["food"] not in {f["food"] for f in foods} and ingredient.item in pantry:
            foods.append(food)
    base = next((f for f in foods if f["category"] in BASE_CATEGORIES), None)
    mains = sorted((f for f in foods if f is not base and f["category"] in MAIN_PRIORITY),
                   key=lambda f: MAIN_PRIORITY.index(f["category"]))[:4]
    sauce_foods = [f for f in (_food(r, pantry) for r in recipe.sauce_items) if f]
    sauce = next((SAUCE_COLOUR[f["food"]] for f in sauce_foods if f["food"] in SAUCE_COLOUR),
                 "brown" if sauce_foods else "none")
    garnish = [f for f in (_food(r, pantry) for r in recipe.garnish_items) if f]
    used = {s.technique for s in recipe.steps}
    actions = [t for t in ORDER if t in used]
    if "plate" not in actions:
        actions.append("plate")
    return {"dish_type": recipe.dish_type, "vessel": VESSEL.get(recipe.dish_type, "plate"), "base": base,
            "mains": mains, "sauce": sauce, "garnish": garnish[0] if garnish else None, "actions": actions}
