"""The Fridge Wars cast: one body system and one face rig, each character with its own proportions, head shape,
colours, hair, headwear and costume, so the four can never be confused, not even as black silhouettes.

The proportions live in build_character.PROPORTIONS (the cast's base table in the art direction;
each character varies the shapes, and the head count by no more than a little). This module holds the rest of each
character's look. build_character.build(key) applies it before anything is built.
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class Look:
    key: str
    name: str
    pictures: str                    # file prefix of the pictures
    skin: str
    skin_rose: str                   # the blush on cheeks, nose and ears
    lip: str
    hair: str
    iris: str
    hair_style: str                  # "mop" (Rocco), "bun" (Juniper), "quiff" (Montague) or "bob" (Ida)
    headwear: str                    # "toque", "hardhat" or "none"
    costume: str                     # "chef" (jacket, apron), "coat" (long coat over a top), "velvet" (a short
    #                                  jacket open in a V over a waistcoat, with lapels and a cravat) or "boiler" (a
    #                                  one-piece boiler suit under a high-visibility vest)
    outfit: dict = field(default_factory=dict)   # colour names used by the costume
    glasses: str = ""                # frame colour, or "" for none
    monocle: str = ""                # rim and chain colour of a monocle on the right eye, or "" for none
    brow: str = ""                   # the brows' colour when it is not the hair's (silver hair needs darker brows)
    # the head's shape, as multipliers of the shared head (1 = Rocco)
    jaw_width: float = 1.0           # jaw and cheeks across
    chin: float = 1.0
    nose: float = 1.0                # the nose's size; its bridge shortens with it
    nose_width: float = 1.0          # the nose's width against its size (Ida's narrow nose)
    nose_length: float = 1.0         # the bridge's length and how far the tip stands out
    ears: float = 1.0
    brow_thickness: float = 1.0
    cranium: tuple = (1.0, 1.0, 1.0)  # across, front to back, up
    expressiveness: float = 1.0      # how far the ten states are pushed (Rocco is the most expressive)
    # the face's features (each character a face of its own, not Rocco's in other colours)
    brow_lift: float = 0.0           # head units: the brows' rest line above Rocco's
    brow_arch: float = 0.0           # head units: extra arch at rest, highest a third of the way out
    brow_slant: float = 0.0          # head units: the outer end raised and the inner end lowered by this across
    eye_size: float = 1.0
    eye_spread: float = 1.0          # the eyes' distance from the middle of the face
    eye_depth: float = 0.0           # extra depth of the eyeball in its socket, as a share of its radius
    lid_open: float = 0.0            # radians: the upper lid's rest line raised (none left at a full blink)
    lower_lid: float = 0.0           # radians: the lower lid's edge raised in every state (a narrowed look)
    lower_lip: float = 1.0           # the lower lip's fullness
    lip_tint: float = 0.6            # how strongly the lips take the lip colour (0: skin, 1: lip colour)
    lash_flick: float = 0.0          # one dark tapered lash at the outer third of each upper lid (0: none)
    finger_width: float = 1.0        # fingers' width and thickness against the hand's length
    # the stance the renders (and later the idles) stand him in: radians the spine leans back, the chin rises
    lean_back: float = 0.0
    peer: float = 0.0                # radians: the neck leans forward and the head tips back by most of it (peering)


CAST: dict[str, Look] = {
    "chef": Look(
        key="chef", name="Rocco Fiamma, the Head Chef", pictures="chef",
        skin="#EEBE9F", skin_rose="#E9A08C", lip="#D8877C", hair="#3A2218", iris="#6A4127",
        hair_style="mop", headwear="toque", costume="chef",
        outfit={"jacket": "#F3EFE7", "accent": "#E2412E", "trousers": "#353843", "shoe": "#24222A",
                "sole": "#4B4752", "hat": "#FAF8F3"},
    ),
    # Calm, intelligent, professional, health-conscious. A taller, slimmer, upright figure: a long
    # white coat open over a teal top, a high bun, round glasses, a clipboard; green eyes, warm brown skin. Her
    # silhouette: the bun on top and the coat's flare at the knee, against Rocco's toque and apron.
    # Her own face. A rounder, slightly smaller head with a narrower chin; thin, higher, arched
    # brows (half his thickness); a smaller, shorter nose; lips with a little colour and a fuller lower lip; one dark
    # tapered lash at the outer third of each upper lid; eyes a touch larger and set a little wider. The white coat
    # is trimmed in teal (collar band, neckline, front edges, cuffs, pocket), the way his white is trimmed in red.
    "nutritionist": Look(
        key="nutritionist", name="Dr Juniper Lake, the Nutritionist", pictures="nutritionist",
        skin="#B0764F", skin_rose="#B8665A", lip="#A0465A", hair="#231619", iris="#4F7D4C",
        hair_style="bun", headwear="none", costume="coat", glasses="#2C8A82",
        outfit={"jacket": "#F5F6F2", "accent": "#2E9188", "top": "#1E6863", "trousers": "#2E3949",
                "shoe": "#355E58", "sole": "#DDE5E0", "hat": "#F5F6F2"},
        jaw_width=0.84, chin=0.76, nose=0.7, ears=0.82, brow_thickness=0.5, cranium=(0.95, 1.0, 0.98),
        expressiveness=0.75, brow_lift=0.035, brow_arch=0.02, eye_size=1.06, eye_spread=1.06, eye_depth=0.07,
        lid_open=0.09,
        lower_lip=1.35,
        lip_tint=0.8, lash_flick=1.0, finger_width=0.86,
    ),
    # Theatrical, fastidious, impossible to impress until he is. Planned against Rocco and Juniper
    # in the art direction (2026-12-05): the shortest of the cast, an egg-shaped body on short thin
    # legs, leaning back with the chin up; a pear-shaped head (narrower cranium, heavy jaw and round chin), a large
    # rosy nose, bushy arched silver-grey brows, small grey-blue eyes under heavy lids, thin pale lips; a tall swept
    # silver quiff and no hat; a short plum velvet jacket open in a V over a gold waistcoat, dark lapels piped in
    # gold, a big ivory cravat at the throat, a gold monocle on a chain at his right eye, a silver tasting spoon.
    "critic": Look(
        key="critic", name="Montague Velour, the Food Critic", pictures="critic",
        skin="#E8B095", skin_rose="#D9786A", lip="#C27A72", hair="#C6C4C0", iris="#5B7C97",
        hair_style="quiff", headwear="none", costume="velvet", monocle="#D2A235", brow="#8C8780",
        outfit={"jacket": "#5A2452", "accent": "#D4A53C", "top": "#B98A2E", "lapel": "#3B1636",
                "cravat": "#F3EAD6", "trousers": "#36343E", "shoe": "#4E1D23", "sole": "#2A1C1E", "hat": "#5A2452"},
        jaw_width=1.14, chin=1.12, nose=1.35, ears=0.95, brow_thickness=1.3, cranium=(0.9, 1.0, 1.0),
        expressiveness=1.0, brow_lift=0.015, brow_arch=0.03, eye_size=0.9, eye_spread=0.96, lid_open=-0.1,
        lower_lip=0.85, lip_tint=0.35, finger_width=1.0, lean_back=0.1,
    ),
    # Strict, observant, analytical, slightly suspicious. Planned against all three in
    # the art direction, sharing nothing with them: the tallest, a straight
    # column with level shoulders and long legs, a stiff back with the head pushed forward; a long narrow head with an
    # angular jaw, a long straight pointed nose, straight dark brows slanted up at the ends, amber eyes with the lower
    # lids raised; a sharp copper bob cut straight at the jaw under a hi-vis yellow hard hat; a cobalt boiler suit
    # under a hi-vis vest with silver reflective bands, chunky safety boots; a probe thermometer on a coiled lead.
    "inspector": Look(
        key="inspector", name="Inspector Ida Frost, the Pantry Inspector", pictures="inspector",
        skin="#7E4E36", skin_rose="#8E4A3E", lip="#7A3B36", hair="#B5532A", iris="#A0701F",
        hair_style="bob", headwear="hardhat", costume="boiler", brow="#2E1A12",
        outfit={"jacket": "#2F5FB0", "accent": "#D6E62C", "trousers": "#2F5FB0", "shoe": "#2B2623",
                "sole": "#57504B", "hat": "#D6E62C", "reflect": "#C7CBD0", "zip": "#B9BEC6", "probe": "#2A2B30",
                "steel": "#C2C6CC", "badge": "#F2F1EC"},
        jaw_width=0.86, chin=1.06, nose=0.95, nose_width=0.74, nose_length=1.45, ears=0.9, brow_thickness=0.85,
        cranium=(0.9, 1.0, 1.04), expressiveness=0.85, brow_lift=0.0, brow_arch=-0.005, brow_slant=0.05,
        eye_size=1.0, eye_spread=0.97, lid_open=-0.03, lower_lid=0.12, lower_lip=0.95,
        lip_tint=0.5, finger_width=0.9, peer=0.16,
    ),
}
