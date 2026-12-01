from __future__ import annotations

import json
import random

from thesis_allocation.io.capacity_columns import CANONICAL_COLUMNS as CAPACITY_COLUMNS
from thesis_allocation.io.survey_columns import DEFAULT_COLUMNS as COLS
from thesis_allocation.io.topic_columns import CANONICAL_COLUMNS as TOPIC_COLUMNS

SEATS_PER_STUDENT = 1.10
DEPT_MIN_SHARE = 0.75
DEPT_MAX_SHARE = 0.95
HOT_TOPICS = 3
HOT_WEIGHT = 4.0
POPULARITY_SKEW = 0.3
ORCHARD_TOPICS = (8, 9, 10, 11)
ORCHARD_SEAT_WEIGHT = 3
DEVOTEE_SHARE = 0.07
QUIET_TOPICS = 6
N_TOPICS = 27
SEED = 7

YES = "Yes, this year"
NO = "No, not this year"

DEP_SPECS = [
    ("dep01_glassblowing_hall", 1, 7),
    ("dep02_orchard_mysteries", 8, 11),
    ("dep03_bellfounders", 12, 17),
    ("dep04_dragon_keeping", 18, 20),
    ("dep05_hedge_cartography", 21, 27),
]

TITLES = [
    "Sandpits of Emberwick: Glassblowers Bargain",
    "Stained Windows as Public Storytelling in the Hollowvale Chapels",
    "Apprentice Furnaces: Learning Speed Without Burns",
    "Lantern Glass for Night Ferries Along the Brine Canal",
    "Why Mirror Makers Trust Only Their Grandmothers",
    "Kilns at Dawn: Eleven Workshops Squabble",
    "Colour Dust Trade Routes Through the Amber Steppes",
    "Orchard Watch Rotas for Blossom Frost Nights",
    "Gnarled Apple Cider Cellars: Who Profits?",
    "Scarecrow Guild Pay Disputes in Low Meadows",
    "Honeybee Councils and Their Quarrels over Clover",
    "Wind Chimes Keep Hollowvale Awake",
    "Bronze Casting Lessons from a Cracked Church Bell",
    "Echo Surveys of the Thornwold Valley",
    "Rope Pullers Work Nights Until Spring Thaw",
    "Black Ribbons on Thornwold Belfries",
    "Bell Town Chatter Mapped by Kitchen Maids",
    "Hatchling Dragon Feeding on a Shoestring",
    "Dragon Scale Buffers Go on Strike",
    "Fire Policy Quotes for Winged Livestock",
    "Maps That Redraw Themselves Overnight in the Thorn Maze",
    "Arrows Chalked on Hedge Corridor Walls",
    "Clockwork Clippers Keep Labyrinth Walls Square",
    "Surveying Moving Hedges: Measurement When the Ground Shifts",
    "Gatekeepers Where Nine Hedgerows Meet",
    "Mapping Grief in the Gardens of the Quiet Queen",
    "Shrub Sculptors: Who Signs a Topiary Swan?",
]

COACHES = [
    "Prof. Ottoline Brassbuckle",
    "Dr. Fennick Hollowmere",
    "Prof. Marigold Quenchwhistle",
    "Dr. Ambrose Tinderleaf",
    "Prof. Selwyn Mossgrave",
    "Dr. Clementine Puddlewick",
    "Prof. Barnaby Starlingford",
    "Dr. Isadora Thimbleton",
    "Prof. Corwin Saltbristle",
    "Dr. Wilhelmina Fogsworth",
    "Prof. Percival Inkwhistle",
    "Dr. Rosalind Gearwhistle",
    "Prof. Thaddeus Crumblecake",
    "Dr. Odessa Lanternby",
    "Prof. Jasper Nettlecombe",
    "Dr. Philippa Cloudberry",
    "Prof. Horatio Wobblestone",
    "Dr. Esmeralda Quillfeather",
    "Prof. Leopold Brambletuft",
    "Dr. Ophelia Kettlesworth",
    "Prof. Mortimer Dewdrop",
]

FIRST = [
    "Zephyrine",
    "Bramwell",
    "Quilla",
    "Thornby",
    "Maribelle",
    "Fizzwick",
    "Lumen",
    "Pipistrella",
    "Ozwald",
    "Saffronia",
    "Tumble",
    "Wrenna",
    "Cosmo",
    "Juniper",
    "Barnabus",
    "Hazelnut",
    "Orrin",
    "Pennywhistle",
    "Rosemead",
    "Tibbet",
]
LAST = [
    "Thistlewick",
    "Mossbottom",
    "Featherquill",
    "Puddlefoot",
    "Cindersnap",
    "Bumbleberry",
    "Wobblethorn",
    "Starfiddle",
    "Hollyhock",
    "Gingerbrook",
    "Copperkettle",
    "Fernsby",
    "Dandelion",
    "Mistlewhite",
    "Pebbleton",
    "Snapdragon",
    "Teacup",
    "Whistledown",
    "Lanternmoss",
    "Quibble",
]

EMAIL_DOMAIN = "lanternfall.invalid"

OVERRIDES = """student_id,action,topic_id,value
demo-0001,forced,T05,
demo-0003,forced,t18,
demo-0002,banned,T09,
demo-0004,banned,t22,
demo-0007,cost,T12,5
demo-0008,cost,t26,0
"""

TOPIC_HEADER = list(TOPIC_COLUMNS)

CAPACITY_HEADER = list(CAPACITY_COLUMNS)

_META = [
    "StartDate",
    "EndDate",
    "Status",
    "IPAddress",
    "Progress",
    "Duration (in seconds)",
    "Finished",
    "RecordedDate",
    "ResponseId",
    "RecipientLastName",
    "RecipientFirstName",
    "RecipientEmail",
    "ExternalReference",
    "LocationLatitude",
    "LocationLongitude",
    "DistributionChannel",
    "UserLanguage",
    "Last Seen Flow Element ID",
    "Last Seen Question IDs",
]
_TAIL = [
    COLS.comment,
    COLS.first_name,
    COLS.last_name,
    COLS.email,
    COLS.student_number,
    COLS.thesis_year,
]
_UNDETERMINED_TOPICS = {11, 22}
_UNDETERMINED_COACHES = {"c05", "c17"}
_CO_SUPERVISED = 1
_CO_COACH = "c02"


def header_rows() -> tuple[list[str], list[str], list[str], list[int]]:
    ranked = [f"{COLS.rank_prefix}{n}" for n in range(1, N_TOPICS + 1)]
    var_row = _META + [COLS.wants_thesis, COLS.shortlist] + ranked + _TAIL
    labels = [name.replace("_", " ") for name in _META]
    labels += [
        "Will you write and defend your thesis at Lanternfall this year (2026-2027)?",
        "Choose five thesis topics. On the next page you will put them in order.",
    ]
    labels += [
        f"Rank your five topics (1 = most wanted) - Topic {n:02d} — {TITLES[n - 1]}"
        for n in range(1, N_TOPICS + 1)
    ]
    labels += ["Anything the allocation committee should know?"]
    labels += ["Given name", "Family name", "E-mail", "Student number", "Cohort"]
    import_row = [json.dumps({"ImportId": f"QID{i + 1}"}) for i in range(len(var_row))]
    rank_cols = [var_row.index(name) for name in ranked]
    return var_row, labels, import_row, rank_cols


def capacity_plan(size: int) -> dict[int, int]:
    weights = {
        t: ORCHARD_SEAT_WEIGHT
        if t in ORCHARD_TOPICS
        else 6
        if t % 4 == 0
        else 9
        if t % 3 == 0
        else 7
        for t in range(1, N_TOPICS + 1)
    }
    total = round(size * SEATS_PER_STUDENT)
    share = {t: total * w / sum(weights.values()) for t, w in weights.items()}
    caps = {t: max(1, int(v)) for t, v in share.items()}
    by_remainder = sorted(share, key=lambda t: (share[t] - int(share[t]), -t), reverse=True)
    for t in by_remainder[: total - sum(caps.values())]:
        caps[t] += 1
    return caps


def _dep_of(size: int) -> dict[int, tuple[str, int, int]]:
    caps = capacity_plan(size)
    out: dict[int, tuple[str, int, int]] = {}
    for dep, lo, hi in DEP_SPECS:
        seats = sum(caps[t] for t in range(lo, hi + 1))
        for t in range(lo, hi + 1):
            out[t] = (
                dep,
                max(1, round(seats * DEPT_MIN_SHARE)),
                round(seats * DEPT_MAX_SHARE),
            )
    return out


_PAIRED_TOPICS = frozenset({3, 9, 13, 16, 23, 26})


def _coach_for(topic: int) -> str:
    number = sum(1 for t in range(1, topic + 1) if t not in _PAIRED_TOPICS)
    return f"c{number:02d}"


def coach_plan(caps: dict[int, int]) -> tuple[dict[int, str], dict[str, int]]:
    coach_of = {t: _coach_for(t) for t in caps}
    loads: dict[str, list[int]] = {}
    for t, cap in caps.items():
        loads.setdefault(coach_of[t], []).append(cap)
    return coach_of, {
        c: sum(v) - (len(v) - 1) * max(1, round(0.1 * sum(v))) for c, v in loads.items()
    }


def coach_name(coach_id: str) -> str:
    return COACHES[int(coach_id[1:]) - 1]


def topic_rows(size: int) -> list[list[object]]:
    deps = _dep_of(size)
    caps = capacity_plan(size)
    coach_of, coach_cap = coach_plan(caps)
    rows: list[list[object]] = []
    for num in range(1, N_TOPICS + 1):
        dep, lo, hi = deps[num]
        c = coach_of[num]
        rows.append(
            [
                f"t{num:02d}",
                f"T{num:02d}",
                TITLES[num - 1],
                c,
                coach_name(c),
                "Studio track",
                dep,
                caps[num],
                coach_cap[c],
                lo,
                hi,
            ]
        )
    return rows


def capacity_rows(size: int) -> list[list[str]]:
    deps = _dep_of(size)
    caps = capacity_plan(size)
    coach_of, coach_cap = coach_plan(caps)
    coach_cap[_CO_COACH] += 2
    rows: list[list[str]] = []
    for num in range(1, N_TOPICS + 1):
        dep, lo, hi = deps[num]
        topic = f"t{num:02d}"
        open_topic = num in _UNDETERMINED_TOPICS
        coaches = [coach_of[num]] + ([_CO_COACH] if num == _CO_SUPERVISED else [])
        for c in coaches:
            open_coach = c in _UNDETERMINED_COACHES
            surname = coach_name(c).split()[-1]
            rows.append(
                [
                    topic,
                    f"{topic}_topic",
                    f"T{num:02d}",
                    f"Topic {num}",
                    TITLES[num - 1],
                    c,
                    coach_name(c),
                    f"{c}_{surname.lower()}",
                    dep,
                    "1",
                    "-" if open_topic else str(max(1, round(caps[num] * 0.75))),
                    "-" if open_topic else str(caps[num]),
                    "1",
                    "-" if open_coach else str(max(1, round(coach_cap[c] * 0.7))),
                    "-" if open_coach else str(coach_cap[c]),
                    str(lo),
                    "-",
                    str(hi),
                ]
            )
    return rows


def _popularity(gen: random.Random) -> list[float]:
    order = list(range(1, N_TOPICS + 1))
    gen.shuffle(order)
    weights = [0.0] * (N_TOPICS + 1)
    for k, t in enumerate(order):
        hot = k < HOT_TOPICS
        weights[t] = HOT_WEIGHT if hot else 1 / (k - HOT_TOPICS + 1) ** POPULARITY_SKEW
    return weights


def _draw_five(gen: random.Random, weights: list[float]) -> list[int]:
    left = list(range(1, N_TOPICS + 1))
    picked: list[int] = []
    for _ in range(5):
        t = gen.choices(left, weights=[weights[n] for n in left])[0]
        picked.append(t)
        left.remove(t)
    return picked


def _devotee_five(gen: random.Random, weights: list[float]) -> list[int]:
    orchard = list(ORCHARD_TOPICS)
    gen.shuffle(orchard)
    others = sorted(
        (t for t in range(1, N_TOPICS + 1) if t not in ORCHARD_TOPICS), key=lambda t: weights[t]
    )
    return [*orchard, gen.choice(others[:QUIET_TOPICS])]


def make_students(size: int) -> list[dict]:
    n_rows = size + 5
    gen = random.Random(SEED)
    weights = _popularity(gen)
    students = []
    for i in range(1, n_rows + 1):
        first, last = gen.choice(FIRST), gen.choice(LAST)
        sid = f"demo-{i:04d}"
        students.append(
            {
                "first": first,
                "last": last,
                "sid": sid,
                "email": f"{first.lower()}.{last.lower()}.{i:03d}@{EMAIL_DOMAIN}",
                "yes": YES if i <= n_rows - 4 else NO,
                "finished": "True" if i != 9 else "False",
                "prefs": (
                    _devotee_five(gen, weights)
                    if gen.random() < DEVOTEE_SHARE
                    else _draw_five(gen, weights)
                ),
                "comment": "",
            }
        )
    students[0]["prefs"] = [5] + [t for t in students[0]["prefs"] if t != 5][:4]
    students[2]["comment"] = (
        "I only want my first choice; I already own a tame dragon for the fieldwork."
    )
    students[3]["prefs"] = students[3]["prefs"][:3]
    students[7]["mismatch"] = True
    return students


def data_row(s: dict, i: int, var_row: list[str], rank_cols: list[int]) -> list[str]:
    ranked = [""] * N_TOPICS
    for rank, t in enumerate(s["prefs"], start=1):
        ranked[t - 1] = str(rank)
    five = ",".join(f"T{t:02d}" for t in s["prefs"])
    if s.get("mismatch"):
        five = "T01," + ",".join(f"T{t:02d}" for t in s["prefs"][:4])
    row = [""] * len(var_row)
    row[0] = f"2026-10-20 09:{i % 60:02d}:00"
    row[1] = f"2026-10-20 09:{i % 60:02d}:30"
    row[2] = "IP Address"
    row[3] = f"10.0.0.{i % 254 + 1}"
    row[4] = "100"
    row[5] = str(120 + i)
    row[6] = s["finished"]
    row[7] = "2026-10-20 10:00:00"
    row[8] = f"R_DEMO_{i:04d}"
    row[15] = "email"
    row[16] = "EN-GB"
    row[var_row.index(COLS.wants_thesis)] = s["yes"]
    row[var_row.index(COLS.shortlist)] = five
    for j, col in enumerate(rank_cols):
        row[col] = ranked[j]
    cidx = var_row.index(COLS.comment)
    row[cidx : cidx + 6] = [
        s["comment"],
        s["first"],
        s["last"],
        s["email"],
        s["sid"],
        "cohort-b" if s["yes"] == YES else "cohort-a",
    ]
    return row
