"""Seeded murder-mystery generator.

Order of work: pick the hidden truth first, build every person's movements from it,
derive what each person saw and heard, derive the evidence from those events, then validate. Only a case that
passes `validator.validate` is returned. The same seed and difficulty always give the same case.

The result has three parts:
- `public`: everything the service may keep in game state (still server-side; the client gets a filtered view).
- `secret`: killer, weapon and seed. Written to the secret file; read only by `app.judge`.
- `facts` and `timeline`: machine-readable truth used by the validator and tests only. Never stored in game state.
"""

from __future__ import annotations

import random
from dataclasses import dataclass, field

from app.case import data as D
from app.case.layout import Layout, load_layout

SLOTS = len(D.SLOT_TIMES)
MAX_ROOMS_PER_SLOT = 2  # a person can cross at most two doorways in 15 minutes
SOUNDS = {"blunt": "a heavy thud", "blade": "a short, choked cry", "ligature": "a crash, like a chair going over",
          "poison": "the sound of a glass breaking"}


class GenerationError(Exception):
    """This attempt cannot satisfy the constraints; the caller tries the next attempt for the same seed."""


@dataclass
class GeneratedCase:
    public: dict
    secret: dict
    facts: list[dict]
    timeline: dict = field(default_factory=dict)


def slot_time(slot: int, minute_offset: int = 0) -> str:
    hours, minutes = map(int, D.SLOT_TIMES[slot].split(":"))
    minutes += minute_offset
    return f"{hours + minutes // 60:02d}:{minutes % 60:02d}"


def generate(seed: int, difficulty: str = "normal", layout: Layout | None = None, *,
             playable_rooms: list[str] | None = None, required_suspects: list[str] | None = None,
             murder_room: str | None = None, killer: str | None = None) -> GeneratedCase:
    """Build a validated case. Deterministic: attempts are numbered, so a seed always lands on the same case.

    playable_rooms limits where the murder happens and where the weapon is hidden to rooms the 3D client has built
    (every other clue still goes anywhere in the house); required_suspects puts characters that exist in 3D into the
    cast. Both default to no limit. murder_room and killer (for automated playtests) set the room the murder happens in
    and who did it (the killer must be in the cast: a required suspect).
    """
    from app.case.validator import validate

    if difficulty not in D.DIFFICULTY:
        raise ValueError(f"unknown difficulty {difficulty!r}")
    if murder_room is not None and (murder_room not in D.MURDER_ROOMS or (playable_rooms and murder_room not in playable_rooms)):
        raise ValueError(f"no case can be set in {murder_room!r}")
    if killer is not None and killer not in (required_suspects or []):
        raise ValueError(f"{killer!r} is not certain to be in the cast")
    layout = layout or load_layout()
    last_problems: list[str] = []
    for attempt in range(200):
        rng = random.Random(f"midnight-mansion:{seed}:{difficulty}:{attempt}")
        try:
            case = _Builder(rng, seed, difficulty, layout, playable_rooms, required_suspects, murder_room, killer).build()
        except GenerationError as error:
            last_problems = [str(error)]
            continue
        last_problems = validate(case, layout)
        if not last_problems:
            case.public["generation_attempt"] = attempt
            return case
    raise GenerationError(f"seed {seed} produced no valid case: {last_problems[:3]}")


class _Builder:
    def __init__(self, rng: random.Random, seed: int, difficulty: str, layout: Layout,
                 playable_rooms: list[str] | None = None, required_suspects: list[str] | None = None,
                 murder_room: str | None = None, killer: str | None = None) -> None:
        self.playable = set(playable_rooms) if playable_rooms else None
        self.required = list(required_suspects or [])
        self.forced_room = murder_room
        self.forced_killer = killer
        self.rng = rng
        self.seed = seed
        self.difficulty = difficulty
        self.cfg = D.DIFFICULTY[difficulty]
        self.layout = layout
        self.rooms = sorted(layout.rooms)

    # ------------------------------------------------------------------ truth
    def build(self) -> GeneratedCase:
        rng = self.rng
        self.victim = rng.choice(D.VICTIMS)
        self.cast = rng.sample(D.SUSPECTS, self.cfg["suspects"])
        for required in self.required:
            if required not in {s["id"] for s in self.cast}:
                taken = {s["id"] for s in self.cast}
                slot = rng.choice([i for i, s in enumerate(self.cast) if s["id"] not in self.required])
                self.cast[slot] = next(s for s in D.SUSPECTS if s["id"] == required and s["id"] not in taken)
        self.people = {s["id"]: s for s in self.cast}
        self.ids = [s["id"] for s in self.cast]
        self.killer = rng.choice(self.ids)
        if self.forced_killer:
            self.killer = self.forced_killer
        self.innocents = [p for p in self.ids if p != self.killer]
        self.weapon = rng.choice(D.WEAPONS)
        options = [r for r in D.MURDER_ROOMS if r != self.weapon["origin"] and (self.playable is None or r in self.playable)
                   and (self.forced_room is None or r == self.forced_room)]
        if not options:
            raise GenerationError("no playable murder room for this weapon")
        self.murder_room = rng.choice(options)
        self.m = rng.choice([3, 4, 5])
        self.window = [self.m - 1, self.m, self.m + 1]
        self.murder_minute = rng.randint(2, 12)
        self.red = rng.sample(self.innocents, self.cfg["red_herrings"])

        self._plan_alibis()
        self._plan_paths()
        self._plan_claims()
        clues, facts, placements, documents = self._plan_evidence()
        public = self._public(clues, placements, documents)
        secret = {"killer": self.killer, "weapon": self.weapon["id"], "seed": self.seed}
        timeline = {"true": self.true, "claimed": self.claimed, "victim": self.victim_path, "murder_slot": self.m,
                    "murder_room": self.murder_room,
                    "killer": self.killer, "weapon": self.weapon["id"], "weapon_slot": self.ws,
                    "witness": self.witness, "pairs": self.pairs, "odd": self.odd, "lie_room": self.lie_room,
                    "red": {p: {"slot": self.secret_slot[p], "room": self.secret_room[p]} for p in self.red},
                    "discoverer": self.discoverer, "difficulty": self.difficulty}
        return GeneratedCase(public=public, secret=secret, facts=facts, timeline=timeline)

    def _plan_alibis(self) -> None:
        """Choose the killer's cover room, escape route and the alibi rooms together, so they always fit."""
        layout, m, murder, reach = self.layout, self.m, self.murder_room, MAX_ROOMS_PER_SLOT
        dist = layout.distance
        origin = self.weapon["origin"]
        candidates = [r for r in self.rooms if r not in (murder, "main_hall", "foyer")]
        exits = [r for r in sorted(layout.neighbours[murder]) if r != "main_hall"]
        ws_options = [ws for ws in range(1, m - 1)
                      if dist[(D.GATHERING_ROOM, origin)] <= reach * ws and dist[(origin, murder)] <= reach * (m - 1 - ws)]
        options = []
        for lie in candidates:
            for exit_room in exits:
                if exit_room == lie:
                    continue
                befores = [x for x in self.rooms if x != murder and dist[(x, murder)] <= reach and dist[(x, lie)] <= reach]
                afters = ([y for y in self.rooms if y not in (murder, lie, "main_hall")
                           and dist[(y, exit_room)] <= reach and dist[(y, lie)] <= reach] if m + 2 < SLOTS else [None])
                for ws in ws_options:
                    if ws == m - 2:
                        fitting = [origin] if origin in befores else []
                    else:
                        fitting = [x for x in befores if dist[(origin, x)] <= reach * (m - 2 - ws)]
                    if fitting and afters:
                        options.append((lie, exit_room, ws, fitting, afters))
        if not options:
            raise GenerationError("no believable cover story for this murder room")
        self.lie_room, self.exit_room, self.ws, befores, afters = self.rng.choice(options)
        self.before_room = self.rng.choice(befores)
        self.after_room = self.rng.choice(afters)

        order = self.innocents[:]
        self.rng.shuffle(order)
        pair_count = len(order) // 2
        self.pairs = [order[2 * i:2 * i + 2] for i in range(pair_count)]
        self.odd = order[-1] if len(order) % 2 else None
        others = [r for r in candidates if r not in (self.lie_room, self.exit_room, self.after_room)]
        if len(others) < pair_count - 1:
            raise GenerationError("not enough rooms for the alibi groups")
        self.pair_rooms = [self.lie_room, *self.rng.sample(others, pair_count - 1)]

    def _fits(self, person: str, anchors: dict[int, str], slot: int, room: str) -> bool:
        """Can this person be in this room at this slot without breaking their other fixed positions?"""
        if slot in anchors:
            return anchors[slot] == room
        if self._forbidden(person, slot, room):
            return False
        dist, reach = self.layout.distance, MAX_ROOMS_PER_SLOT
        earlier = [t for t in anchors if t < slot]
        later = [t for t in anchors if t > slot]
        if earlier and dist[(anchors[max(earlier)], room)] > reach * (slot - max(earlier)):
            return False
        return not (later and dist[(room, anchors[min(later)])] > reach * (min(later) - slot))

    # ------------------------------------------------------------------ movements
    def _plan_paths(self) -> None:
        m = self.m
        origin = self.weapon["origin"]
        anchors: dict[str, dict[int, str]] = {p: {0: D.GATHERING_ROOM} for p in self.ids}
        for pair, room in zip(self.pairs, self.pair_rooms):
            for person in pair:
                anchors[person].update({t: room for t in self.window})
        if self.odd:
            anchors[self.odd].update({t: "main_hall" for t in self.window})

        # Killer: fetch the weapon, wait with the victim, kill, slip away.
        killer = anchors[self.killer]
        killer.update({self.ws: origin, m - 1: self.murder_room, m: self.murder_room, m + 1: self.exit_room})
        if m - 2 != self.ws:
            killer[m - 2] = self.before_room
        if self.after_room:
            killer[m + 2] = self.after_room

        # The witness who sees the killer with the weapon, then the person who finds the body at 23:15.
        self.witness = None  # set before _fits is used for the witness slot
        self.discoverer = None
        able = [p for p in self.innocents if self._fits_as(p, anchors[p], self.ws, origin, witness=True)]
        if not able:
            raise GenerationError("nobody could have seen the weapon taken")
        self.witness = self.rng.choice([p for p in able if p not in self.red] or able)
        anchors[self.witness][self.ws] = origin
        able = [p for p in self.innocents if p != self.witness
                and self._fits_as(p, anchors[p], D.DISCOVERY_SLOT, self.murder_room, discoverer=True)]
        if not able:
            raise GenerationError("nobody could have found the body")
        self.discoverer = self.rng.choice(able)
        anchors[self.discoverer][D.DISCOVERY_SLOT] = self.murder_room

        # Red herrings: a secret visit at a time outside the murder window.
        self.secret_of, self.secret_slot, self.secret_room = {}, {}, {}
        # A secret that names the real weapon would put the weapon's name into an innocent's prompt: skip it.
        weapon_word = self.weapon["name"].lower()
        unused = [s for s in self.rng.sample(D.SECRETS, len(D.SECRETS))
                  if weapon_word not in (s["doc"] + s["explains"] + s["summary"]).lower()]
        for person in self.red:
            choice = None
            for secret in unused:
                slots = [t for t in range(1, SLOTS - 1) if t not in self.window
                         and not (secret["room"] == self.murder_room and t >= m - 1)
                         and self._fits(person, anchors[person], t, secret["room"])]
                if slots:
                    choice = (secret, self.rng.choice(slots))
                    break
            if choice is None:
                raise GenerationError("no secret fits this red herring's evening")
            secret, slot = choice
            unused.remove(secret)
            anchors[person][slot] = secret["room"]
            self.secret_of[person], self.secret_slot[person], self.secret_room[person] = secret, slot, secret["room"]

        self.true = {p: self._walk(p, anchors[p]) for p in self.ids}
        self.victim_path = self._victim_walk()

    def _fits_as(self, person: str, anchors: dict[int, str], slot: int, room: str, *, witness: bool = False,
                 discoverer: bool = False) -> bool:
        saved = (self.witness, self.discoverer)
        if witness:
            self.witness = person
        if discoverer:
            self.discoverer = person
        try:
            return self._fits(person, anchors, slot, room)
        finally:
            self.witness, self.discoverer = saved

    def _forbidden(self, person: str, slot: int, room: str) -> bool:
        m = self.m
        if room == self.murder_room and slot >= m - 1:
            allowed = person == self.killer and slot in (m - 1, m)
            allowed = allowed or (person == self.discoverer and slot == D.DISCOVERY_SLOT)
            return not allowed
        if slot in self.window:
            if room in self.pair_rooms or room == "main_hall":
                return True  # only the anchored alibi groups are there
        if slot == self.ws and room == self.weapon["origin"]:
            return person not in (self.killer, self.witness)
        return False

    def _walk(self, person: str, anchors: dict[int, str]) -> list[str]:
        path: list[str] = [anchors[0]]
        for slot in range(1, SLOTS):
            if slot in anchors:
                room = anchors[slot]
                if self.layout.distance[(path[-1], room)] > MAX_ROOMS_PER_SLOT:
                    raise GenerationError(f"{person} cannot reach {room} by {D.SLOT_TIMES[slot]}")
                path.append(room)
                continue
            later = [(t, r) for t, r in anchors.items() if t > slot]
            options = []
            for room in self.rooms:
                if self.layout.distance[(path[-1], room)] > MAX_ROOMS_PER_SLOT or self._forbidden(person, slot, room):
                    continue
                if later:
                    next_slot, next_room = min(later)
                    if self.layout.distance[(room, next_room)] > MAX_ROOMS_PER_SLOT * (next_slot - slot):
                        continue
                options.append(room)
            if not options:
                raise GenerationError(f"{person} has nowhere to be at {D.SLOT_TIMES[slot]}")
            stay = path[-1] in options and self.rng.random() < 0.45
            path.append(path[-1] if stay else self.rng.choice(options))
        return path

    def _victim_walk(self) -> list[str]:
        m = self.m
        path = [D.GATHERING_ROOM]
        for slot in range(1, SLOTS):
            if slot >= m - 1:
                path.append(self.murder_room)
                continue
            options = [r for r in self.rooms if self.layout.distance[(path[-1], r)] <= MAX_ROOMS_PER_SLOT
                       and self.layout.distance[(r, self.murder_room)] <= MAX_ROOMS_PER_SLOT * (m - 1 - slot)
                       and not (slot == self.ws and r == self.weapon["origin"])]
            if not options:
                raise GenerationError("the victim cannot reach the murder room in time")
            path.append(self.rng.choice(options))
        return path

    # ------------------------------------------------------------------ statements
    def _plan_claims(self) -> None:
        self.claimed = {p: list(path) for p, path in self.true.items()}
        for slot in self.window:
            self.claimed[self.killer][slot] = self.lie_room
        for person in self.red:
            slot = self.secret_slot[person]
            before, after = self.claimed[person][slot - 1], self.claimed[person][slot + 1]
            options = [r for r in self.rooms if r != self.secret_room[person] and r != self.murder_room
                       and self.layout.distance[(before, r)] <= MAX_ROOMS_PER_SLOT
                       and self.layout.distance[(r, after)] <= MAX_ROOMS_PER_SLOT]
            if not options:
                raise GenerationError("red herring has no believable cover story")
            self.claimed[person][slot] = self.rng.choice(options)

    def _seen_with(self, person: str, slot: int) -> list[str]:
        room = self.true[person][slot]
        return [other for other in self.ids if other != person and self.true[other][slot] == room]

    def _name(self, person: str) -> str:
        return self.people[person]["name"]

    def _room_name(self, room: str) -> str:
        return self.layout.rooms[room]["name"].lower()

    def _statement(self, person: str) -> str:
        """The person's account of 21:45 to 23:00, built from what they claim and who they really saw."""
        claimed = self.claimed[person]
        lies = set(self.window) if person == self.killer else {self.secret_slot.get(person)}
        parts, slot = [], 1
        while slot <= 6:
            room, end = claimed[slot], slot
            while end + 1 <= 6 and claimed[end + 1] == room and ((end + 1) in lies) == (slot in lies):
                end += 1
            companions = set()
            if slot not in lies:
                for t in range(slot, end + 1):
                    companions.update(self._seen_with(person, t))
            span = f"from {D.SLOT_TIMES[slot]} to {slot_time(end, 15)}"
            if companions:
                names = " and ".join(sorted(self._name(c) for c in companions))
                parts.append(f"{span} I was in the {self._room_name(room)} with {names}")
            else:
                parts.append(f"{span} I was in the {self._room_name(room)}, alone")
            slot = end + 1
        text = "After supper, " + "; ".join(parts) + "."
        pair = next((p for p in self.pairs if person in p), None)
        if pair:
            partner = next(x for x in pair if x != person)
            text += (f" Between {D.SLOT_TIMES[self.m - 1]} and {slot_time(self.m + 1, 15)} only {self._name(partner)} and I "
                     f"were in the {self._room_name(self.true[person][self.m])}; nobody else came in.")
        return text

    # ------------------------------------------------------------------ evidence
    def _plan_evidence(self) -> tuple[dict, list[dict], dict, list[dict]]:
        rng, layout, m = self.rng, self.layout, self.m
        clues: dict[str, dict] = {}
        facts: list[dict] = []
        placements: dict[str, list[str]] = {}
        used_objects: set[str] = set()
        murder_time = slot_time(m, self.murder_minute)
        killer_trace = self.people[self.killer]["trace"]

        def add(clue_id: str, **clue) -> str:
            clue.setdefault("confidence", "observed")
            clue.setdefault("importance", "supporting")
            clues[clue_id] = {"id": clue_id, **clue}
            return clue_id

        def place(clue_id: str, room: str, hide: str, preferred: list[str] | None = None) -> None:
            options = [o for o in (preferred or layout.objects_in(room, hide)) if o not in used_objects
                       and hide in layout.objects[o]["hide"] and layout.objects[o]["room"] == room]
            if not options:
                raise GenerationError(f"no free {hide} hiding place in {room}")
            obj = rng.choice(options)
            used_objects.add(obj)
            placements[obj] = [clue_id]
            clues[clue_id].update(room=room, object=obj, discovery="search")

        # The body: three layers, searched one after another.
        victim = D.pronouns(self.victim["id"])
        body = [
            add("body_1", kind="physical", title="The body", importance="supporting",
                text=f"{self.victim['name']} lies in the {self._room_name(self.murder_room)}. "
                     f"{self.weapon['visible'].format(**D.pronouns(self.victim['id']))}"),
            add("body_2", kind="physical", title="Pocket watch and keys", importance="decisive",
                text=f"{victim['His']} watch is cracked from the fall and stopped at {murder_time}. "
                     f"A ring of household keys hangs at {victim['his']} waist; the study key is among them."),
            add("body_3", kind="physical", title="Something caught on the body", importance="decisive",
                text=f"Caught in the victim's cuff: {killer_trace['item']} ({killer_trace['detail']})."),
        ]
        placements["body"] = body
        for layer, clue_id in enumerate(body, start=1):
            clues[clue_id].update(room=self.murder_room, object="body", discovery="search", layer=layer)
        facts.append({"type": "time_of_death", "slot": m, "clues": ["body_2"]})
        facts.append({"type": "trace_on_body", "owner": self.killer, "clues": ["body_3"]})

        # The weapon: hidden in or next to the murder room; its absence noticed where it came from.
        hide_rooms = [self.murder_room, *sorted(layout.neighbours[self.murder_room])]
        hide_rooms = [r for r in hide_rooms if r != self.weapon["origin"] and layout.objects_in(r, "weapon")
                      and (self.playable is None or r in self.playable)]
        if not hide_rooms:
            raise GenerationError("nowhere to hide the weapon")
        weapon_text = f"Pushed out of sight: the {self.weapon['name'].lower()}. Someone has wiped it, but not well."
        if self.cfg["paths"] >= 3:
            weapon_text += f" Snagged on it: {killer_trace['item'].rstrip('.')}."  # "engraved R.H." ends with its own stop
        add("weapon", kind="physical", title=self.weapon["name"], text=weapon_text, importance="decisive")
        place("weapon", rng.choice(hide_rooms), "weapon")
        facts.append({"type": "weapon_found", "weapon": self.weapon["id"], "clues": ["weapon"]})
        if self.cfg["paths"] >= 3:
            facts.append({"type": "trace_on_weapon", "owner": self.killer, "clues": ["weapon"]})
        origin_obj = self.weapon["origin_object"]
        add("weapon_missing", kind="physical", title="Something missing",
            text=f"At the {layout.objects[origin_obj]['name'].lower()}: the {self.weapon['name'].lower()} that "
                 "belongs here is gone.")
        used_objects.add(origin_obj)
        placements[origin_obj] = ["weapon_missing"]
        clues["weapon_missing"].update(room=self.weapon["origin"], object=origin_obj, discovery="search")

        # Coroner's note: a case file that appears once the body's pockets have been examined.
        add("coroner", kind="forensic", title="Doctor's preliminary note", importance="decisive", confidence="documented",
            text=f"Cause of death: {self.weapon['signature']}. Death occurred between "
                 f"{D.SLOT_TIMES[m - 1]} and {slot_time(m + 1, 15)}.", discovery="files", unlock_after="body_2")
        facts.append({"type": "signature", "weapon": self.weapon["id"], "clues": ["coroner"]})

        # Statements, withheld observations and private secrets.
        knowledge: dict[str, dict] = {}
        for person in self.ids:
            statement = add(f"statement_{person}", kind="testimony", title=f"{self._name(person)}'s account",
                            text=self._statement(person), confidence="unverified", discovery="interrogate",
                            suspect=person, tier=0)
            knowledge[person] = {"statement": clues[statement]["text"]}
        for pair, room in zip(self.pairs, self.pair_rooms):
            for person in pair:
                partner = next(x for x in pair if x != person)
                facts.append({"type": "alibi", "person": person, "slots": self.window, "room": room,
                              "clues": [f"statement_{person}", f"statement_{partner}"]})
        if self.odd:
            add("phone_log", kind="document", title="Telephone call log", importance="decisive", confidence="documented",
                text=f"Operator's slip: trunk call to London, {slot_time(self.m - 1, 1)} to {slot_time(self.m + 1, 13)}, "
                     f"placed from the hall telephone by {self._name(self.odd)}.")
            used_objects.add("hall_telephone")
            placements["hall_telephone"] = ["phone_log"]
            clues["phone_log"].update(room="main_hall", object="hall_telephone", discovery="search")
            facts.append({"type": "alibi", "person": self.odd, "slots": self.window, "room": "main_hall",
                          "clues": [f"statement_{self.odd}", "phone_log"]})
        facts.append({"type": "claim", "person": self.killer, "room": self.lie_room, "slots": self.window,
                      "clues": [f"statement_{self.killer}"]})

        tier1 = self._tier1_facts(murder_time)
        for person, (text, fact) in tier1.items():
            add(f"tier1_{person}", kind="testimony", title=f"What {self._name(person)} held back", text=text,
                confidence="unverified", discovery="interrogate", suspect=person, tier=1,
                importance="decisive" if fact and fact["type"] == "sighting" else "supporting")
            knowledge[person]["tier1"] = text
            if fact:
                facts.append({**fact, "clues": [f"tier1_{person}"]})

        motives = self.rng.sample(D.MOTIVES, len(D.MOTIVES))
        motive_of = {}
        for index, person in enumerate([self.killer, *self.red]):
            motive_of[person] = motives[index % len(motives)]
        motive_rooms = ["study", "master_bedroom"]
        for person, motive in motive_of.items():
            clue_id = add(f"motive_{person}", kind="document", title=motive["doc_title"], confidence="documented",
                          text=motive["doc"].format(name=self._name(person)))
            place(clue_id, rng.choice(motive_rooms), "document")
            facts.append({"type": "motive", "person": person, "clues": [clue_id]})

        for person in self.ids:
            name = self._name(person)
            if person in self.red:
                secret = self.secret_of[person]
                slot, room = self.secret_slot[person], self.secret_room[person]
                doc_id = add(f"secret_{person}", kind="document", title=secret["doc_title"], confidence="documented",
                             text=secret["doc"].format(name=name, initial=name[0]))
                home = self.people[person]["home"]
                place(doc_id, home if layout.objects_in(home, "document") else room, "document")
                trace = self.people[person]["trace"]
                trace_id = add(f"rh_trace_{person}", kind="physical", title="A stray trace",
                               text=f"Here: {trace['item']} ({trace['detail']}).")
                place(trace_id, room, "trace")
                facts.append({"type": "rh_trace", "person": person, "room": room, "slot": slot,
                              "clues": [trace_id, doc_id]})
                explains = secret["explains"].format(name=name, **D.pronouns(person))
                real, said = self._room_name(room), self._room_name(self.claimed[person][slot])
                knowledge[person]["tier2"] = (
                    f"{explains} At {D.SLOT_TIMES[slot]} you were really in the {real}, not the {said}. "
                    f"Your motive that looks bad: you {motive_of[person]['summary']}.")
                journal = (f"{explains} At {D.SLOT_TIMES[slot]} {D.pronouns(person)['he']} was really in the "
                           f"{real}, not the {said}.")
                knowledge[person]["secret_doc"] = doc_id
            elif person == self.killer:
                knowledge[person]["tier2"] = (f"You admit, if pressed with the document, that you "
                                              f"{motive_of[person]['summary']}. You insist that proves nothing.")
                journal = (f"{name} admits {D.pronouns(person)['he']} {motive_of[person]['summary']}, "
                           "but insists that proves nothing.")
                knowledge[person]["secret_doc"] = f"motive_{person}"
            else:
                knowledge[person]["tier2"] = "You have nothing more to hide, and you say so."
                journal = f"{name} insists there is nothing more to hide."
            add(f"tier2_{person}", kind="testimony", title=f"{name}'s admission", text=journal,
                confidence="unverified", discovery="interrogate", suspect=person, tier=2)

        # How each clue bears on each suspect when it is shown to them (used by the pressure rules, server only).
        for clue in clues.values():
            clue.setdefault("contradicts", [])
            clue.setdefault("exposes", None)
            clue.setdefault("concerns", [])
        for pair in self.pairs:
            for person in pair:
                clues[f"statement_{person}"]["contradicts"].append(self.killer)
        clues["body_3"]["contradicts"].append(self.killer)
        clues[f"tier1_{self.witness}"]["contradicts"].append(self.killer)
        if self.cfg["paths"] >= 3:
            clues["weapon"]["contradicts"].append(self.killer)
        for person in self.red:
            clues[f"rh_trace_{person}"]["contradicts"].append(person)
            clues[f"secret_{person}"]["exposes"] = person
        for person in motive_of:
            clues[f"motive_{person}"]["concerns"].append(person)
        clues[f"motive_{self.killer}"]["exposes"] = self.killer

        documents = self._documents(clues)
        self.knowledge = knowledge
        return clues, facts, placements, documents

    def _tier1_facts(self, murder_time: str) -> dict[str, tuple[str, dict | None]]:
        m, layout = self.m, self.layout
        sound = SOUNDS[self.weapon["category"]]
        origin_obj = layout.objects[self.weapon["origin_object"]]["name"].lower()
        result: dict[str, tuple[str, dict | None]] = {}
        result[self.witness] = (
            f"At {D.SLOT_TIMES[self.ws]} I saw {self._name(self.killer)} in the {self._room_name(self.weapon['origin'])}, "
            f"standing at the {origin_obj}. {D.pronouns(self.killer)['He']} did not see me.",
            {"type": "sighting", "person": self.killer, "witness": self.witness, "slot": self.ws,
             "room": self.weapon["origin"]})
        for person in self.innocents:
            if person in result:
                continue
            room = self.true[person][m]
            if room in layout.neighbours[self.murder_room]:
                result[person] = (f"At about {murder_time} I heard {sound} from the direction of the "
                                  f"{self._room_name(self.murder_room)}.",
                                  {"type": "heard", "person": person, "slot": m, "room": room})
        for person in self.innocents:
            if person in result:
                continue
            seen = [t for t in range(1, m - 1) if self.true[person][t] == self.victim_path[t]]
            if seen:
                t = seen[-1]
                result[person] = (f"At {D.SLOT_TIMES[t]} I saw {self.victim['name']} in the "
                                  f"{self._room_name(self.victim_path[t])}, looking worried, saying {D.pronouns(self.victim['id'])['he']} had "
                                  "'a matter to settle tonight'.",
                                  {"type": "saw_victim", "person": person, "slot": t, "room": self.victim_path[t]})
            else:
                result[person] = (f"At supper {self.victim['name']} quarrelled with "
                                  f"{self._name(self.rng.choice([p for p in self.ids if p != person]))} about money.",
                                  None)
        result[self.killer] = (
            f"I did step out of the {self._room_name(self.lie_room)} for a minute or two, only for some air. "
            "I saw no one.", None)
        return result

    def _documents(self, clues: dict) -> list[dict]:
        cast_lines = [f"{s['name']}, {s['role']}, age {s['age']}. Dress tonight: {s['outfit']}."
                      for s in self.cast]
        inventory = [f"{w['name']}: kept at the {self.layout.objects[w['origin_object']]['name'].lower()} in the "
                     f"{self._room_name(w['origin'])}." for w in D.WEAPONS]
        docs = [
            {"id": "guest_list", "title": "Guest list and household", "available": "public",
             "paragraphs": [f"Hale House, the night of the storm. Host: {self.victim['name']}, {self.victim['role']}.",
                            *cast_lines]},
            {"id": "household_schedule", "title": "Household schedule", "available": "public",
             "paragraphs": ["Supper is served in the dining room at eight and cleared by half past nine.",
                            "After supper guests are free to use the library, ballroom and conservatory.",
                            "The study is the master's private room and is kept locked.",
                            "Staff retire to the servant quarters by eleven unless called."]},
            {"id": "inventory", "title": "Household inventory (extract)", "available": "public",
             "paragraphs": inventory},
            {"id": "victim_diary", "title": "The victim's appointment diary", "available": "public",
             "paragraphs": [f"Tonight: settle accounts. {self._name(self.rng.choice(self.ids))} has been avoiding me.",
                            "Remind Pembroke about the new will. Burn the old letters.",
                            "The storm will keep everyone indoors. Good."]},
            {"id": "coroner_note", "title": clues["coroner"]["title"], "available": "after:body_2",
             "paragraphs": [clues["coroner"]["text"]], "clue": "coroner"},
        ]
        for clue in clues.values():
            if clue["kind"] == "document":
                docs.append({"id": f"doc_{clue['id']}", "title": clue["title"], "available": f"after:{clue['id']}",
                             "paragraphs": [clue["text"]], "clue": clue["id"]})
        return docs

    # ------------------------------------------------------------------ public case
    def _public(self, clues: dict, placements: dict, documents: list[dict]) -> dict:
        closeness = []
        for i, a in enumerate(self.ids):
            for b in self.ids[i + 1:]:
                if self.rng.random() < 0.4:
                    closeness.append([a, b])
        locks = {} if self.murder_room == "study" else {"study": "body_2"}
        schedule = {}
        for person in self.ids:
            home = self.people[person]["home"]
            wander = self.rng.choice([home, *sorted(self.layout.neighbours[home])])
            schedule[person] = {"1": D.GATHERING_ROOM, "2": home, "3": wander, "4": D.GATHERING_ROOM}
        return {
            "difficulty": self.difficulty,
            "victim": dict(self.victim),
            "murder_room": self.murder_room,
            "suspects": [{k: s[k] for k in ("id", "name", "role", "age", "personality", "voice", "outfit", "palette",
                                            "home")} for s in self.cast],
            "weapons": [{"id": w["id"], "name": w["name"]} for w in D.WEAPONS],
            "clues": clues,
            "placements": placements,
            "documents": documents,
            "locks": locks,
            "knowledge": self.knowledge,
            "closeness": closeness,
            "schedule": schedule,
            "question_budget": self.cfg["questions"],
        }
