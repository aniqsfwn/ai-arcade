"""Fixed pools the case generator draws from. Everything here is public flavour; the truth is chosen per case."""

from __future__ import annotations

VICTIMS = [
    {"id": "victim_hale", "pronoun": "he", "name": "Lord Edmund Hale", "role": "master of Hale House", "age": 64,
     "personality": "charming in public, ruthless with money, keeper of other people's secrets",
     "reputation": "a generous host who never forgets a debt"},
    {"id": "victim_margaret", "pronoun": "she", "name": "Lady Margaret Hale", "role": "mistress of Hale House", "age": 59,
     "personality": "sharp-tongued, controlling, fond of rewriting her will",
     "reputation": "the county's most feared hostess"},
    {"id": "victim_augustus", "pronoun": "he", "name": "Augustus Hale", "role": "shipping magnate and head of the Hale family", "age": 61,
     "personality": "boastful, suspicious, collects favours like stamps",
     "reputation": "a self-made man with many enemies"},
]

# Each suspect has a unique physical trace, so a trace found on the body or weapon points to one person only.
SUSPECTS = [
    {"id": "eleanor", "pronoun": "she", "name": "Eleanor Ashcombe", "role": "the victim's niece and expected heir", "age": 27,
     "personality": "sharp, guarded, quick to anger when cornered", "voice": "clipped and precise",
     "outfit": "an emerald silk evening gown with jet beading", "palette": ["#1f5c45", "#0f0f12", "#c9a96e"],
     "trace": {"item": "a thread of emerald silk", "detail": "fine emerald silk, the kind used in evening gowns"},
     "home": "guest_bedroom_west"},
    {"id": "graves", "pronoun": "he", "name": "Arthur Graves", "role": "the butler", "age": 58,
     "personality": "formal, loyal to the house, hates gossip", "voice": "measured and deferential",
     "outfit": "a black tailcoat with polished brass livery buttons", "palette": ["#111111", "#b08d3c", "#e9e4d8"],
     "trace": {"item": "a brass livery button", "detail": "a brass button stamped with the house crest"},
     "home": "servant_quarters"},
    {"id": "finch", "pronoun": "he", "name": "Dr Julian Finch", "role": "the family physician", "age": 45,
     "personality": "nervous charm, talks too much when worried", "voice": "rapid and apologetic",
     "outfit": "a grey frock coat with a silver watch chain", "palette": ["#5b5f66", "#c0c4c9", "#2b2d31"],
     "trace": {"item": "a cork stopper from a medicine vial", "detail": "a small cork stopper stained amber, from a physician's vial"},
     "home": "guest_bedroom_east"},
    {"id": "lowe", "pronoun": "she", "name": "Beatrice Lowe", "role": "the cook", "age": 50,
     "personality": "blunt, proud of her kitchen, protective of the young staff", "voice": "plain and direct",
     "outfit": "a starched apron over a brown wool dress", "palette": ["#6b4a2f", "#f2efe6", "#a33b2b"],
     "trace": {"item": "a smear of flour and suet", "detail": "a greasy smear of flour, the kind left by kitchen hands"},
     "home": "kitchen"},
    {"id": "strand", "pronoun": "he", "name": "Colonel Rupert Strand", "role": "the victim's business partner", "age": 62,
     "personality": "blustering, proud, terrified of disgrace", "voice": "loud and military",
     "outfit": "a dinner jacket with a regimental tie and a case of Havana cigars", "palette": ["#1c2a3a", "#7a1f1f", "#d9d2c3"],
     "trace": {"item": "cigar ash with a red-and-gold band", "detail": "ash from a Havana cigar, its red-and-gold band half burned"},
     "home": "library"},
    {"id": "vivienne", "pronoun": "she", "name": "Vivienne Marchetti", "role": "an opera singer and guest of honour", "age": 34,
     "personality": "theatrical, observant, lies for fun", "voice": "warm and dramatic",
     "outfit": "a pearl-white gown and a long pearl necklace", "palette": ["#efe9df", "#8c6f9e", "#2a1f2d"],
     "trace": {"item": "a single loose pearl", "detail": "a cultured pearl, drilled for a necklace string"},
     "home": "guest_bedroom_east"},
    {"id": "constance", "pronoun": "she", "name": "Lady Constance Hale", "role": "the victim's spouse", "age": 52,
     "personality": "cold dignity, hides fear behind etiquette", "voice": "quiet and icy",
     "outfit": "a midnight-blue velvet gown and lavender scent", "palette": ["#1b2340", "#a79bc8", "#c7c1b5"],
     "trace": {"item": "a handkerchief scented with lavender", "detail": "lace-edged, heavy with lavender water"},
     "home": "master_bedroom"},
    {"id": "reed", "pronoun": "he", "name": "Tom Reed", "role": "the gardener", "age": 31,
     "personality": "quiet, resentful, honest when trusted", "voice": "slow and rough",
     "outfit": "a waxed jacket and clay-caked boots", "palette": ["#4a4632", "#8f3b24", "#b9ad8c"],
     "trace": {"item": "a clump of red potting clay", "detail": "red clay mixed with orchid bark, only used in the conservatory beds"},
     "home": "conservatory"},
    {"id": "quill", "pronoun": "she", "name": "Harriet Quill", "role": "the governess", "age": 29,
     "personality": "observant, principled, keeps a diary", "voice": "careful and educated",
     "outfit": "a plain charcoal dress with a jet hairpin", "palette": ["#2f2f33", "#6e6e78", "#dcd6cc"],
     "trace": {"item": "a jet hairpin", "detail": "a black jet hairpin, slightly bent"},
     "home": "childs_room"},
    {"id": "pembroke", "pronoun": "he", "name": "Silas Pembroke", "role": "the family solicitor", "age": 47,
     "personality": "precise, evasive about money, fond of rules", "voice": "dry and legalistic",
     "outfit": "a pinstriped suit with a violet-ink fountain pen", "palette": ["#2d2a38", "#6a3d8f", "#e3ddd2"],
     "trace": {"item": "a blot of violet ink", "detail": "violet ink, the unusual colour of one particular fountain pen"},
     "home": "library"},
    {"id": "rowan", "pronoun": "he", "name": "Rowan Hale", "role": "the victim's nephew", "age": 24,
     "personality": "charming, reckless, deep in gambling debt", "voice": "easy and mocking",
     "outfit": "a velvet smoking jacket with silver cufflinks engraved R.H.", "palette": ["#4a1d2a", "#b8b8b8", "#141414"],
     "trace": {"item": "a silver cufflink engraved R.H.", "detail": "a silver cufflink with the initials R.H."},
     "home": "guest_bedroom_west"},
    {"id": "ada", "pronoun": "she", "name": "Ada Finn", "role": "the housemaid", "age": 19,
     "personality": "timid, notices everything, afraid of losing her place", "voice": "soft and hesitant",
     "outfit": "a black dress with a white starched cap", "palette": ["#141414", "#f4f1ea", "#7b8a8b"],
     "trace": {"item": "a scrap of lace from a maid's cap", "detail": "white lace torn from the edge of a housemaid's cap"},
     "home": "servant_quarters"},
]

# Every weapon has a distinct forensic signature, so the coroner's note narrows the weapon to one. What it leaves
# visible on the body ("visible") is written for a body lying on its back, as the 3D house shows it; {he}, {him}, {his}
# are the victim's pronouns.
WEAPONS = [
    {"id": "candlestick", "name": "Brass candlestick", "category": "blunt", "origin": "dining_room", "origin_object": "sideboard",
     "signature": "a crescent-shaped depressed fracture behind the right ear",
     "visible": "{He} lies on {his} back, blood matted in {his} hair behind one ear."},
    {"id": "poker", "name": "Fire poker", "category": "blunt", "origin": "library", "origin_object": "library_fireplace",
     "signature": "a long, narrow linear fracture across the crown",
     "visible": "A straight bloody line runs across the top of {his} head."},
    {"id": "bust", "name": "Bronze bust", "category": "blunt", "origin": "main_hall", "origin_object": "portrait_wall",
     "signature": "a broad, flat impact with fine bronze-green flecks in the wound",
     "visible": "{He} lies on {his} back, the side of {his} head badly bruised."},
    {"id": "letter_opener", "name": "Silver letter opener", "category": "blade", "origin": "study", "origin_object": "writing_desk",
     "signature": "a single narrow puncture wound, no wider than a finger, between the ribs",
     "visible": "A small dark stain spreads across {his} chest."},
    {"id": "kitchen_knife", "name": "Carving knife", "category": "blade", "origin": "kitchen", "origin_object": "knife_block",
     "signature": "a broad stab wound with a wide, single-edged blade",
     "visible": "The front of {his} clothes is soaked dark red."},
    {"id": "rat_poison", "name": "Rat poison (arsenic)", "category": "poison", "origin": "kitchen", "origin_object": "pantry_shelf",
     "signature": "arsenic: a garlic odour on the breath and violent sickness before death",
     "visible": "{His} lips are flecked with froth, and the air around {him} smells faintly of garlic."},
    {"id": "laudanum", "name": "Laudanum", "category": "poison", "origin": "bathroom", "origin_object": "medicine_cabinet",
     "signature": "an opiate overdose: pinpoint pupils and slowed, stopped breathing",
     "visible": "{His} face is slack and peaceful, as if {he} had fallen asleep."},
    {"id": "curtain_cord", "name": "Curtain tie-back cord", "category": "ligature", "origin": "ballroom", "origin_object": "ballroom_curtains",
     "signature": "a broad ligature mark with a braided pattern around the throat",
     "visible": "Livid marks ring {his} throat; {his} collar is torn."},
]

# Rooms where a murder can plausibly happen unseen.
MURDER_ROOMS = ["study", "library", "conservatory", "wine_cellar", "ballroom", "master_bedroom", "storage"]

# Secrets explain a suspect's lie about one time slot. Each comes with a document that proves it.
SECRETS = [
    {"id": "debt", "summary": "owes the victim a large sum and searched for the IOU", "room": "study",
     "doc_title": "Signed IOU", "doc": "I.O.U. the sum of two thousand pounds, repayable at Michaelmas. Signed, {name}.",
     "explains": "{name} slipped away to look for this IOU and wanted no one to know about the debt."},
    {"id": "affair", "summary": "met a secret lover in the conservatory", "room": "conservatory",
     "doc_title": "Unsigned love letter", "doc": "My dearest, the conservatory at a quarter past ten. Burn this. Yours always, {initial}.",
     "explains": "The letter is in {name}'s hand: a secret meeting, not a crime."},
    {"id": "theft", "summary": "has been selling the family silver", "room": "storage",
     "doc_title": "Pawnbroker's receipt", "doc": "Received of {name}: six silver salvers, Hale crest. Paid in full. J. Abrams, Pawnbroker.",
     "explains": "{name} was hiding stolen silver, which explains the visit to the storage room."},
    {"id": "gambling", "summary": "telephoned a bookmaker about debts", "room": "main_hall",
     "doc_title": "Bookmaker's demand", "doc": "Final notice to {name}: three hundred guineas by Friday or we call on your family.",
     "explains": "{name} was desperate about gambling debts, not plotting murder."},
    {"id": "laudanum_habit", "summary": "secretly takes laudanum", "room": "bathroom",
     "doc_title": "Chemist's note", "doc": "Laudanum, two ounces, for {name}. Not to be repeated without a doctor's signature.",
     "explains": "{name} went for laudanum, a private shame rather than a weapon."},
    {"id": "forged_reference", "summary": "was hired on a forged reference", "room": "servant_quarters",
     "doc_title": "Letter from a former employer", "doc": "We have no record of employing anyone named {name}. The reference you enclose is not ours.",
     "explains": "{name} feared exposure as a fraud and hid the letter."},
    {"id": "engagement", "summary": "is secretly engaged against the family's wishes", "room": "ballroom",
     "doc_title": "Jeweller's receipt", "doc": "One engagement ring, sapphire and diamonds, delivered to {name}.",
     "explains": "{name} met {his} intended in the ballroom; a romance, not a motive."},
]

MOTIVES = [
    {"id": "inheritance", "summary": "stood to inherit under the current will",
     "doc_title": "Draft of a new will", "doc": "Draft, unsigned: I revoke all bequests to {name}, who has disappointed me for the last time."},
    {"id": "blackmail", "summary": "had been paying blackmail to the victim",
     "doc_title": "Blackmail note", "doc": "{name}: your little secret stays secret for fifty pounds a month. Do not be late again."},
    {"id": "ruin", "summary": "faced ruin from the victim's business dealings",
     "doc_title": "Notice of foreclosure", "doc": "Notice to {name}: the loan is called in full on the first of the month. No extension will be granted."},
    {"id": "dismissal", "summary": "faced dismissal without a reference",
     "doc_title": "Letter of dismissal", "doc": "{name} will leave this house on Saturday. No reference will be given."},
    {"id": "jealousy", "summary": "resented the victim's attentions to another",
     "doc_title": "Torn photograph", "doc": "A photograph of the victim with a young companion, torn in half; on the back, in {name}'s hand: 'Never again.'"},
]

SLOT_TIMES = ["21:30", "21:45", "22:00", "22:15", "22:30", "22:45", "23:00", "23:15"]
GATHERING_ROOM = "dining_room"
DISCOVERY_SLOT = 7  # 23:15, the body is found and everyone gathers

DIFFICULTY = {
    "easy": {"suspects": 4, "red_herrings": 1, "questions": 24, "paths": 3},
    "normal": {"suspects": 5, "red_herrings": 2, "questions": 20, "paths": 2},
    "hard": {"suspects": 6, "red_herrings": 3, "questions": 16, "paths": 2},
}


# Text about a person uses their pronouns through the placeholders {he}, {him}, {his} and the capitalised {He}, {His}.
_FORMS = {"he": ("he", "him", "his"), "she": ("she", "her", "her")}
_PEOPLE = {person["id"]: person for person in VICTIMS + SUSPECTS}


def pronouns(person_id: str) -> dict[str, str]:
    """The pronoun placeholders for one victim or suspect, by id (also for cases saved before pronouns existed)."""
    he, him, his = _FORMS[_PEOPLE[person_id]["pronoun"]]
    return {"he": he, "him": him, "his": his, "He": he.capitalize(), "His": his.capitalize()}
