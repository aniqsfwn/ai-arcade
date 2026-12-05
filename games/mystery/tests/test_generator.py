"""Case generation: every seed gives a valid, uniquely solvable case, and a seed always rebuilds the same case."""

from __future__ import annotations

import pytest

from app.case import data as D
from app.case.generator import generate
from app.case.layout import load_layout
from app.case.validator import validate


@pytest.mark.parametrize("difficulty", ["easy", "normal", "hard"])
def test_many_seeds_are_valid_and_uniquely_solvable(difficulty):
    layout = load_layout()
    killers, weapons = set(), set()
    for seed in range(300):
        case = generate(seed, difficulty)
        assert validate(case, layout) == []
        killers.add(case.secret["killer"])
        weapons.add(case.secret["weapon"])
        assert len(case.public["suspects"]) == D.DIFFICULTY[difficulty]["suspects"]
    assert len(killers) >= 8, "the killer should vary across cases"
    assert len(weapons) == len(D.WEAPONS), "every weapon should appear across cases"


def test_same_seed_rebuilds_the_same_case():
    first, second = generate(1234, "hard"), generate(1234, "hard")
    assert first.public == second.public
    assert first.secret == second.secret


def test_different_seeds_give_different_cases():
    stories = {tuple(sorted(generate(seed).public["knowledge"][s]["statement"]
                            for s in generate(seed).public["knowledge"])) for seed in range(20)}
    assert len(stories) == 20


def test_validator_catches_a_second_possible_killer():
    case = generate(7)
    innocent = next(s["id"] for s in case.public["suspects"] if s["id"] != case.secret["killer"])
    case.facts = [f for f in case.facts if not (f["type"] == "alibi" and f["person"] == innocent)]
    case.facts = [f for f in case.facts if f["type"] != "trace_on_body"]
    problems = validate(case, load_layout())
    assert any("not exactly the killer" in p for p in problems)


def test_validator_catches_impossible_travel():
    case = generate(8)
    person = case.public["suspects"][0]["id"]
    case.timeline["true"][person][2] = "wine_cellar"
    case.timeline["true"][person][3] = "master_bedroom"
    assert any("cannot get from" in p for p in validate(case, load_layout()))


def test_validator_catches_a_witness_who_was_not_there():
    case = generate(9)
    sighting = next(f for f in case.facts if f["type"] == "sighting")
    case.timeline["true"][sighting["witness"]][sighting["slot"]] = "storage"
    assert any("impossible sighting" in p for p in validate(case, load_layout()))


def test_public_case_holds_no_truth_fields():
    case = generate(10)
    text = repr(case.public)
    for key in ("'killer'", "'seed'", "'timeline'", "'facts'", "'murder_slot'"):
        assert key not in text


def test_every_clue_has_a_source_and_place():
    layout = load_layout()
    case = generate(11, "hard")
    for clue in case.public["clues"].values():
        assert clue["discovery"] in ("search", "files", "interrogate")
        if clue["discovery"] == "search":
            assert clue["object"] == "body" or layout.objects[clue["object"]]["room"] == clue["room"]
        if clue["discovery"] == "interrogate":
            assert clue["suspect"] in case.public["knowledge"]


@pytest.mark.parametrize("difficulty", ["easy", "normal", "hard"])
def test_cases_for_the_3d_client_happen_where_it_has_been_built(difficulty):
    """The 3D client has built the library and Arthur Graves: every case puts the murder and the weapon there and him
    in the cast, stays valid and uniquely solvable, and is still decided by the body and the weapon."""
    layout = load_layout()
    for seed in range(150):
        case = generate(seed, difficulty, playable_rooms=["library"], required_suspects=["graves"])
        assert validate(case, layout) == []
        public = case.public
        assert public["murder_room"] == "library"
        assert "graves" in {s["id"] for s in public["suspects"]}
        clues = public["clues"]
        assert clues["weapon"]["room"] == "library"
        assert clues["body_3"]["object"] == "body"
        # The trace on the body names the killer through their outfit, and the doctor's note names the weapon.
        killer = next(s for s in D.SUSPECTS if s["id"] == case.secret["killer"])
        assert killer["trace"]["item"] in clues["body_3"]["text"]
        weapon = next(w for w in D.WEAPONS if w["id"] == case.secret["weapon"])
        assert weapon["signature"] in clues["coroner"]["text"]


@pytest.mark.parametrize("difficulty", ["easy", "normal", "hard"])
def test_cases_can_happen_in_the_study_once_it_is_built(difficulty):
    """Phase 5 builds the study beside the library: murders happen in either room, the weapon is hidden where the 3D
    client can reach it, and the study is locked behind the key on the body unless the murder happened in it."""
    layout = load_layout()
    rooms = set()
    for seed in range(120):
        case = generate(seed, difficulty, playable_rooms=["library", "study"], required_suspects=["graves"])
        assert validate(case, layout) == []
        public = case.public
        rooms.add(public["murder_room"])
        assert public["murder_room"] in ("library", "study")
        assert public["clues"]["weapon"]["room"] in ("library", "study")
        assert public["locks"] == ({} if public["murder_room"] == "study" else {"study": "body_2"})
    assert rooms == {"library", "study"}


@pytest.mark.parametrize("difficulty", ["easy", "normal", "hard"])
def test_cases_cast_the_people_the_3d_house_has(difficulty):
    """Phase 5 adds the housemaid and the singer in 3D: every case casts both of them and the butler, stays valid and
    uniquely solvable, and each woman's trace (lace from a maid's cap; a single loose pearl) points to her alone when
    she is guilty."""
    layout = load_layout()
    guilty = {"ada": 0, "vivienne": 0}
    for seed in range(100):
        case = generate(seed, difficulty, playable_rooms=["library", "study"], required_suspects=["graves", "ada", "vivienne"])
        assert validate(case, layout) == []
        cast = {s["id"] for s in case.public["suspects"]}
        assert {"graves", "ada", "vivienne"} <= cast
        killer = case.secret["killer"]
        if killer in guilty:
            guilty[killer] += 1
            trace = case.public["clues"]["body_3"]["text"]
            assert ("lace from a maid's cap" if killer == "ada" else "pearl") in trace
    assert all(guilty.values()), guilty


def test_a_playtest_can_choose_the_murder_room():
    for seed in range(20):
        assert generate(seed, "easy", playable_rooms=["library", "study"], murder_room="study").public["murder_room"] == "study"
        assert generate(seed, "easy", playable_rooms=["library", "study"], murder_room="library").public["murder_room"] == "library"
    with pytest.raises(ValueError):
        generate(1, "easy", playable_rooms=["library", "study"], murder_room="ballroom")
    for seed in range(20):
        case = generate(seed, "easy", playable_rooms=["library", "study"], required_suspects=["graves", "ada"], killer="ada")
        assert case.secret["killer"] == "ada" and validate(case, load_layout()) == []
    with pytest.raises(ValueError):
        generate(1, "easy", required_suspects=["graves"], killer="ada")


def test_constraints_keep_cases_deterministic():
    a = generate(7, "normal", playable_rooms=["library"], required_suspects=["graves"])
    b = generate(7, "normal", playable_rooms=["library"], required_suspects=["graves"])
    assert a.public == b.public and a.secret == b.secret


def test_every_trace_points_to_its_owner_alone():
    """A player matches the trace on the body to a suspect by what the journal shows about them (outfit, role,
    personality). Each trace must share more distinctive words with its owner than with anyone else."""
    import re
    stop = set("a an the of with and in from for to its is on at by used kind only left half fine single small her his "
               "their into over one".split())
    def words(text):
        return {w.rstrip("s") for w in re.findall(r"[a-z]+", text.lower()) if w not in stop and len(w) > 2}
    for owner in D.SUSPECTS:
        trace = words(owner["trace"]["item"] + " " + owner["trace"]["detail"])
        def score(person):
            return len(trace & words(person["outfit"] + " " + person["role"] + " " + person["personality"]))
        others = max(score(p) for p in D.SUSPECTS if p["id"] != owner["id"])
        assert score(owner) > others, f"{owner['id']}: trace shares {score(owner)} words with its owner, {others} with someone else"


def test_text_about_people_uses_their_own_pronouns():
    """Every victim and suspect has pronouns, every template placeholder is filled (and no sentence ends twice), and the
    body of a woman victim (the 3D house shows a woman's body for her) is never described with "he" or "his", nor a
    man's with "she" or "her"."""
    import re
    for person in D.VICTIMS + D.SUSPECTS:
        assert person["pronoun"] in ("he", "she"), person["id"]
    victims = set()
    for seed in range(120):
        case = generate(seed, "easy")
        victim = case.public["victim"]
        victims.add(victim["id"])
        clues = case.public["clues"].values()
        for clue in clues:
            assert "{" not in clue["text"] and "}" not in clue["text"], clue["text"]
            assert ".." not in clue["text"], clue["text"]
        body = " ".join(c["text"] for c in clues if c.get("object") == "body" and c["id"] != "body_3")
        said = set(re.findall(r"[a-z]+", body.lower()))
        wrong = {"he", "him", "his"} if D.pronouns(victim["id"])["he"] == "she" else {"she", "her", "hers"}
        assert not (said & wrong), f"seed {seed}: {victim['name']}: {body}"
    assert len(victims) == len(D.VICTIMS), "every victim should appear"
