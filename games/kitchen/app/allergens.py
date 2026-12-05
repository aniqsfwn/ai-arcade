"""Deterministic allergy safety for Fridge Wars. No model is consulted anywhere in this module.

The catalogue covers the 14 allergen groups that UK and EU food law requires to be declared, plus kiwi fruit, a
common allergy outside the 14 that the brief's exercise adds (section 3.2). For each group it lists:

- `words`: what a player may type to declare the allergy ("peanut", "groundnut");
- `contains`: foods that contain the allergen ("peanut butter", "satay");
- `may_contain`: foods that often contain it or cannot be told apart ("nuts", "curry paste"). Rule: if we cannot be
  sure a food is free of a declared allergen, the dish is not safe;
- `not_when`: phrases where a `contains` word does not mean the allergen ("peanut butter" is not dairy, "coconut
  milk" is not milk), removed before matching.

The check errs towards refusal. A "gluten free" or "dairy free" label is not trusted, because the kitchen cannot
verify it. A player's own allergy that is not one of the 14 groups is accepted only when it names a food the lexicon
knows, and then every name and alias of that food is banned.
"""

from __future__ import annotations

from dataclasses import dataclass

from app.textmatch import find_terms, normalise, remove_terms


@dataclass(frozen=True)
class Allergen:
    id: str
    label: str
    words: tuple[str, ...]
    contains: tuple[str, ...]
    may_contain: tuple[str, ...] = ()
    not_when: tuple[str, ...] = ()


def _t(text: str) -> tuple[str, ...]:
    return tuple(item.strip() for item in text.split(",") if item.strip())


CATALOGUE: tuple[Allergen, ...] = (
    Allergen(
        "celery", "Celery",
        words=_t("celery, celeriac"),
        contains=_t("celery, celeriac, celery salt, celery seed, mirepoix"),
        may_contain=_t("stock, stock cube, bouillon, gravy, gravy granules, soup mix, seasoning mix"),
    ),
    Allergen(
        "gluten", "Gluten (wheat, rye, barley, oats)",
        words=_t("gluten, wheat, coeliac, celiac, barley, rye, spelt, oats"),
        contains=_t(
            "wheat, flour, plain flour, self raising flour, bread, breadcrumb, panko, pasta, spaghetti, penne, "
            "macaroni, fusilli, linguine, tagliatelle, fettuccine, lasagne, lasagna, ravioli, tortellini, orzo, "
            "noodle, udon, ramen, couscous, bulgur, semolina, durum, spelt, rye, barley, malt, seitan, crouton, "
            "pizza, pastry, pie, pitta, pita, naan, bagel, croissant, brioche, biscuit, cracker, cake, muffin, "
            "pancake, waffle, crumpet, scone, dumpling, beer, ale, soy sauce, soya sauce, teriyaki, roux, "
            "farro, freekeh, oats, porridge, granola, muesli, bun, sandwich, burger bun, cereal, tortilla"),
        may_contain=_t("gnocchi, batter, hoisin, stock cube, gravy, gravy granules, sausage, breaded, tempura, "
                       "worcestershire sauce, oyster sauce, curry paste, chocolate bar"),
        not_when=_t("rice flour, corn flour, cornflour, almond flour, coconut flour, chickpea flour, gram flour, "
                    "potato flour, rice noodle, glass noodle, corn tortilla, buckwheat flour, buckwheat noodle"),
    ),
    Allergen(
        "crustaceans", "Crustaceans (prawns, crab, lobster)",
        words=_t("crustacean, crustaceans, shellfish, prawn, shrimp, crab, lobster"),
        contains=_t("prawn, shrimp, crab, lobster, crayfish, langoustine, scampi, krill, shrimp paste, "
                    "prawn cracker, crab stick"),
        may_contain=_t("seafood, shellfish, seafood mix, surimi, bisque, paella, fish sauce"),
    ),
    Allergen(
        "eggs", "Eggs",
        words=_t("egg, eggs"),
        contains=_t("egg, yolk, egg white, albumen, mayonnaise, mayo, aioli, meringue, hollandaise, bearnaise, "
                    "custard, quiche, frittata, omelette, omelet, brioche, eggnog, egg noodle, carbonara"),
        may_contain=_t("fresh pasta, tagliatelle, fettuccine, pancake, waffle, cake, batter, mousse, marshmallow, "
                       "tartare sauce, salad dressing, caesar dressing, muffin, brownie, cookie, macaron"),
    ),
    Allergen(
        "fish", "Fish",
        words=_t("fish"),
        contains=_t(
            "fish, salmon, tuna, cod, haddock, mackerel, sardine, anchovy, trout, tilapia, sea bass, halibut, "
            "plaice, pollock, hake, herring, kipper, pilchard, swordfish, monkfish, snapper, carp, catfish, "
            "fish sauce, nam pla, worcestershire sauce, caesar dressing, fish finger, fish stock, bonito, dashi, "
            "caviar, roe, sole, bream, mahi mahi"),
        may_contain=_t("seafood, seafood mix, surimi, crab stick, paella, bouillabaisse"),
    ),
    Allergen(
        "lupin", "Lupin",
        words=_t("lupin, lupine"),
        contains=_t("lupin, lupine, lupin flour, lupini"),
    ),
    Allergen(
        "milk", "Milk",
        words=_t("milk, dairy, lactose, cows milk"),
        contains=_t(
            "milk, butter, cheese, cream, yoghurt, yogurt, ghee, whey, casein, curd, kefir, buttermilk, "
            "creme fraiche, mascarpone, ricotta, mozzarella, cheddar, parmesan, feta, halloumi, paneer, brie, "
            "camembert, gouda, gorgonzola, stilton, cottage cheese, cream cheese, ice cream, custard, bechamel, "
            "alfredo, condensed milk, evaporated milk, milk chocolate, lassi, quark, skyr, labneh, burrata, "
            "pecorino, emmental, gruyere, pesto, croissant, white sauce, cheese sauce, raita, tzatziki"),
        may_contain=_t("chocolate, naan, brioche, pancake, cake, biscuit, pastry, mashed potato, muffin, "
                       "cookie, brownie, waffle, crumpet, scone, garlic bread, korma"),
        not_when=_t("coconut milk, almond milk, oat milk, soy milk, soya milk, rice milk, cashew milk, coconut cream, "
                    "peanut butter, almond butter, cashew butter, nut butter, cocoa butter, shea butter, "
                    "apple butter, cream of tartar, butter bean, coconut yoghurt, coconut yogurt"),
    ),
    Allergen(
        "molluscs", "Molluscs (mussels, squid, oysters)",
        words=_t("mollusc, molluscs, mollusk, mollusks, shellfish"),
        contains=_t("mussel, clam, oyster, scallop, squid, calamari, octopus, cuttlefish, snail, escargot, whelk, "
                    "cockle, winkle, abalone, oyster sauce"),
        may_contain=_t("seafood, shellfish, seafood mix, paella"),
        not_when=_t("oyster mushroom"),
    ),
    Allergen(
        "mustard", "Mustard",
        words=_t("mustard"),
        contains=_t("mustard, mustard seed, dijon, mustard powder, mustard greens, honey mustard"),
        may_contain=_t("curry powder, vinaigrette, salad dressing, piccalilli, mayonnaise, mayo"),
    ),
    Allergen(
        "tree_nuts", "Tree nuts (almonds, walnuts, cashews...)",
        words=_t("tree nut, tree nuts, nut, nuts, almond, hazelnut, walnut, cashew, pecan, pistachio, macadamia, "
                 "brazil nut"),
        contains=_t("almond, hazelnut, walnut, cashew, pecan, pistachio, macadamia, brazil nut, praline, marzipan, "
                    "frangipane, nougat, gianduja, nutella, amaretto, amaretti, baklava, nut oil, walnut oil, "
                    "almond flour, almond milk, almond butter, cashew butter, cashew milk, nut butter, nut roast"),
        may_contain=_t("nut, mixed nuts, pine nut, chestnut, granola, muesli, trail mix, pesto, cereal bar, "
                       "korma, satay, chocolate bar"),
        not_when=_t("water chestnut, chestnut mushroom"),
    ),
    Allergen(
        "peanuts", "Peanuts",
        words=_t("peanut, peanuts, groundnut, groundnuts, monkey nut"),
        contains=_t("peanut, groundnut, monkey nut, peanut butter, peanut oil, arachis oil, satay, peanut sauce"),
        may_contain=_t("nut, mixed nuts, nut butter, nut oil, trail mix, granola, cereal bar, curry paste, "
                       "praline, chocolate bar, korma"),
    ),
    Allergen(
        "sesame", "Sesame",
        words=_t("sesame, sesame seed, sesame seeds"),
        contains=_t("sesame, sesame seed, sesame oil, tahini, hummus, houmous, halva, halvah, gomasio, furikake, "
                    "zaatar, za atar"),
        may_contain=_t("bagel, burger bun, bun, mixed seeds, dukkah, sushi"),
    ),
    Allergen(
        "soy", "Soya",
        words=_t("soy, soya, soybean, soya bean"),
        contains=_t("soy, soya, soy sauce, soya sauce, tofu, tempeh, edamame, miso, soybean, soya bean, soy milk, "
                    "soya milk, tamari, natto, teriyaki, hoisin, textured vegetable protein, bean curd"),
        may_contain=_t("vegetable protein, meat substitute, veggie burger, vegan sausage"),
    ),
    Allergen(
        "sulphites", "Sulphites",
        words=_t("sulphite, sulphites, sulfite, sulfites, sulphur dioxide, sulfur dioxide"),
        contains=_t("wine, red wine, white wine, sherry, cider, perry, balsamic, wine vinegar, dried apricot, "
                    "sultana, raisin, currant, dried fruit, prosecco, champagne, vermouth, marsala"),
        may_contain=_t("vinegar, pickle, gherkin, sausage, dried mango, beer, ale, bottled lemon juice"),
    ),
    # the brief's exercise (section 3.2): an allergen added beyond the 14; every check below picks it up from here
    Allergen(
        "kiwi", "Kiwi fruit",
        words=_t("kiwi, kiwis, kiwi fruit, kiwifruit"),
        contains=_t("kiwi, kiwis, kiwi fruit, kiwifruit, golden kiwi, chinese gooseberry"),
        may_contain=_t("fruit salad, tropical fruit, mixed fruit, fruit smoothie"),
    ),
)

BY_ID: dict[str, Allergen] = {allergen.id: allergen for allergen in CATALOGUE}

# Words that declare more than one group at once.
GROUP_WORDS: dict[str, tuple[str, ...]] = {
    "shellfish": ("crustaceans", "molluscs"),
    "seafood": ("fish", "crustaceans", "molluscs"),
    "nut": ("tree_nuts", "peanuts"),
    "nuts": ("tree_nuts", "peanuts"),
}


@dataclass(frozen=True)
class Declared:
    """What the player declared, after cleaning: allergen group IDs, and banned foods by canonical lexicon name (a
    food named as an allergy, everything it is made of, or every member of a declared family)."""

    groups: tuple[str, ...] = ()
    banned: tuple[str, ...] = ()
    entries: tuple[str, ...] = ()      # labels to show: the groups and the foods the player named

    @property
    def any(self) -> bool:
        return bool(self.groups or self.banned)

    def labels(self) -> list[str]:
        return [BY_ID[g].label for g in self.groups] + [e for e in self.entries if e not in
                                                         {BY_ID[g].label for g in self.groups}]


@dataclass(frozen=True)
class Finding:
    """One reason a dish is not safe. `certainty` is contains, may_contain or unidentified."""

    allergen: str            # group ID, "food:<name>" for a banned food, or "unknown" for something unidentified
    label: str
    term: str
    where: str               # ingredient, step, sauce, garnish, name, description, pantry
    certainty: str

    def as_dict(self) -> dict:
        return {"allergen": self.allergen, "label": self.label, "term": self.term, "where": self.where,
                "certainty": self.certainty}


def match_allergy_word(text: str) -> tuple[str, ...]:
    """Allergen group IDs a player's allergy entry names ("peanut" -> peanuts; "shellfish" -> two groups)."""
    norm = normalise(text)
    if norm in GROUP_WORDS:
        return GROUP_WORDS[norm]
    for allergen in CATALOGUE:
        if norm == allergen.id.replace("_", " ") or norm in {normalise(w) for w in allergen.words}:
            return (allergen.id,)
        if any(normalise(w) == norm.rstrip("s") for w in allergen.words):
            return (allergen.id,)
    return ()


def _scan(text: str, allergen: Allergen) -> tuple[list[str], list[str]]:
    """(definite terms, possible terms) of one allergen found in the text."""
    cleaned = remove_terms(text, allergen.not_when) if allergen.not_when else normalise(text)
    definite = find_terms(cleaned, allergen.contains)
    possible = [t for t in find_terms(cleaned, allergen.may_contain) if t not in definite]
    return definite, possible


def named_allergens(text: str, groups: tuple[str, ...]) -> list[tuple[str, str, str]]:
    """(group, term, certainty) for each of the given groups that the text names, including by words the food
    lexicon does not read ("soy", "miso"): used on the chef's name and description."""
    found = []
    for group in groups:
        definite, possible = _scan(text, BY_ID[group])
        found += [(group, term, "contains") for term in definite]
        found += [(group, term, "may_contain") for term in possible]
    return found


def allergens_in(text: str) -> dict[str, str]:
    """Every allergen group a food name touches, with its certainty: used to describe foods in the catalogue."""
    found: dict[str, str] = {}
    for allergen in CATALOGUE:
        definite, possible = _scan(text, allergen)
        if definite:
            found[allergen.id] = "contains"
        elif possible:
            found[allergen.id] = "may_contain"
    return found
