"""Deterministic checks a generated case must pass before anyone can play it.

Returns a list of problems; an empty list means the case is consistent, fair and has exactly one solution.
"""

from __future__ import annotations

from app.case import data as D
from app.case.layout import Layout

HIDE_FOR = {"weapon": "weapon", "document": "document"}


def validate(case, layout: Layout) -> list[str]:  # noqa: ANN001, C901  (one readable checklist)
    from app.case.generator import MAX_ROOMS_PER_SLOT

    problems: list[str] = []
    tl, pub, facts = case.timeline, case.public, case.facts
    true, claimed = tl["true"], tl["claimed"]
    m, murder_room = tl["murder_slot"], tl["murder_room"]
    window = [m - 1, m, m + 1]
    suspects = [s["id"] for s in pub["suspects"]]
    killer, weapon = case.secret["killer"], case.secret["weapon"]
    cfg = D.DIFFICULTY[pub["difficulty"]]
    clues = pub["clues"]

    # 1. Travel feasibility, for real movements and for every cover story.
    paths = {**true, **{f"{p} (claimed)": path for p, path in claimed.items()}, "victim": tl["victim"]}
    for who, path in paths.items():
        for t in range(1, len(path)):
            if layout.distance[(path[t - 1], path[t])] > MAX_ROOMS_PER_SLOT:
                problems.append(f"{who} cannot get from {path[t - 1]} to {path[t]} at slot {t}")

    # 2. At the murder only the killer was with the victim.
    present = sorted(p for p in suspects if true[p][m] == murder_room)
    if present != [killer]:
        problems.append(f"people in the murder room at the murder: {present}")
    if tl["victim"][m] != murder_room:
        problems.append("victim is not in the murder room at the time of death")

    # 3. Statements differ from the truth only where the case says someone lies.
    for person in suspects:
        lies = sorted(t for t in range(len(true[person])) if true[person][t] != claimed[person][t])
        expected = window if person == killer else ([tl["red"][person]["slot"]] if person in tl["red"] else [])
        if lies != sorted(expected):
            problems.append(f"{person} lies at slots {lies}, expected {expected}")

    # 4. Knowledge boundaries: every observation was possible for the observer.
    for fact in facts:
        kind = fact["type"]
        if kind == "sighting":
            room, slot = fact["room"], fact["slot"]
            if true[fact["witness"]][slot] != room or true[fact["person"]][slot] != room:
                problems.append(f"impossible sighting by {fact['witness']}")
        elif kind == "heard":
            if true[fact["person"]][fact["slot"]] != fact["room"] or fact["room"] not in layout.neighbours[murder_room]:
                problems.append(f"{fact['person']} could not have heard the murder")
        elif kind == "saw_victim":
            if true[fact["person"]][fact["slot"]] != fact["room"] or tl["victim"][fact["slot"]] != fact["room"]:
                problems.append(f"{fact['person']} could not have seen the victim")
        elif kind == "alibi":
            if any(true[fact["person"]][t] != fact["room"] for t in fact["slots"]):
                problems.append(f"false alibi for {fact['person']}")
        elif kind == "rh_trace":
            if true[fact["person"]][fact["slot"]] != fact["room"]:
                problems.append(f"red herring trace of {fact['person']} has no visit behind it")
        for clue_id in fact.get("clues", []):
            if clue_id not in clues:
                problems.append(f"fact {kind} cites missing clue {clue_id}")

    # 5. Clue provenance and placement.
    for obj, clue_ids in pub["placements"].items():
        if obj != "body" and obj not in layout.objects:
            problems.append(f"unknown object {obj}")
            continue
        for clue_id in clue_ids:
            clue = clues.get(clue_id)
            if clue is None:
                problems.append(f"placement cites missing clue {clue_id}")
                continue
            room = murder_room if obj == "body" else layout.objects[obj]["room"]
            if clue.get("room") != room or clue.get("object") != obj:
                problems.append(f"clue {clue_id} placed inconsistently")
            if obj == "body" or clue_id == "weapon_missing":
                continue
            need = "trace" if clue_id.startswith("rh_trace") else HIDE_FOR.get(clue["kind"], "weapon")
            if need not in layout.objects[obj]["hide"]:
                problems.append(f"clue {clue_id} cannot be hidden in {obj}")

    # 6. Exactly one killer and one weapon fit all the evidence.
    has_time = any(f["type"] == "time_of_death" and f["slot"] == m for f in facts)
    excluded = {f["person"] for f in facts if f["type"] == "alibi" and m in f["slots"]} if has_time else set()
    trace_owners = {f["owner"] for f in facts if f["type"] in ("trace_on_body", "trace_on_weapon")}
    candidates = set(suspects) - excluded
    if trace_owners:
        candidates &= trace_owners
    if candidates != {killer}:
        problems.append(f"evidence fits {sorted(candidates)}, not exactly the killer")
    signatures = [w["signature"] for w in D.WEAPONS]
    if len(set(signatures)) != len(signatures):
        problems.append("two weapons share a forensic signature")
    found = {f["weapon"] for f in facts if f["type"] == "weapon_found"}
    signed = {f["weapon"] for f in facts if f["type"] == "signature"}
    if found != {weapon} or signed != {weapon}:
        problems.append("weapon evidence does not single out the weapon")

    # 7. Enough independent routes to the killer.
    routes = 0
    if has_time and set(suspects) - excluded == {killer}:
        routes += 1
    routes += any(f["type"] == "trace_on_body" and f["owner"] == killer for f in facts)
    routes += any(f["type"] == "trace_on_weapon" and f["owner"] == killer for f in facts)
    routes += any(f["type"] == "sighting" and f["person"] == killer for f in facts)
    if routes < cfg["paths"]:
        problems.append(f"only {routes} independent routes to the killer, need {cfg['paths']}")

    # 8. Red herrings can always be cleared.
    for person in tl["red"]:
        if person not in excluded:
            problems.append(f"red herring {person} cannot be cleared")

    # 9. Every clue is reachable: a locked room's key is found outside that room.
    locks = pub["locks"]
    for clue in clues.values():
        room = clue.get("room")
        if room in locks:
            key_room = clues[locks[room]].get("room")
            if key_room in locks:
                problems.append(f"clue {clue['id']} is locked behind a key that is itself locked away")
        after = clue.get("unlock_after")
        if after and clues[after].get("room") in locks:
            problems.append(f"clue {clue['id']} depends on a locked clue")
    if murder_room in locks:
        problems.append("the body is behind a locked door")
    return problems
