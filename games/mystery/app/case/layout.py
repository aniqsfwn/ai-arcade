"""The mansion layout shared with the 3D client: rooms, objects, connections and walking distances."""

from __future__ import annotations

import json
from collections import deque
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

LAYOUT_PATH = Path(__file__).resolve().parents[4] / "shared" / "mansion" / "layout.json"


@dataclass(frozen=True)
class Layout:
    rooms: dict[str, dict]
    objects: dict[str, dict]          # object ID -> object, with its room ID added
    neighbours: dict[str, frozenset[str]]
    distance: dict[tuple[str, str], int]
    doors: dict[str, dict]            # doorway ID -> {"between": [room, room], "kind": door | stairs | hidden}

    def room_of(self, object_id: str) -> str:
        return self.objects[object_id]["room"]

    def objects_in(self, room_id: str, hide_kind: str | None = None) -> list[str]:
        found = [obj["id"] for obj in self.rooms[room_id]["objects"]]
        if hide_kind:
            found = [obj_id for obj_id in found if hide_kind in self.objects[obj_id]["hide"]]
        return found


def _all_distances(neighbours: dict[str, frozenset[str]]) -> dict[tuple[str, str], int]:
    distance: dict[tuple[str, str], int] = {}
    for start in neighbours:
        seen = {start: 0}
        queue = deque([start])
        while queue:
            room = queue.popleft()
            for nxt in neighbours[room]:
                if nxt not in seen:
                    seen[nxt] = seen[room] + 1
                    queue.append(nxt)
        for end, steps in seen.items():
            distance[(start, end)] = steps
    return distance


@lru_cache
def load_layout(path: Path = LAYOUT_PATH) -> Layout:
    data = json.loads(path.read_text(encoding="utf-8"))
    rooms = {room["id"]: room for room in data["rooms"]}
    objects = {}
    for room in data["rooms"]:
        for obj in room["objects"]:
            objects[obj["id"]] = {**obj, "room": room["id"]}
    links: dict[str, set[str]] = {room_id: set() for room_id in rooms}
    for a, b in data["connections"]:  # hidden connections are not used for walking timelines
        links[a].add(b)
        links[b].add(a)
    neighbours = {room_id: frozenset(near) for room_id, near in links.items()}
    doors = {door["id"]: door for door in data.get("doors", [])}
    return Layout(rooms, objects, neighbours, _all_distances(neighbours), doors)
