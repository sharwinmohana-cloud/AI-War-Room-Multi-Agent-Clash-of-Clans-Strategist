import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = json.loads((ROOT / "data" / "game_data.json").read_text(encoding="utf-8"))
N = DATA["map_tiles"]
DEF = DATA["defenses"]
TROOPS = DATA["troops"]
SPELLS = DATA["spells"]


def norm(name):
    return str(name).lower().strip().replace(" ", "_").replace("-", "_").replace(".", "")


def capacity(th):
    return DATA["capacity_by_th"].get(str(th), {"army": 300, "spells": 11})
