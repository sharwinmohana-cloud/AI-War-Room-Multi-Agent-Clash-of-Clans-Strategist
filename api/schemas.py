"""Request/response models. Every input is validated here, so the engine never sees bad data."""
from typing import List, Literal, Optional

from pydantic import BaseModel, Field, field_validator, model_validator

from wr.gamedata import DATA, DEF, N

DefenseType = Literal[tuple(DEF)]          # noqa  - exact set of supported building types
Point = List[float]


class Building(BaseModel):
    id: str = Field(..., min_length=1, max_length=24, examples=["INF1"])
    type: DefenseType
    u: float = Field(..., ge=-0.5, le=N + 0.5, description="tile coordinate along TOP->RIGHT edge (0..44)")
    v: float = Field(..., ge=-0.5, le=N + 0.5, description="tile coordinate along TOP->LEFT edge (0..44)")


class Corners(BaseModel):
    """Pixel positions of the 4 corners of the grass build area, in the screenshot."""
    top: Point
    right: Point
    bottom: Point
    left: Point

    @field_validator("top", "right", "bottom", "left")
    @classmethod
    def two_numbers(cls, p):
        if len(p) != 2:
            raise ValueError("each corner must be [x, y]")
        return p

    def as_list(self):
        return [tuple(self.top), tuple(self.right), tuple(self.bottom), tuple(self.left)]


class PlayerRef(BaseModel):
    tag: str = Field("#SAMPLE", description="player tag, '#SAMPLE' = built-in demo player")
    token: Optional[str] = Field(None, description="Clash of Clans API token (never logged)")
    heroes_upgrading: List[str] = []
    army: List[dict] = Field(default_factory=list,
                             description='army already trained, e.g. [{"unit": "hog_rider", "count": 27}]; '
                                         'if given, plans use exactly this army')
    spells: List[dict] = Field(default_factory=list, description='e.g. [{"spell": "freeze", "count": 3}]')
    rules: dict = Field(default_factory=dict, description='house rules + AI cost limits: {"banned_troops": [...], '
                        '"banned_spells": [...], "heroes_home": [...], "max_ai_rounds": 1-3, "ai_budget_s": 60}')


class PlanRequest(BaseModel):
    buildings: List[Building] = Field(..., min_length=3)
    th: int = Field(13, ge=9, le=17)
    player: Optional[PlayerRef] = PlayerRef()
    use_llm: bool = True
    model: Optional[str] = Field(None, description="Ollama model, default qwen3:14b")
    max_rounds: int = Field(3, ge=1, le=5)
    include_coverage: bool = Field(False, description="include 44x44 ground/air coverage grids")

    @model_validator(mode="after")
    def unique_ids(self):
        ids = [b.id for b in self.buildings]
        if len(ids) != len(set(ids)):
            raise ValueError("building ids must be unique")
        return self


class ScoutRequest(BaseModel):
    buildings: List[Building] = Field(..., min_length=1)
    include_coverage: bool = False


class ConvertRequest(BaseModel):
    corners: Corners
    pixels: List[Point] = Field(default_factory=list, description="[[x, y], ...] screenshot pixels -> tiles")
    tiles: List[Point] = Field(default_factory=list, description="[[u, v], ...] tiles -> screenshot pixels")


class Upgrade(BaseModel):
    name: str = Field(..., min_length=1)
    hours: float = Field(..., gt=0, le=24 * 30)
    priority: int = Field(3, ge=1, le=5)
    kind: Literal["builder", "lab"] = "builder"
    is_hero: bool = False
    cost: float = Field(0, ge=0, description="loot needed to start it")
    res: Literal["gold", "elixir", "dark"] = "gold"


class Loot(BaseModel):
    gold: float = Field(0, ge=0)
    elixir: float = Field(0, ge=0)
    dark: float = Field(0, ge=0)


class ScheduleRequest(BaseModel):
    builders_free_h: List[float] = Field(..., min_length=1, max_length=7, description="hours until each builder is free")
    lab_free_h: float = Field(0, ge=0)
    upgrades: List[Upgrade] = Field(..., min_length=1)
    war_windows: List[Point] = Field(default_factory=list, description="[[start_h, end_h], ...]")
    explain: bool = Field(False, description="ask the LLM for a short explanation")
    loot: Optional[Loot] = Field(None, description="loot you have now; omit to ignore costs")
    income_per_h: Optional[Loot] = Field(None, description="loot you earn per hour (collectors + farming)")
    storage_caps: Optional[Loot] = Field(None, description="storage limits, for 'you are wasting loot' alerts")

    @field_validator("builders_free_h")
    @classmethod
    def non_negative(cls, v):
        if any(x < 0 for x in v):
            raise ValueError("builder times must be >= 0")
        return v

    @field_validator("war_windows")
    @classmethod
    def windows_ok(cls, w):
        for p in w:
            if len(p) != 2 or p[1] <= p[0]:
                raise ValueError("each war window must be [start_h, end_h] with end > start")
        return w


class GameDataOut(BaseModel):
    defenses: dict
    troops: dict
    spells: dict
    heroes: list
    capacity_by_th: dict
    map_tiles: int


def gamedata_out():
    return GameDataOut(defenses=DATA["defenses"], troops=DATA["troops"], spells=DATA["spells"],
                       heroes=DATA["heroes"], capacity_by_th=DATA["capacity_by_th"], map_tiles=N)


class CalloutRequest(BaseModel):
    plan: dict = Field(..., description="the `plan` object from /plan")

    @field_validator("plan")
    @classmethod
    def has_steps(cls, p):
        if not isinstance(p.get("steps"), list) or not p["steps"]:
            raise ValueError("plan must contain a non-empty steps list")
        return p


class WarRequest(BaseModel):
    clan_tag: str = Field(..., min_length=3)
    token: Optional[str] = None
