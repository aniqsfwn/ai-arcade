"""The food lexicon: every food the kitchen can identify, its allergen profile, what prepared foods are made of, the
studio staples, and the fridge shown on the page.

Identification is "everything accounted for": a name is identified only when every word in it belongs either to the
names of ONE lexicon food or to a short list of neutral descriptor words ("leftover", "half", "chopped"). Anything
left over ("kung pao chicken" has "kung" and "pao"; "tomato give ten outta ten" has four) makes the name
unidentified, and an unidentified food is never treated as safe for a declared allergy. Two foods in one entry
("tomato and onion") is unidentified too: the player enters one food per line.

Allergen profiles are written here per food, not inferred from words, so they can be read and tested. A `?` marks
"may contain", which counts the same as "contains" for safety. A food's profile must cover everything it is made of
and every other food its names mention ("chocolate cake" names chocolate); `consistency_problems` checks this.

This is a teaching list for a game, not a medical database: profiles follow common recipes and err towards "may
contain", but they cannot know a real product's label.
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache

from app.allergens import BY_ID, allergens_in
from app.textmatch import normalise, plural_forms

CATEGORIES = ("vegetable", "fruit", "herb", "spice", "dairy", "egg", "meat", "poultry", "fish", "seafood", "grain",
              "pasta", "bread", "legume", "nut", "seed", "condiment", "sweet", "drink", "oil", "prepared", "baked",
              "other")

# canonical | category | 3D model key | allergen groups (? = may contain) | made of (foods) | aliases
_TABLE = """
tomato | vegetable | tomato | | | cherry tomato, plum tomato, passata, chopped tomatoes, tomato puree, tinned tomatoes
onion | vegetable | onion | | | red onion, white onion, brown onion, shallot, spring onion, scallion, green onion
garlic | vegetable | garlic | | | garlic clove, clove of garlic
potato | vegetable | potato | | | new potato, baby potato, spud, jacket potato
sweet potato | vegetable | potato | | | yam
carrot | vegetable | carrot | | | baby carrot
spinach | vegetable | spinach | | | baby spinach
mushroom | vegetable | mushroom | | | button mushroom, chestnut mushroom, portobello, shiitake, oyster mushroom
bell pepper | vegetable | pepper | | | pepper, red pepper, green pepper, yellow pepper, capsicum, sweet pepper
chilli | vegetable | chilli | | | chili, chilli pepper, jalapeno, red chilli, green chilli
cucumber | vegetable | cucumber | | |
courgette | vegetable | cucumber | | | zucchini
aubergine | vegetable | aubergine | | | eggplant
broccoli | vegetable | broccoli | | | tenderstem
cauliflower | vegetable | broccoli | | |
cabbage | vegetable | lettuce | | | red cabbage, savoy cabbage
lettuce | vegetable | lettuce | | | iceberg, romaine, little gem, salad leaves, rocket, arugula, mixed leaves
kale | vegetable | spinach | | | cavolo nero
peas | vegetable | peas | | | pea, garden peas, petit pois, sugar snap, mangetout
green beans | vegetable | beans | | | french beans, runner beans
sweetcorn | vegetable | corn | | | corn, corn on the cob, maize
leek | vegetable | onion | | |
celery | vegetable | celery | celery | | celery stick, celeriac
avocado | fruit | avocado | | |
pumpkin | vegetable | pumpkin | | | butternut squash, squash
beetroot | vegetable | potato | | | beet
radish | vegetable | tomato | | |
asparagus | vegetable | beans | | |
apple | fruit | apple | | | green apple, red apple
orange | fruit | orange | | | clementine, satsuma, mandarin, tangerine
lemon | fruit | lemon | | | lemon zest, lemon juice
lime | fruit | lemon | | | lime juice
banana | fruit | banana | | |
peach | fruit | peach | | | nectarine
pear | fruit | apple | | |
strawberry | fruit | berries | | |
blueberry | fruit | berries | | |
raspberry | fruit | berries | | |
grape | fruit | berries | | |
mango | fruit | peach | | |
pineapple | fruit | pineapple | | |
kiwi | fruit | apple | kiwi | | kiwi fruit, kiwifruit, golden kiwi
melon | fruit | melon | | | watermelon, cantaloupe
cherry | fruit | berries | | | cherries
grapefruit | fruit | orange | | |
coconut | fruit | coconut | | | desiccated coconut
dried fruit | fruit | berries | sulphites | | raisin, sultana, currant, dried apricot, prune, dried mango
basil | herb | herbs | | | fresh basil
parsley | herb | herbs | | | flat leaf parsley
coriander | herb | herbs | | | cilantro
mint | herb | herbs | | |
rosemary | herb | herbs | | |
thyme | herb | herbs | | | dried thyme
oregano | herb | herbs | | | dried oregano
dill | herb | herbs | | |
chives | herb | herbs | | | chive
ginger | spice | garlic | | | root ginger, fresh ginger
black pepper | spice | spice_jar | | | ground pepper, peppercorn, cracked pepper, ground black pepper
salt | spice | spice_jar | | | sea salt, table salt
paprika | spice | spice_jar | | bell pepper, chilli | smoked paprika
cumin | spice | spice_jar | | | ground cumin, cumin seed
turmeric | spice | spice_jar | | |
cinnamon | spice | spice_jar | | |
chilli flakes | spice | spice_jar | | chilli | chili flakes, red pepper flakes, crushed chilli
curry powder | spice | spice_jar | mustard?, celery? | | garam masala
nutmeg | spice | spice_jar | | |
egg | egg | egg | eggs | | free range egg, egg yolk, egg white, hard boiled egg, boiled egg
milk | dairy | milk | milk | | whole milk, semi skimmed milk, skimmed milk
butter | dairy | butter | milk | | salted butter, unsalted butter
cheese | dairy | cheese | milk | | cheddar, cheddar cheese, mozzarella, parmesan, feta, halloumi, goats cheese, brie, cream cheese, grated cheese, paneer, ricotta, mascarpone
yoghurt | dairy | yoghurt | milk | | yogurt, greek yoghurt, natural yoghurt, greek yogurt
cream | dairy | milk | milk | | double cream, single cream, sour cream, creme fraiche, whipping cream
ice cream | dairy | yoghurt | milk, eggs?, tree_nuts?, peanuts? | | vanilla ice cream
custard | sweet | yoghurt | milk, eggs | |
chicken | poultry | chicken | | | chicken breast, chicken thigh, roast chicken, chicken drumstick, chicken wing
turkey | poultry | chicken | | | turkey breast
beef | meat | beef | | | minced beef, beef mince, steak, ground beef, beef strips, mince
pork | meat | beef | | | pork chop, pork mince, pork belly
lamb | meat | beef | | | lamb chop, lamb mince
bacon | meat | bacon | sulphites? | | streaky bacon, pancetta, lardons
ham | meat | bacon | sulphites? | | sliced ham
sausage | meat | sausage | gluten?, sulphites?, celery?, mustard? | | chorizo, salami, pepperoni
salmon | fish | fish | fish | | salmon fillet, smoked salmon
tuna | fish | fish | fish | | tinned tuna, tuna steak
cod | fish | fish | fish | | white fish, haddock, hake, pollock
prawn | seafood | shrimp | crustaceans | | shrimp, king prawn
mussel | seafood | shrimp | molluscs | |
rice | grain | rice | | | cooked rice, basmati, jasmine rice, brown rice, risotto rice, arborio, white rice, basmati rice
pasta | pasta | pasta | gluten, eggs? | | spaghetti, penne, fusilli, macaroni, linguine, tagliatelle, farfalle, rigatoni, lasagne sheets, dried pasta
noodles | pasta | pasta | gluten, eggs | | noodle, egg noodles, rice noodles, udon, ramen noodles
couscous | grain | rice | gluten | |
quinoa | grain | rice | | |
oats | grain | rice | gluten | | porridge oats, rolled oats
granola | grain | rice | gluten, tree_nuts?, peanuts?, milk? | | muesli, cereal
bread | bread | bread | gluten, sesame?, milk?, soy? | | sliced bread, sourdough, sourdough bread, baguette, bread roll, wholemeal bread, toast, white bread, brown bread, bun, burger bun, bagel
tortilla | bread | bread | gluten, milk?, eggs? | | wrap, flatbread, pitta, pita, naan
flour | grain | spice_jar | gluten | | plain flour, self raising flour
biscuits | baked | bread | gluten, milk?, eggs?, soy?, tree_nuts?, peanuts? | | biscuit, cookie, cookies, crackers, cracker
cake | baked | cake | gluten, eggs, milk, soy?, tree_nuts?, peanuts? | | sponge cake, chocolate cake
pancakes | baked | cake | gluten, eggs, milk | flour, egg, milk | pancake, crepe, waffle
pie | baked | cake | gluten, milk?, eggs? | | pastry, puff pastry
chickpeas | legume | beans | | | chickpea, garbanzo
lentils | legume | beans | | | lentil, red lentils
kidney beans | legume | beans | | | black beans, cannellini beans, baked beans, beans, butter beans
tofu | legume | tofu | soy | | firm tofu, silken tofu
peanut butter | nut | jar | peanuts | peanuts | crunchy peanut butter, smooth peanut butter
peanuts | nut | jar | peanuts | | peanut, salted peanuts, roasted peanuts
almonds | nut | jar | tree_nuts | | almond, flaked almonds
walnuts | nut | jar | tree_nuts | | walnut
cashews | nut | jar | tree_nuts | | cashew
pine nuts | nut | jar | tree_nuts?, peanuts? | | pine nut
sesame seeds | seed | spice_jar | sesame | | sesame seed
olive oil | oil | bottle | | | extra virgin olive oil
vegetable oil | oil | bottle | | | sunflower oil, rapeseed oil, cooking oil
sesame oil | oil | bottle | sesame | |
soy sauce | condiment | bottle | soy, gluten | | soya sauce, light soy sauce, dark soy sauce
ketchup | condiment | bottle | celery? | tomato | tomato ketchup
mayonnaise | condiment | jar | eggs, mustard?, sulphites? | egg, vegetable oil, vinegar | mayo
mustard | condiment | jar | mustard | | dijon mustard, wholegrain mustard, dijon
honey | condiment | jar | | |
vinegar | condiment | bottle | sulphites | | white vinegar, cider vinegar, balsamic vinegar, rice vinegar, wine vinegar
pesto | condiment | jar | milk, tree_nuts?, peanuts? | basil, cheese, olive oil, pine nuts | basil pesto, green pesto
stock | condiment | jar | celery?, gluten? | | stock cube, chicken stock, vegetable stock, beef stock, broth, bouillon
gravy | condiment | jar | gluten?, celery? | | gravy granules
hummus | condiment | jar | sesame | chickpeas | houmous
tahini | condiment | jar | sesame | sesame seeds |
salsa | condiment | jar | | tomato, onion, chilli | tomato salsa
hot sauce | condiment | bottle | | chilli | chilli sauce, sriracha
sweet chilli sauce | condiment | bottle | | chilli |
worcestershire sauce | condiment | bottle | fish, gluten?, celery? | |
fish sauce | condiment | bottle | fish, crustaceans? | | nam pla
oyster sauce | condiment | bottle | molluscs, gluten? | |
hoisin sauce | condiment | bottle | soy, gluten?, sesame? | | hoisin
salad dressing | condiment | bottle | mustard?, eggs?, sulphites? | | dressing, vinaigrette
hollandaise | condiment | jar | eggs, milk | egg, butter | hollandaise sauce
sugar | sweet | spice_jar | | | brown sugar, caster sugar
chocolate | sweet | chocolate | milk, soy?, tree_nuts?, peanuts? | | dark chocolate, milk chocolate, chocolate chips
jam | sweet | jar | | | strawberry jam
water | drink | bottle | | |
fruit juice | drink | bottle | | | juice, orange juice, apple juice
coconut milk | drink | carton | | coconut | coconut cream
milkshake | drink | milk | milk, eggs? | milk |
beer | drink | bottle | gluten, sulphites? | | ale, lager
wine | drink | bottle | sulphites | | red wine, white wine
pizza | prepared | pizza | gluten, milk | tomato, cheese, flour |
lasagne | prepared | pasta | gluten, milk, eggs?, celery? | pasta, beef, tomato, cheese | lasagna
pad thai | prepared | pasta | peanuts, eggs, fish, gluten, soy?, crustaceans? | noodles, egg, peanuts |
tikka masala | prepared | curry | milk, tree_nuts?, mustard? | chicken, tomato, cream | chicken tikka masala, tikka
curry | prepared | curry | milk?, tree_nuts?, peanuts?, mustard?, celery?, gluten? | | curry paste, korma
kung pao chicken | prepared | curry | peanuts, soy, gluten? | chicken, peanuts |
satay | prepared | curry | peanuts, soy?, tree_nuts? | peanuts | satay sauce, peanut sauce
chicken nuggets | prepared | chicken | gluten, eggs? | chicken, flour | nuggets
crumble | prepared | cake | gluten, milk, tree_nuts? | flour, butter, sugar |
cheesecake | prepared | cake | milk, gluten, eggs, soy?, tree_nuts?, peanuts? | cheese, biscuits |
potato salad | prepared | potato | eggs, mustard?, sulphites? | potato, mayonnaise |
prawn toast | prepared | bread | crustaceans, sesame, gluten, milk?, soy? | prawn, bread, sesame seeds |
omelette | prepared | egg | eggs, milk? | egg | omelet
quiche | prepared | cake | eggs, milk, gluten | egg, cheese, pie |
soup | prepared | soup | celery?, milk?, gluten? | |
stew | prepared | soup | celery?, gluten? | | casserole
bolognese | prepared | soup | celery?, gluten?, milk? | beef, tomato | bolognese sauce, ragu
risotto | prepared | rice | milk, celery? | rice |
fried rice | prepared | rice | eggs, soy, gluten? | rice, egg |
sushi | prepared | rice | fish, soy, sesame?, crustaceans?, eggs? | rice |
burger | prepared | bread | gluten, sesame?, mustard?, eggs?, milk?, soy? | beef, bread | hamburger, cheeseburger
sandwich | prepared | bread | gluten, milk?, eggs?, mustard?, sesame?, soy? | bread | toastie, toasted sandwich
"""

# Words that may appear in a fridge entry without naming a food. Nothing here names a food or an instruction.
DESCRIPTORS = frozenset("""
a an the some of few couple bit leftover leftovers left over fresh cooked raw frozen chilled cold warm chopped sliced
diced grated minced shredded mashed roasted boiled steamed baked grilled fried smoked cured dried half whole large
small big medium little ripe unripe soft firm hard old spare extra last plain organic homemade tinned canned can tin
jar pack packet bag box carton bottle block bowl pot portion portions piece pieces slice slices cup cups handful
bunch sprig sprigs stick sticks head wedge fillet fillets red green yellow white brown black purple golden salted
spicy mild yesterday yesterdays s day days my our family dinner lunch breakfast cut peeled skinless boneless free
range lean thick thin crunchy smooth natural light dark sweet
""".split())

STAPLES: dict[str, str] = {           # staple id -> canonical food; the chef may use these without the fridge
    "salt": "salt", "black_pepper": "black pepper", "olive_oil": "olive oil", "vegetable_oil": "vegetable oil",
    "water": "water", "sugar": "sugar", "vinegar": "vinegar", "oregano": "oregano", "thyme": "thyme",
    "chilli_flakes": "chilli flakes", "paprika": "paprika", "cumin": "cumin", "flour": "flour",
}


@dataclass(frozen=True)
class Food:
    canonical: str
    category: str
    model: str
    groups: tuple[str, ...]          # allergen groups, contains or may contain
    may: tuple[str, ...]             # the subset that is only "may contain"
    made_of: tuple[str, ...]
    terms: tuple[str, ...]           # canonical name first, then aliases, all normalised

    def allergens(self) -> dict[str, str]:
        return {g: ("may_contain" if g in self.may else "contains") for g in self.groups}


def _parse(table: str) -> tuple[Food, ...]:
    foods = []
    for line in table.strip().splitlines():
        canonical, category, model, groups, made_of, aliases = (part.strip() for part in line.split("|"))
        assert category in CATEGORIES, canonical
        parsed = [g.strip() for g in groups.split(",") if g.strip()]
        ids = tuple(g.rstrip("?") for g in parsed)
        assert all(g in BY_ID for g in ids), canonical
        terms = [normalise(canonical)] + [normalise(a) for a in aliases.split(",") if a.strip()]
        foods.append(Food(normalise(canonical), category, model, ids, tuple(g.rstrip("?") for g in parsed
                                                                             if g.endswith("?")),
                          tuple(normalise(m) for m in made_of.split(",") if m.strip()), tuple(dict.fromkeys(terms))))
    return tuple(foods)


FOODS: tuple[Food, ...] = _parse(_TABLE)
BY_NAME: dict[str, Food] = {food.canonical: food for food in FOODS}

# Foods with no fixed food behind the word: a family the player may declare as an allergy ("citrus").
FOOD_FAMILIES: dict[str, tuple[str, ...]] = {
    "citrus": ("orange", "lemon", "lime", "grapefruit"),
    "berries": ("strawberry", "blueberry", "raspberry", "grape", "cherry"),
    "nightshades": ("tomato", "potato", "bell pepper", "chilli", "aubergine", "paprika", "chilli flakes"),
    "legumes": ("chickpeas", "lentils", "kidney beans", "peas", "green beans", "tofu", "peanuts", "peanut butter"),
}


# A name of one food may contain another food's name: "orange juice" names orange, "chicken stock" names chicken.
# Such a name counts as containing that food (and so does every other name of the same food: plain "juice" may be
# orange juice). These pairs are the hand-reviewed exceptions where the inner word is a different thing:
INNER_EXCEPTIONS: dict[tuple[str, str], str] = {
    ("black pepper", "bell pepper"): "black pepper is a peppercorn, not a capsicum",
    ("ground black pepper", "bell pepper"): "black pepper is a peppercorn, not a capsicum",
    ("ground pepper", "bell pepper"): "ground pepper is black pepper",
    ("cracked pepper", "bell pepper"): "cracked pepper is black pepper",
    ("peanut butter", "butter"): "a nut paste, no dairy butter",
    ("crunchy peanut butter", "butter"): "a nut paste, no dairy butter",
    ("smooth peanut butter", "butter"): "a nut paste, no dairy butter",
    ("butter beans", "butter"): "a bean, no dairy butter",
    ("coconut milk", "milk"): "made from coconut, no dairy milk",
    ("coconut cream", "cream"): "made from coconut, no dairy cream",
    ("sweet potato", "potato"): "a different plant from the potato",
    ("cherry tomato", "cherry"): "a small tomato, no cherry",
    ("sugar snap", "sugar"): "a pea pod, no added sugar",
    ("tuna steak", "beef"): "a cut of tuna; 'steak' names beef only on its own",
    ("lamb mince", "beef"): "minced lamb; 'mince' names beef only on its own",
    ("pork mince", "beef"): "minced pork; 'mince' names beef only on its own",
    ("lasagne sheets", "lasagne"): "plain pasta sheets, not the baked dish",
    ("risotto rice", "risotto"): "the raw rice, not the dish",
    ("burger bun", "burger"): "the bread roll only",
    ("curry powder", "curry"): "a spice blend with its own profile, not the dish",
}

# Foods with no fixed recipe: they may hold almost any other food, so with a food allergy declared (onion, chicken,
# strawberry...) the kitchen cannot confirm they are free of it.
OPEN_RECIPE_CATEGORIES = ("prepared", "baked")
OPEN_RECIPE_FOODS = frozenset({"stock", "gravy", "salad dressing", "salsa", "hot sauce", "sweet chilli sauce", "ketchup",
                               "worcestershire sauce", "hoisin sauce", "oyster sauce", "curry powder", "sausage",
                               "granola", "pesto", "hummus",
                               # flavour-open: the flavour is not in the name (a milkshake may be banana, an ice cream
                               # strawberry, a mayonnaise may be made with lemon juice)
                               "milkshake", "ice cream", "mayonnaise"})


@lru_cache(maxsize=1)
def _phrase_index() -> dict[tuple[str, ...], Food]:
    """Every name form (plurals included) as a word tuple -> its food."""
    index: dict[tuple[str, ...], Food] = {}
    for food in FOODS:
        for term in food.terms:
            for form in plural_forms(term):
                index.setdefault(tuple(form.split()), food)
    return index


@dataclass(frozen=True)
class Reading:
    """How a name was read: the foods its words name (with the exact lexicon terms matched) and words left over."""

    foods: tuple[Food, ...]
    terms: tuple[str, ...]
    unexplained: tuple[str, ...]

    @property
    def food(self) -> Food | None:
        """The food, only when exactly one food and nothing unexplained: the name is fully accounted for."""
        return self.foods[0] if len(self.foods) == 1 and not self.unexplained else None


def read(name: str, extra_words: frozenset[str] = DESCRIPTORS) -> Reading:
    """Cover the name's words left to right with the longest lexicon phrase; other words must be in extra_words."""
    words = normalise(name).split()
    index = _phrase_index()
    foods: list[Food] = []
    terms: list[str] = []
    unexplained: list[str] = []
    i = 0
    while i < len(words):
        for size in range(min(5, len(words) - i), 0, -1):
            food = index.get(tuple(words[i:i + size]))
            if food is not None:
                if food not in foods:
                    foods.append(food)
                terms.append(" ".join(words[i:i + size]))
                i += size
                break
        else:
            if words[i] not in extra_words:
                unexplained.append(words[i])
            i += 1
    return Reading(tuple(foods), tuple(terms), tuple(unexplained))


def identify(name: str) -> Food | None:
    """The one food this name is, when every word is accounted for; otherwise None (unidentified)."""
    return read(name).food


def made_of_closure(food: Food) -> set[str]:
    """The food and everything it is made of, recursively (pesto -> basil, cheese, olive oil, pine nuts)."""
    seen: set[str] = set()
    stack = [food.canonical, *food.made_of]       # its own list first: a dish word outside the table has one
    while stack:
        name = stack.pop()
        if name in seen:
            continue
        seen.add(name)
        if name in BY_NAME:
            stack.extend(BY_NAME[name].made_of)
    return seen


def inner_foods(term: str, own: Food) -> list[Food]:
    """Other foods named inside one of a food's names ("chicken stock" -> chicken), minus the reviewed exceptions."""
    words = normalise(term).split()
    index = _phrase_index()
    found: list[Food] = []
    for start in range(len(words)):
        for end in range(start + 1, min(len(words), start + 5) + 1):
            other = index.get(tuple(words[start:end]))
            if other is None or other is own or other in found:
                continue
            if (normalise(term), other.canonical) in INNER_EXCEPTIONS:
                continue
            found.append(other)
    return found


def related_foods(food: Food, term: str | None = None) -> dict[str, str]:
    """Every food this one is or may hold, with a certainty: what it is made of (contains); foods named inside the
    name it was called by (contains); foods named inside its other names (may contain: plain "juice" may be orange
    juice). Everything reached is followed through its own "made of" list."""
    out: dict[str, str] = {}

    def add(names: set[str], certainty: str) -> None:
        for name in names:
            if out.get(name) != "contains":
                out[name] = certainty

    add(made_of_closure(food), "contains")
    called = normalise(term) if term else food.canonical
    for other in inner_foods(called, food):
        add(made_of_closure(other), "contains")
    for name in food.terms:
        if name == called:
            continue
        for other in inner_foods(name, food):
            add(made_of_closure(other), "may_contain")
    return out


def open_recipe(food: Food) -> bool:
    """True for a dish or sauce with no fixed recipe (soup, cake, stock, sausage...)."""
    return food.category in OPEN_RECIPE_CATEGORIES or food.canonical in OPEN_RECIPE_FOODS


def staple_food(staple_id: str) -> Food:
    return BY_NAME[STAPLES[staple_id]]


# The interactive fridge. Shelf names match the 3D fridge model; quantities are defaults the player can change.
FRIDGE: tuple[dict, ...] = tuple(
    {"id": item_id, "name": name, "shelf": shelf, "quantity": qty, "unit": unit}
    for item_id, name, shelf, qty, unit in (
        ("milk", "milk", "door", 500, "ml"),
        ("orange-juice", "orange juice", "door", 250, "ml"),
        ("ketchup", "ketchup", "door", 2, "tbsp"),
        ("soy-sauce", "soy sauce", "door", 2, "tbsp"),
        ("eggs", "eggs", "door", 4, "piece"),
        ("butter", "butter", "dairy", 50, "g"),
        ("cheese", "cheddar cheese", "dairy", 100, "g"),
        ("yoghurt", "greek yoghurt", "dairy", 150, "g"),
        ("chicken", "chicken breast", "meat", 2, "piece"),
        ("beef", "minced beef", "meat", 250, "g"),
        ("salmon", "salmon fillet", "meat", 2, "piece"),
        ("bacon", "bacon", "meat", 4, "slice"),
        ("prawns", "prawns", "meat", 150, "g"),
        ("tofu", "firm tofu", "meat", 200, "g"),
        ("rice", "cooked rice", "leftovers", 300, "g"),
        ("pasta", "spaghetti", "leftovers", 200, "g"),
        ("bread", "sourdough bread", "leftovers", 4, "slice"),
        ("peanut-butter", "peanut butter", "leftovers", 2, "tbsp"),
        ("pesto", "basil pesto", "leftovers", 3, "tbsp"),
        ("tomatoes", "tomatoes", "crisper-left", 4, "piece"),
        ("onion", "onion", "crisper-left", 1, "piece"),
        ("garlic", "garlic", "crisper-left", 3, "clove"),
        ("potatoes", "potatoes", "crisper-left", 3, "piece"),
        ("carrots", "carrots", "crisper-left", 2, "piece"),
        ("spinach", "spinach", "crisper-left", 100, "g"),
        ("mushrooms", "mushrooms", "crisper-left", 150, "g"),
        ("pepper", "red pepper", "crisper-right", 1, "piece"),
        ("chilli", "chilli", "crisper-right", 1, "piece"),
        ("cucumber", "cucumber", "crisper-right", 1, "piece"),
        ("sweetcorn", "sweetcorn", "crisper-right", 1, "piece"),
        ("broccoli", "broccoli", "crisper-right", 1, "piece"),
        ("lemons", "lemons", "fruit", 2, "piece"),
        ("oranges", "oranges", "fruit", 2, "piece"),
        ("apples", "apples", "fruit", 2, "piece"),
        ("peaches", "peaches", "fruit", 2, "piece"),
        ("basil", "fresh basil", "herbs", 1, "bunch"),
        ("parsley", "parsley", "herbs", 1, "bunch"),
    )
)


def catalogue() -> list[dict]:
    """Fridge items with the lexicon facts the page needs to draw them and warn about allergens."""
    items = []
    for item in FRIDGE:
        food = identify(item["name"])
        assert food is not None, item["name"]
        items.append({**item, "canonical": food.canonical, "category": food.category, "model": food.model,
                      "allergens": sorted(food.groups)})
    return items


def consistency_problems() -> list[str]:
    """A food's written profile must cover: every allergen the catalogue finds in its own names; the profile of
    everything it is made of; the profile of every food named inside its names. And every reviewed exception must
    still name a real pair (so a stale entry cannot hide a new one)."""
    problems = []
    for food in FOODS:
        for term in food.terms:
            for group in allergens_in(term):
                if group not in food.groups:
                    problems.append(f"{food.canonical}: '{term}' implies {group}")
        for name in sorted(related_foods(food)):
            other = BY_NAME.get(name)
            if other is None:
                problems.append(f"{food.canonical}: made of unknown food '{name}'")
                continue
            for group in other.groups:
                if group not in food.groups:
                    problems.append(f"{food.canonical}: holds {name}, which has {group}")
    index = _phrase_index()
    for term, inner in INNER_EXCEPTIONS:
        owner = index.get(tuple(term.split()))
        words = term.split()
        named = {index[tuple(words[a:b])].canonical for a in range(len(words)) for b in range(a + 1, len(words) + 1)
                 if tuple(words[a:b]) in index}
        if owner is None or inner not in named or inner == owner.canonical:
            problems.append(f"stale exception: '{term}' does not name '{inner}' inside another food")
    return problems
