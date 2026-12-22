import json
import os

DATA_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "srd")


def _load(name):
    with open(os.path.join(DATA_DIR, name)) as f:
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
