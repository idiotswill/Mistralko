import json
import os
from functools import lru_cache

DATA_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "srd")


def _load(name):
    with open(os.path.join(DATA_DIR, name), encoding="utf-8") as f:
        return json.load(f)


def conditions():
    return _load("conditions.json")["conditions"]


def condition_text(name):
    return conditions().get(name, [])


def actions():
    return _load("actions.json")["actions"]


def action_text(name):
    return actions().get(name, "")


def mechanics():
    return _load("mechanics.json")


_COINS = ("cp", "sp", "ep", "gp", "pp")
_ABILITIES = ("strength", "dexterity", "constitution", "intelligence", "wisdom", "charisma")
_SRD2024_DIR = os.path.join(os.path.dirname(DATA_DIR), "srd_2024")


@lru_cache(maxsize=None)
def _load_2024(filename):
    path = os.path.join(_SRD2024_DIR, filename)
    if os.path.exists(path):
        with open(path, encoding="utf-8") as handle:
            return json.load(handle)
    key = {"core.json": "core", "equipment.json": "equipment"}[filename]
    compatibility = mechanics().get("srd_2024_compat", {})
    if key in compatibility:
        return compatibility[key]
    raise FileNotFoundError(path)


def core():
    return _load_2024("core.json")


def equipment():
    return _load_2024("equipment.json")["items"]


def normalize_skill(value):
    if value is None:
        return None
    key = str(value).strip().lower().replace("-", "_").replace(" ", "_")
    return key if key in core()["skills"] else None


def skill_ability(value):
    key = normalize_skill(value)
    return core()["skills"][key]["ability"] if key else None


def ability_modifier(score):
    score = int(score)
    if score < 1 or score > 30:
        raise ValueError("ability score must be between 1 and 30")
    return (score - 10) // 2


def proficiency_bonus(level):
    level = int(level)
    if level < 1:
        raise ValueError("level must be positive")
    for row in core()["proficiency_bonus"]:
        if row["min"] <= level <= row["max"]:
            return row["bonus"]
    return core()["proficiency_bonus"][-1]["bonus"]


def level_for_xp(experience):
    experience = int(experience)
    if experience < 0:
        raise ValueError("experience cannot be negative")
    level = 1
    for row in core()["experience_levels"]:
        if experience >= row["xp"]:
            level = row["level"]
    return level


def normalize_currency(value=None):
    value = value or {}
    if not isinstance(value, dict):
        raise ValueError("currency must be an object")
    result = {}
    for coin in _COINS:
        amount = value.get(coin, 0)
        if isinstance(amount, bool) or not isinstance(amount, int) or amount < 0:
            raise ValueError("currency amounts must be non-negative integers")
        result[coin] = amount
    return result


def currency_to_cp(value):
    value = normalize_currency(value)
    values = core()["coins"]
    return sum(value[coin] * values[coin] for coin in _COINS)


def currency_from_cp(total):
    total = int(total)
    if total < 0:
        raise ValueError("currency cannot be negative")
    values = core()["coins"]
    result = {coin: 0 for coin in _COINS}
    remaining = total
    for coin in ("gp", "sp", "cp"):
        result[coin], remaining = divmod(remaining, values[coin])
    return result


def item(item_id):
    if not item_id:
        return None
    wanted = str(item_id).strip().lower().replace(" ", "_").replace("-", "_")
    for entry in equipment():
        if entry["id"] == wanted or entry["name"].lower().replace(" ", "_") == wanted:
            return entry
    return None


def class_data(class_name):
    if not class_name:
        return None
    return core()["classes"].get(str(class_name).strip().lower())


def travel_pace(pace="normal"):
    return core()["travel_pace"].get(pace)


def ability_names():
    return list(_ABILITIES)


def standard_array():
    return list(core()["standard_array"])


def point_buy_cost(score):
    costs = {int(key): value for key, value in core()["point_buy"]["costs"].items()}
    if score not in costs:
        raise ValueError("point-buy scores must be between 8 and 15")
    return costs[score]


def point_buy_total(scores):
    scores = list(scores)
    if len(scores) != 6:
        raise ValueError("point buy requires six ability scores")
    total = sum(point_buy_cost(score) for score in scores)
    if total > core()["point_buy"]["budget"]:
        raise ValueError("point buy exceeds 27 points")
    return total


def level_1_hp(class_name, constitution_score):
    entry = class_data(class_name)
    if not entry:
        raise ValueError("unknown class")
    return entry["level_1_hp"] + ability_modifier(constitution_score)
