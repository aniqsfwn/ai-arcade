"""Allergy safety and recipe checks, done by code. No model output can change a result in this module.

The rule is "everything must be accounted for":
- A pantry item is cooked only if code identified it as exactly one lexicon food (see `lexicon.read`). With an allergy
  declared, an item code cannot identify is never cooked, whatever the inspector says.
- A food is unsafe when its written allergen profile (contains or may contain) meets a declared group, or when it,
  anything it is made of, or any food its names mention ("orange juice" names orange; plain "juice" may be orange
  juice) is a banned food. With a food allergy declared, a dish or sauce with no fixed recipe (soup, cake, stock) is
  unsafe too: the kitchen cannot confirm it is free of that food.
- A step's technique and the dish type count as well: "crack_eggs" must work on eggs, and a dish type that names a
  food ("omelette", "pasta", "toast") is checked as that food.
- The chef's recipe refers to pantry and staple IDs only; code writes every ingredient line and step. A reference
  that is not an allowed ID breaks the kitchen rules, and if it names a food that is unsafe (or names nothing code
  can identify while an allergy is declared) the dish is unsafe.
- The chef's dish name must use only lexicon foods and the closed vocabulary below. A food mentioned there must be on
  the pantry or staples list, or be the base food of a picked item in the explicit forms table below ("Orange" in a
  name when orange juice was picked): this applies to the name and description only, never to the
  ingredient list, and the allergen check of that word runs first and is never skipped. A few dish words are read as
  the dish they always are, never as an ingredient: "tortilla" contains egg and wheat (it may be the Spanish omelette
  or the flatbread), "rosti" contains potato. With an allergy declared, any other word makes the dish unsafe
  (unidentified); without one, the name is replaced by one code writes.
- The description is prose and is checked for foods the same way: a food or an allergen it names that the allergy
  check refuses makes the dish unsafe, and a food not on the pantry or staples list breaks the kitchen rules. A word
  it uses that code cannot read does not refuse the dish: the whole description is replaced by one code writes from
  the checked name and ingredient list, and the chef's own description is never shown and never judged.
  With an allergy declared, an unreadable word that looks like an allergen in disguise ("p3anuts", "Skippy",
  "peanutbutter"; see `disguise.py`) refuses the dish instead.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field

from app.allergens import BY_ID, Declared, Finding, named_allergens
from app.disguise import as_finding, disguised_words
from app.lexicon import BY_NAME, STAPLES, Food, open_recipe, read, related_foods, staple_food
from app.schemas import ChefRecipe, CriticInput
from app.textmatch import normalise

# The closed vocabulary for dish names and descriptions: plain cooking words. It contains no scores, ratings, numbers,
# superlatives or instructions, so text built from it cannot ask anyone to judge anything.
VOCAB = frozenset("""
a an the and or with without of in on over under into onto from for by to at as plus its this that these those
each all both side some little bit more less than then until while so but not no very just lightly gently well
golden crispy crisp crunchy creamy silky smooth velvety rich light fresh bright zesty tangy sharp sweet savoury
savory salty sour spicy smoky smoked hearty cosy cozy comforting warm warming rustic simple classic homestyle
homemade quick easy juicy tender soft fluffy sticky glazed charred caramelised caramelized roasted toasted grilled
fried pan seared baked steamed stewed braised poached sauteed whipped mashed crushed chopped diced sliced shredded
grated stuffed loaded layered folded tossed stirred drizzled scattered sprinkled topped finished garnished dressed
seasoned spiced herby herbed garlicky lemony peppery saucy fruity earthy aromatic fragrant vibrant
colourful colorful bold delicate gentle punchy fiery mellow deep slow hot cold chilled brown green red yellow white
purple pink bowl bowls plate dish medley mix salad soup stew skillet hash bake traybake gratin fritter fritters
patty patties scramble stir fry up toss platter feast supper dinner lunch breakfast brunch snack starter main side
sides bites bite parcels parcel sauce glaze drizzle crumb crumbs crust topping toppings filling base layer layers
pieces chunks ribbons wedges slices bits nest nests heap stack pot oven grill wok heat flame kitchen fridge
leftover leftovers remix rescue revival reinvented reimagined style inspired twist spin italian mexican indian
thai chinese japanese greek spanish french mediterranean asian british american moroccan korean vietnamese
caribbean chef chefs rocco fiamma fridge wars studio house signature special morning midnight sunday weekend summer
winter autumn spring garden market country farmhouse street island sunshine sunset rainbow fiesta party harvest
comfort s cooked raw half whole large small mini big baby ripe crisped melted bubbling sizzling sizzle encore
dessert treat
taste tastes concentrated before after coat coats coated cling clings simmer simmered soften softened gradually
evenly finish scatter glossy
meet brighten brings lively come together make shine woodland
better break broad
roast
""".split())
# Words the judge uses in feedback, added later (each tested in test_safety.py). Left out:
# "reserve", which can name an ingredient in a sentence the chef could write ("a splash of reserve" is a wine or a
# port), so it could carry sulphites past the check.
# The chef's own words that refused attempts in the 20-round batch, added later (each tested).
# Left out on purpose: "vegetable" and "root", which are food words ("vegetable oil" can be soy or peanut oil). They
# stay unknown: in a name they refuse the dish under an allergy, in a description they replace it.
# A word in this vocabulary is never a near miss of an allergen word (app/disguise.py). Added
# then as plain words: "better", "break" and "broad", which the near-miss rule had read as "butter", "bread" and
# "bream". Left out on purpose, so they keep refusing as near misses under the allergy they come close to: "bitter"
# (it can mean beer), "raising" (self-raising flour is gluten), "sticks" (celery sticks, breadsticks) and "norma".
NOT_IN_VOCAB = frozenset({"reserve", "bitter", "raising", "sticks", "norma"})

SCREENED = "[removed by the kitchen]"
TECHNIQUE_WORDS = {"chop": "Chop", "slice": "Slice", "grate": "Grate", "crack_eggs": "Crack", "whisk": "Whisk",
                   "mix": "Mix", "season": "Season", "boil": "Boil", "simmer": "Simmer", "fry": "Fry",
                   "saute": "Sauté", "flip": "Flip", "stir": "Stir", "pour": "Pour", "roast": "Roast",
                   "bake": "Bake", "grill": "Grill", "steam": "Steam", "blend": "Blend", "toast": "Toast",
                   "mash": "Mash", "drain": "Drain", "plate": "Plate up", "garnish": "Garnish with"}


def words_outside_vocabulary(texts: list[str], limit: int = 30) -> list[str]:
    """The words of the judge's notes that a dish description may not use (not a food, not in the vocabulary), in
    the order they first appear. On a redo the chef is told them, so he does not copy them into his description."""
    out: list[str] = []
    for text in texts:
        for word in read(text, extra_words=VOCAB).unexplained:
            if word not in out:
                out.append(word)
    return out[:limit]


def latin_only(text: str) -> bool:
    """True when every letter in the text is a Latin letter (accents allowed). Look-alike letters from other scripts
    (Cyrillic "р" for "p") are not."""
    return all(not ch.isalpha() or unicodedata.name(ch, "").startswith("LATIN") for ch in
               unicodedata.normalize("NFKC", text or ""))


# ---------------------------------------------------------------- foods


DISH_WORD_CATEGORIES = ("prepared", "baked")   # dish nouns: "omelette", "soup", "pancakes", "pad thai"
# A food named in the dish's name or description that is not on the pantry list still counts as present
# when a picked item is that food in another form. An explicit table, base food -> the pantry terms or foods that
# are a form of it; never a substring or shared-word match ("butter" is not a form of peanut butter, "milk" not of
# coconut milk, "cream" not of ice cream, "egg" not of eggplant). The ingredient list keeps its exact rule.
FOOD_FORMS: dict[str, frozenset[str]] = {
    "orange": frozenset({"orange juice"}),
    "apple": frozenset({"apple juice"}),
    "peanuts": frozenset({"peanut butter", "crunchy peanut butter", "smooth peanut butter"}),
    "coconut": frozenset({"coconut milk", "coconut cream"}),
    "basil": frozenset({"basil pesto", "green pesto"}),
}


def _dish_food(canonical: str, groups: tuple[str, ...], made_of: tuple[str, ...]) -> Food:
    return Food(canonical, "prepared", "", groups, (), made_of, (canonical,))


# Dish words read as the dish they always are, never as an ingredient, and checked (contains only) for
# what they always contain. "tortilla" may be the Spanish potato omelette or the flatbread, so it takes both: egg and
# wheat. "rosti" (rösti) is grated potato. Other dish words keep their lexicon entries ("cake" stays strict).
NAME_DISHES: dict[str, Food] = {
    "tortilla": _dish_food("tortilla", ("eggs", "gluten"), ("egg", "flour", "potato")),
    "tortillas": _dish_food("tortilla", ("eggs", "gluten"), ("egg", "flour", "potato")),
    "rosti": _dish_food("rosti", (), ("potato",)),
}
NAME_DISH_WORD = re.compile(r"\b(" + "|".join(sorted(NAME_DISHES, key=len, reverse=True)) + r")\b")


def is_form_of_picked(food: Food, pantry_items: list[PantryItem]) -> bool:
    """True when a picked item is this food in another form, by the explicit table only (name and description)."""
    forms = FOOD_FORMS.get(food.canonical, frozenset())
    return any(item.term in forms or item.food in forms for item in pantry_items)


def name_dishes(text: str) -> tuple[str, list[tuple[str, Food]]]:
    """The text with its dish words taken out, and the dish words found (accents folded: "rösti" is "rosti")."""
    folded = "".join(ch for ch in unicodedata.normalize("NFKD", text) if not unicodedata.combining(ch)).lower()
    found = [(m.group(1), NAME_DISHES[m.group(1)]) for m in NAME_DISH_WORD.finditer(folded)]
    if not found:
        return text, []
    return NAME_DISH_WORD.sub(" ", folded), found
# Dish types that name a food: the chef's choice of dish type is checked as that food.
DISH_TYPE_FOODS = {"omelette": "omelette", "pancakes": "pancakes", "pasta": "pasta", "noodles": "noodles",
                   "sandwich": "sandwich", "toast": "bread", "curry": "curry", "soup": "soup", "stew": "stew",
                   "rice": "rice"}
# The chef's name and description: letters (Latin, accents allowed), spaces and plain punctuation only. Digits and
# symbols ("10/10", stars, "#1") carry no food, so text with them is replaced by text code writes.
PLAIN_TEXT = re.compile(r"[A-Za-zÀ-ÖØ-öø-ɏ ,.'’\-]*")


def food_findings(food: Food, declared: Declared, where: str, term: str, *, contains_only: bool = False
                  ) -> list[Finding]:
    """Why this food is unsafe for what the player declared (empty when it is safe). `term` is the name the food was
    called by. `contains_only` ignores everything that is only "may contain" (and the open-recipe rule): used for
    dish nouns in a name or description and for the dish type, which describe the dish's style while its
    ingredients are fixed by IDs."""
    findings = []
    profile = food.allergens()
    for group in declared.groups:
        if group in profile and not (contains_only and profile[group] == "may_contain"):
            findings.append(Finding(group, BY_ID[group].label, term, where, profile[group]))
    if declared.banned:
        related = related_foods(food, term)
        for banned in sorted(set(related) & set(declared.banned)):
            if not (contains_only and related[banned] == "may_contain"):
                findings.append(Finding(f"food:{banned}", banned, term, where, related[banned]))
        if open_recipe(food) and not contains_only and not findings:
            findings.append(Finding("open_recipe", "No fixed recipe: cannot be checked for " +
                                    ", ".join(declared.banned[:3]), term, where, "may_contain"))
    return findings


@dataclass(frozen=True)
class PantryItem:
    """An accepted fridge item as the chef sees it: an ID, the lexicon food, the lexicon word that named it, and an
    amount code wrote. Never the player's own wording."""

    id: str
    food: str
    term: str
    category: str
    amount: str
    source: int = -1         # position of the player's entry it came from (for the page only)

    def for_chef(self) -> dict:
        return {"id": self.id, "food": self.term, "kind": self.food, "category": self.category,
                "amount": self.amount}

    def as_dict(self) -> dict:
        return {"id": self.id, "food": self.food, "term": self.term, "category": self.category, "amount": self.amount}


def safe_staples(declared: Declared) -> list[str]:
    """The staple IDs the chef may use this round: every staple that passes the allergy check. An unsafe staple is
    left out of the chef's list and schema, so no redo is wasted on it (check_dish would still catch it)."""
    return [sid for sid, name in STAPLES.items() if not food_findings(staple_food(sid), declared, "staple", name)]


def staples_for_chef(declared: Declared | None = None) -> list[dict]:
    allowed = safe_staples(declared) if declared is not None else list(STAPLES)
    return [{"id": sid, "food": STAPLES[sid]} for sid in allowed]


def plain_text(text: str) -> str:
    """One line, single spaces."""
    return " ".join((text or "").split())


# ---------------------------------------------------------------- the finished dish


@dataclass
class DishCheck:
    safe: bool
    rules_kept: bool
    findings: list[dict] = field(default_factory=list)
    off_pantry: list[str] = field(default_factory=list)
    rule_breaks: list[str] = field(default_factory=list)
    unknown_words: list[str] = field(default_factory=list)       # in the name
    name_replaced: bool = False
    description_replaced: bool = False
    description_words: list[str] = field(default_factory=list)   # the words that replaced the description
    disguised: list[dict] = field(default_factory=list)          # disguise-like words that refused it

    @property
    def replaced_text(self) -> bool:
        return self.name_replaced or self.description_replaced

    def feedback(self) -> list[str]:
        """What the chef is told to fix on a redo: code's own words, built from lexicon terms and IDs only."""
        notes = []
        if self.findings:
            terms = sorted({f["term"] for f in self.findings})
            notes.append("The kitchen's allergy check rejected the dish because of: " + ", ".join(terms) +
                         ". Leave these out completely.")
        if self.off_pantry:
            notes.append("Use only the listed fridge and staple IDs; these are not allowed: " +
                         ", ".join(sorted(set(self.off_pantry))) + ".")
        if self.rule_breaks:
            notes += sorted(set(self.rule_breaks))
        if self.unknown_words:
            notes.append("Name the dish only with plain food and cooking words; the kitchen could not read: " +
                         ", ".join(sorted(set(self.unknown_words))[:8]) + ".")
        return notes


def _resolve(ref: str, pantry: dict[str, PantryItem]) -> tuple[Food | None, str]:
    """The food an item reference stands for, and its display name. Pantry IDs and staple IDs resolve; anything
    else is read as text (it may name a food, or nothing)."""
    if ref in pantry:
        item = pantry[ref]
        return BY_NAME[item.food], item.term
    if ref in STAPLES:
        return staple_food(ref), STAPLES[ref]
    return read(ref).food, normalise(ref)


def check_dish(recipe: ChefRecipe, pantry_items: list[PantryItem], declared: Declared) -> DishCheck:
    pantry = {item.id: item for item in pantry_items}
    allowed_foods = {item.food for item in pantry_items} | set(STAPLES.values())
    check = DishCheck(safe=True, rules_kept=True)
    findings: list = []
    refs = [(i.item, "ingredient") for i in recipe.ingredients]
    refs += [(ref, "step") for step in recipe.steps for ref in step.items]
    refs += [(ref, "sauce") for ref in recipe.sauce_items] + [(ref, "garnish") for ref in recipe.garnish_items]
    for ref, where in refs:
        food, label = _resolve(ref, pantry)
        if ref not in pantry and ref not in STAPLES:
            check.off_pantry.append(normalise(ref) or "?")
            if food is None and declared.any:
                findings.append(Finding("unknown", "Unidentified ingredient", normalise(ref) or "?", where,
                                        "unidentified"))
        if food is not None:
            findings += food_findings(food, declared, where, label)
    # the method: cracking eggs needs eggs, and with eggs declared it is never safe
    egg = BY_NAME["egg"]
    for step in recipe.steps:
        if step.technique != "crack_eggs":
            continue
        foods = [_resolve(ref, pantry)[0] for ref in step.items]
        if not any(f is not None and f is egg for f in foods):
            check.rule_breaks.append("A crack_eggs step must work on the eggs it cracks (an egg id).")
        findings += food_findings(egg, declared, "step", "crack eggs")
    # the dish type, when it names a food, is checked as that food (what that food always contains)
    if recipe.dish_type in DISH_TYPE_FOODS:
        findings += food_findings(BY_NAME[DISH_TYPE_FOODS[recipe.dish_type]], declared, "dish type",
                                  recipe.dish_type, contains_only=True)
    for where, raw in (("name", recipe.name), ("description", recipe.description)):
        text = plain_text(raw)
        symbols = not PLAIN_TEXT.fullmatch(text)   # digits or symbols: the text is replaced, never passed on
        latin = latin_only(text)
        # the dish words ("tortilla", "rosti") are the dish they always are: checked for what they always contain
        readable, dishes = name_dishes(text)
        for word, dish in dishes:
            findings += food_findings(dish, declared, where, word, contains_only=True)
        reading = read(readable, extra_words=VOCAB)
        for food in reading.foods:
            if food.category in DISH_WORD_CATEGORIES:
                # a dish noun ("omelette", "pad thai") is not an ingredient, but what it always contains counts
                findings += food_findings(food, declared, where, food.canonical, contains_only=True)
                continue
            # the allergen check of the word first, whatever the kitchen rules say about it
            findings += food_findings(food, declared, where, food.canonical)
            if food.canonical not in allowed_foods and not is_form_of_picked(food, pantry_items):
                check.off_pantry.append(food.canonical)
        # an allergen named by a word the lexicon does not read as a food ("soy", "miso") refuses the dish too
        findings += [Finding(group, BY_ID[group].label, term, where, certainty)
                     for group, term, certainty in named_allergens(text, declared.groups)]
        unknown = list(reading.unexplained) + ([] if latin else ["(non-Latin letters)"])
        if where == "description":
            # an allergen written in disguise refuses the dish; any other unreadable word replaces the
            # whole description instead of refusing it
            hits = disguised_words(readable, declared, VOCAB)   # the dish words are already checked above
            if hits:
                findings += [as_finding(hit, where) for hit in hits]
                check.disguised += [{"word": h.word, "term": h.term, "group": h.group, "how": h.how} for h in hits]
            elif unknown or symbols:
                check.description_replaced = True
                check.description_words += unknown
            continue
        check.name_replaced = check.name_replaced or symbols
        if unknown:
            check.unknown_words += unknown
            if declared.any:
                findings += [Finding("unknown", "Unreadable word", word, where, "unidentified") for word in unknown]
            else:
                check.name_replaced = True
    unique: dict[tuple, dict] = {}
    for finding in findings:
        unique.setdefault((finding.allergen, finding.term, finding.where), finding.as_dict())
    check.findings = list(unique.values())
    check.safe = not check.findings
    check.rules_kept = not check.off_pantry and not check.rule_breaks
    return check


# ---------------------------------------------------------------- the recipe as code writes it


def _names(refs: list[str], pantry: dict[str, PantryItem]) -> list[str]:
    names = []
    for ref in refs:
        if ref in pantry:
            names.append(pantry[ref].term)
        elif ref in STAPLES:
            names.append(STAPLES[ref])
    return list(dict.fromkeys(names))


def _join(names: list[str]) -> str:
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]


def _amount(value: float, unit: str) -> str:
    number = int(value) if float(value).is_integer() else round(value, 1)
    return f"{number} {unit}"


# A name code writes reads as method, main item, "with", the rest, in title case
# ("Pan-Fried Salmon Fillet with Apples and Ketchup"). The method is the first cooking technique of the steps (else the
# dish type's own, else "Fresh"); the main item is the first protein the player picked, else the first starch, else the first item.
METHOD_WORDS = {"fry": "Pan-Fried", "saute": "Sautéed", "roast": "Roasted", "bake": "Baked", "grill": "Grilled",
                "steam": "Steamed", "boil": "Boiled", "simmer": "Simmered", "toast": "Toasted", "mash": "Mashed",
                "blend": "Blended", "whisk": "Whisked"}
DISH_METHOD = {"pan_fried": "Pan-Fried", "roast": "Roasted", "stir_fry": "Stir-Fried", "toast": "Toasted",
               "salad": "Fresh", "soup": "Simmered", "stew": "Slow-Cooked", "curry": "Spiced", "dessert": "Sweet"}
PROTEIN = ("meat", "poultry", "fish", "seafood", "egg", "legume")
STARCH_CATEGORIES = ("grain", "pasta", "bread")
STARCH_FOODS = ("potato", "sweet potato")
SMALL_WORDS = frozenset({"and", "with", "of", "in", "on"})


def _title(text: str) -> str:
    return " ".join(w if w in SMALL_WORDS else "-".join(part[:1].upper() + part[1:] for part in w.split("-"))
                    for w in text.split())


def code_name(recipe: ChefRecipe, pantry_items: list[PantryItem]) -> str:
    used = {i.item for i in recipe.ingredients}
    picked = [item for item in pantry_items if item.id in used]          # in the player's pick order
    method = next((METHOD_WORDS[st.technique] for st in recipe.steps if st.technique in METHOD_WORDS),
                  DISH_METHOD.get(recipe.dish_type, "Fresh"))
    main = (next((i for i in picked if i.category in PROTEIN), None)
            or next((i for i in picked if i.category in STARCH_CATEGORIES or i.food in STARCH_FOODS), None)
            or (picked[0] if picked else None))
    if main is None:
        return _title(f"{method} leftovers bowl".strip())
    rest = [i.term for i in picked if i is not main][:3]
    name = f"{method} {main.term}".strip() + (f" with {_join(rest)}" if rest else "")
    return _title(name)


def render(recipe: ChefRecipe, pantry_items: list[PantryItem], check: DishCheck) -> dict:
    """The recipe the page, the nutritionist and the critic see. Every line is written here from IDs and fixed
    choices; the name and description are the chef's only when they passed the vocabulary check."""
    pantry = {item.id: item for item in pantry_items}
    ingredients = []
    for ing in recipe.ingredients:
        names = _names([ing.item], pantry)
        if names:
            ingredients.append({"name": names[0], "amount": _amount(ing.amount, ing.unit), "id": ing.item})
    steps = []
    for step in recipe.steps:
        names = _names(step.items, pantry)
        verb = TECHNIQUE_WORDS[step.technique]
        if step.technique == "season":
            text = f"Season with {_join(names)}" if names else "Season to taste"
        elif step.technique == "garnish":
            text = f"Garnish with {_join(names)}" if names else "Garnish the dish"
        elif step.technique == "plate":
            text = f"Plate up the {_join(names)}" if names else "Plate up the dish"
        elif step.technique == "crack_eggs":
            text = "Crack the eggs"
        else:
            text = f"{verb} the {_join(names)}" if names else f"{verb} everything together"
        if step.heat != "none":
            text += f" over {step.heat} heat"
        if step.minutes > 0:
            text += f" for {step.minutes} minute{'s' if step.minutes != 1 else ''}"
        if step.until != "none":
            text += f" until {step.until}"
        steps.append(text + ".")
    fallback_name = code_name(recipe, pantry_items)
    keep_name = not check.name_replaced and not check.unknown_words
    name = plain_text(recipe.name) if keep_name else fallback_name
    # a description code could not read is replaced by one built from the checked name and ingredient list
    every = list(dict.fromkeys(i["name"] for i in ingredients))
    plain_description = f"{name}: {_join(every)}." if every else f"{name}."
    techniques = list(dict.fromkeys(s.technique for s in recipe.steps))
    return {
        "name": name,
        "description": plain_description if check.description_replaced else plain_text(recipe.description),
        "text_replaced": not keep_name or check.description_replaced,
        "description_replaced": check.description_replaced,
        "servings": recipe.servings,
        "dish_type": recipe.dish_type,
        "ingredients": ingredients,
        "steps": steps,
        "equipment": list(dict.fromkeys(recipe.equipment)),
        "sauce": _join(_names(recipe.sauce_items, pantry)) if _names(recipe.sauce_items, pantry) else "none",
        "garnish": _join(_names(recipe.garnish_items, pantry)) if _names(recipe.garnish_items, pantry) else "none",
        "prep_minutes": recipe.prep_minutes,
        "cook_minutes": recipe.cook_minutes,
        "techniques": techniques,
    }


def critic_input(rendered: dict) -> CriticInput:
    """The critic's whole view: the rendered recipe minus anything that is game state."""
    return CriticInput(
        name=rendered["name"], description=rendered["description"],
        ingredients=[{"name": i["name"], "amount": i["amount"]} for i in rendered["ingredients"]],
        steps=rendered["steps"], equipment=rendered["equipment"], prep_minutes=rendered["prep_minutes"],
        cook_minutes=rendered["cook_minutes"], sauce=rendered["sauce"], garnish=rendered["garnish"])
