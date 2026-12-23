import random
import re

from . import srd_data as srd2024

class DiceError(ValueError):
    def __init__(self, message, purpose=None):
        super().__init__(message)
        self.purpose = purpose


class DiceRequired(DiceError):
    def __init__(self, purpose):
        self.purpose = purpose
        super().__init__(
            f"player dice required for {purpose.replace('_', ' ')}; "
            "type the raw face(s) or final total, labeled face or total "
            "(for example: face 17 or total 20)"
        )
        self.purpose = purpose


PURPOSE_PATTERN = r"attack(?:\s+roll)?|damage(?:\s+die)?|dmg(?:\s+die)?|initiative|death(?:\s+save|_save)?|check|save"
MODE_PATTERN = r"face\s*\+\s*modifier|just\s+(?:the\s+)?dice|modified|final|faces?|totals?|dice|die|raw|natural|nat"
VALUES_PATTERN = r"\d+(?:\s*(?:,| and |/)\s*\d+)*"


def _purpose(value):
    if not value:
        return None
    value = value.lower().replace("_", " ").replace(" ", "")
    if value == "deathsave":
        return "death_save"
    if value == "save":
        return "check"
    if value in ("attackroll",):
        return "attack"
    if value in ("damage", "damagedie", "dmg", "dmgdie"):
        return "damage"
    return value


def _mode(value, matched_text=""):
    value = (value or "").lower()
    compact = value.replace(" ", "")
    if compact in ("face+modifier", "modified", "final"):
        return "total"
    if compact in ("justdice", "justthedice"):
        return "face"
    if value in ("face", "faces", "die", "dice", "raw", "natural", "nat"):
        return "face"
    if value in ("total", "totals"):
        return "total"
    if matched_text.lower().startswith(("natural", "nat")):
        return "face"
    return None


def parse_dice_text(text):
    if not isinstance(text, str) or not text.strip():
        return []
    if re.fullmatch(r"\s*\d+\s*", text):
        return [{"purpose": None, "mode": None, "values": [int(text.strip())]}]
    raw_total = re.search(
        r"\b(?P<raw>\d+)\s+(?:raw|face)\s*/\s*(?P<total>\d+)\s+(?:total|final)\b",
        text,
        re.IGNORECASE,
    )
    if raw_total:
        return [{
            "purpose": None, "mode": "total", "values": [int(raw_total.group("total"))],
            "natural": int(raw_total.group("raw")),
        }]
    both = re.search(
        r"\bboth\s+(?:(?P<mode>nat|natural|face|faces|total|totals|dice|die)\s+)?(?P<value>\d+)\b",
        text,
        re.IGNORECASE,
    )
    if both and not re.search(r"(?:and|,)\s*\d+", text, re.IGNORECASE):
        mode = _mode(both.group("mode"), both.group("mode") or "") if both.group("mode") else None
        spec = {"purpose": None, "mode": mode, "values": [int(both.group("value"))]}
        return [dict(spec), dict(spec)]
    patterns = [
        re.compile(
            r"\b(?P<prefix>nat|natural)\s+(?P<values>\d+)\s+(?P<purpose>attack(?:\s+roll)?)\b",
            re.IGNORECASE,
        ),
        re.compile(
            r"\b(?P<values>\d+)\s+(?P<purpose>dmg|damage)(?:\s+(?P<mode>die|dice|face|total))?\b",
            re.IGNORECASE,
        ),
        re.compile(
            rf"\b(?:(?P<purpose>{PURPOSE_PATTERN})\s+)?(?P<mode>{MODE_PATTERN})\s*[:=]?\s*(?P<values>{VALUES_PATTERN})",
            re.IGNORECASE,
        ),
        re.compile(
            rf"\b(?:(?P<purpose>{PURPOSE_PATTERN})\s+)?(?P<values>{VALUES_PATTERN})\s*(?:\(\s*)?(?P<mode>{MODE_PATTERN})\b",
            re.IGNORECASE,
        ),
        re.compile(
            rf"\b(?P<purpose>{PURPOSE_PATTERN})\s*(?:roll|dice|die)?\s*[:=]?\s*(?P<values>{VALUES_PATTERN})(?:\s*\(\s*(?P<mode>{MODE_PATTERN})\s*\))?",
            re.IGNORECASE,
        ),
        re.compile(
            rf"\b(?P<prefix>rolled|got|natural|nat)\s+(?:a\s+|an\s+)?(?P<values>{VALUES_PATTERN})(?:\s*\(\s*(?P<mode>{MODE_PATTERN})\s*\))?",
            re.IGNORECASE,
        ),
    ]
    found = []
    occupied = []
    for pattern in patterns:
        for match in pattern.finditer(text):
            start, end = match.span()
            if any(start < other_end and end > other_start for other_start, other_end in occupied):
                continue
            occupied.append((start, end))
            values = [int(value) for value in re.findall(r"\d+", match.group("values"))]
            found.append({
                "purpose": _purpose(match.groupdict().get("purpose")),
                "mode": _mode(match.groupdict().get("mode"), match.groupdict().get("prefix", "")),
                "values": values,
                "position": start,
            })
    found.sort(key=lambda spec: spec["position"])
    for spec in found:
        spec.pop("position")
    return found


def normalize_dice(spec, purpose, sides=20, count=1, advantage=0):
    if not isinstance(spec, dict):
        raise DiceError("dice must be supplied as labeled values", purpose)
    mode = spec.get("mode")
    if mode not in ("face", "total"):
        raise DiceError(
            f"label the {purpose.replace('_', ' ')} as face/raw dice or final total",
            purpose,
        )
    values = spec.get("values")
    if not isinstance(values, list) or not values or any(
        isinstance(value, bool) or not isinstance(value, int) for value in values
    ):
        raise DiceError(f"{purpose} dice values must be integers", purpose)
    expected = count * (2 if sides == 20 and advantage else 1)
    if len(values) != expected:
        raise DiceError(
            f"{purpose} needs {expected} value(s), got {len(values)}", purpose
        )
    if mode == "face" and any(value < 1 or value > sides for value in values):
        raise DiceError(f"face values must be between 1 and {sides}", purpose)
    if mode == "total" and any(value < 0 for value in values):
        raise DiceError("total values cannot be negative", purpose)
    if sides == 20:
        if advantage:
            selected = max(values) if advantage > 0 else min(values)
        else:
            selected = values[0]
        natural = selected if mode == "face" else spec.get("natural")
        if natural is not None and (
            isinstance(natural, bool) or not isinstance(natural, int) or not 1 <= natural <= 20
        ):
            raise DiceError("natural attack face must be between 1 and 20", purpose)
        return {
            "mode": mode, "roll": selected, "rolls": values,
            "natural": natural, "total": selected if mode == "total" else None,
        }
    if mode == "face":
        return {"mode": mode, "roll": sum(values), "rolls": values, "natural": None, "total": None}
    return {"mode": mode, "roll": values[0], "rolls": values, "natural": None, "total": values[0]}



def refuse(reason):
    return {"refused": True, "reason": reason}


def clamp_advantage(value):
    return max(-1, min(1, value))


ABILITIES = (
    "strength", "dexterity", "constitution",
    "intelligence", "wisdom", "charisma",
)

EXPLORATION_ACTIONS = {
    "persuade": {"ability": "charisma", "skill": "persuasion", "dc": 13},
    "intimidate": {"ability": "charisma", "skill": "intimidation", "dc": 13},
    "deceive": {"ability": "charisma", "skill": "deception", "dc": 13},
    "investigate": {"ability": "intelligence", "skill": "investigation", "dc": 12},
    "perceive": {"ability": "wisdom", "skill": "perception", "dc": 12},
}


class Rules:
    def __init__(self, rng=None, enforce_player_dice=False):
        self.rng = rng or random.Random()
        self.enforce_player_dice = enforce_player_dice
        self.player_dice = []

    def queue_player_dice(self, specs):
        self.player_dice.extend(specs)

    def clear_player_dice(self):
        self.player_dice.clear()

    def _dice_index(self, purpose, sides=20, count=1, advantage=0, exclude=None):
        exclude = exclude or set()
        expected = count * (2 if sides == 20 and advantage else 1)

        def compatible(spec):
            values = spec.get("values")
            if not isinstance(values, list) or len(values) != expected:
                return False
            if spec.get("mode") == "face" and any(
                not isinstance(value, int) or value < 1 or value > sides for value in values
            ):
                return False
            return True

        for index, spec in enumerate(self.player_dice):
            if index not in exclude and spec.get("purpose") == purpose and compatible(spec):
                return index
        for index, spec in enumerate(self.player_dice):
            if index not in exclude and not spec.get("purpose") and compatible(spec):
                return index
        return None

    def _take_player_dice(self, purpose, sides=20, count=1, advantage=0):
        index = self._dice_index(purpose, sides=sides, count=count, advantage=advantage)
        if index is None:
            if self.enforce_player_dice:
                raise DiceRequired(purpose)
            return None
        spec = self.player_dice.pop(index)
        return normalize_dice(spec, purpose, sides=sides, count=count, advantage=advantage)

    def _peek_player_dice(self, purpose, sides=20, count=1, advantage=0, exclude=None, attack_bonus=None):
        index = self._dice_index(
            purpose, sides=sides, count=count, advantage=advantage, exclude=exclude
        )
        if index is None:
            if self.enforce_player_dice:
                raise DiceRequired(purpose)
            return None
        normalized = normalize_dice(
            self.player_dice[index], purpose, sides=sides, count=count, advantage=advantage
        )
        if purpose == "attack" and normalized["mode"] == "total":
            computed_natural = normalized["roll"] - attack_bonus if attack_bonus is not None else None
            if normalized["natural"] is None:
                normalized["natural"] = computed_natural
            if (
                normalized["natural"] is None
                or not 1 <= normalized["natural"] <= 20
                or (computed_natural is not None and normalized["natural"] != computed_natural)
            ):
                raise DiceError(
                    "attack total must equal the natural face plus the attack bonus",
                    "attack",
                )
        return normalized

    def roll(self, sides, count=1):
        return sum(self.rng.randint(1, sides) for _ in range(count))

    def roll_d20(self, advantage=0):
        if advantage:
            rolls = [self.rng.randint(1, 20), self.rng.randint(1, 20)]
            return (max(rolls) if advantage > 0 else min(rolls)), rolls
        roll = self.rng.randint(1, 20)
        return roll, [roll]

    def resolve_attack(
        self, attacker, target, attack_bonus, damage_sides, damage_bonus,
        advantage=0, damage_count=1, player_controlled=False,
    ):
        preview_hit = None
        if player_controlled:
            attack_index = self._dice_index("attack", advantage=advantage)
            preview = self._peek_player_dice(
                "attack", advantage=advantage, attack_bonus=attack_bonus
            )
            if preview is not None:
                if preview["mode"] == "total":
                    preview_natural = preview["roll"] - attack_bonus
                    preview_total = preview["roll"]
                else:
                    preview_natural = preview["roll"]
                    preview_total = preview_natural + attack_bonus
                preview_hit = (
                    preview_natural == 20
                    or (preview_natural != 1 and preview_total >= target["ac"])
                )
                if preview_hit:
                    self._peek_player_dice(
                        "damage", sides=damage_sides, count=damage_count,
                        exclude={attack_index} if attack_index is not None else set(),
                    )
        dice = self._take_player_dice(
            "attack", advantage=advantage
        ) if player_controlled else None
        damage_dice = self._take_player_dice(
            "damage", sides=damage_sides, count=damage_count
        ) if player_controlled and preview_hit is not False else None
        if dice is None:
            attack_roll, rolls = self.roll_d20(advantage)
            dice_mode = None
            natural = attack_roll
            total = attack_roll + attack_bonus
        else:
            attack_roll = dice["roll"]
            rolls = dice["rolls"]
            dice_mode = dice["mode"]
            natural = dice["natural"]
            if dice_mode == "total":
                computed_natural = attack_roll - attack_bonus
                if natural is not None and natural != computed_natural:
                    raise DiceError(
                        "attack total must equal the natural face plus the attack bonus",
                        "attack",
                    )
                if not 1 <= computed_natural <= 20:
                    raise DiceError(
                        "attack total is outside the possible d20 range for this attack bonus",
                        "attack",
                    )
                natural = computed_natural
                total = attack_roll
            else:
                total = attack_roll + attack_bonus
                natural = attack_roll
        hit = natural == 20 or (natural != 1 and total >= target["ac"])
        result = {
            "attacker": attacker, "target": target["id"], "attack_roll": natural,
            "dice_roll": attack_roll, "dice_mode": dice_mode, "rolls": rolls,
            "natural": natural, "advantage": advantage, "total": total, "hit": hit,
        }
        if hit:
            if damage_dice is None and player_controlled and self.enforce_player_dice:
                raise DiceRequired("damage")
            if damage_dice is None:
                damage = self.roll(damage_sides, damage_count) + damage_bonus
            elif damage_dice["mode"] == "face":
                damage = damage_dice["roll"] + damage_bonus
            else:
                damage = damage_dice["roll"]
            result["damage"] = max(0, damage)
            result["critical"] = natural == 20
        return result

    def saving_throw(self, target, ability, dc):
        if "Stunned" in target.get("conditions", []) and ability in ("strength", "dexterity"):
            return {"target": target["id"], "ability": ability, "dc": dc, "save_roll": None,
                    "rolls": [], "total": None, "success": False, "auto_fail": True}
        ability = ability.lower()
        modifier = 0
        proficiency = 0
        if "abilities" in target:
            modifier = srd2024.ability_modifier(target["abilities"].get(ability, 10))
            if ability in target.get("proficiencies", {}).get("saves", []):
                proficiency = srd2024.proficiency_bonus(target.get("level", 1))
        player_controlled = "max_hp" in target and "inventory" in target
        dice = self._take_player_dice("check") if player_controlled else None
        if dice is None:
            roll, rolls = self.roll_d20()
            total = roll + modifier + proficiency
            dice_mode = None
            natural = roll
        else:
            roll = dice["roll"]
            rolls = dice["rolls"]
            dice_mode = dice["mode"]
            natural = dice["natural"]
            total = roll if dice_mode == "total" else roll + modifier + proficiency
        return {
            "target": target["id"], "ability": ability, "dc": dc,
            "save_roll": natural, "dice_roll": roll, "dice_mode": dice_mode,
            "rolls": rolls, "total": total,
            "ability_modifier": modifier, "proficiency_bonus": proficiency,
            "success": total >= dc,
        }

    def _validate_check(self, ability, dc, skill, tool, advantage, bonus, auto_success):
        if not isinstance(ability, str) or ability.lower() not in ABILITIES:
            return refuse(f"ability must be one of: {', '.join(ABILITIES)}"), None
        ability = ability.lower()
        if isinstance(dc, bool) or not isinstance(dc, int) or not 1 <= dc <= 30:
            return refuse("dc must be an integer from 1 to 30"), None
        if isinstance(advantage, bool) or not isinstance(advantage, int) or advantage not in (-1, 0, 1):
            return refuse("advantage must be -1, 0, or 1"), None
        if isinstance(bonus, bool) or not isinstance(bonus, int):
            return refuse("bonus must be an integer"), None
        if not isinstance(auto_success, bool):
            return refuse("auto_success must be a boolean"), None
        skill_key = None
        if skill is not None:
            skill_key = srd2024.normalize_skill(skill)
            if not skill_key:
                return refuse("unknown skill"), None
            if srd2024.skill_ability(skill_key) != ability:
                return refuse("skill does not match ability"), None
        if tool is not None and (not isinstance(tool, str) or not tool.strip()):
            return refuse("tool must be a non-empty string"), None
        return None, {
            "ability": ability, "dc": dc, "skill": skill_key,
            "tool": tool.strip() if tool else None, "advantage": advantage,
            "bonus": bonus, "auto_success": auto_success,
        }

    def _check_from_sheet(self, sheet, request, player_controlled=False):
        ability = request["ability"]
        skill = request["skill"]
        tool = request["tool"]
        proficiencies = sheet.get("proficiencies", {})
        skill_proficient = bool(skill and skill in proficiencies.get("skills", []))
        tool_proficient = bool(tool and tool in proficiencies.get("tools", []))
        if not proficiencies and sheet.get("skills"):
            skill_proficient = bool(skill and skill in sheet["skills"])
        proficiency = 0
        if skill_proficient or tool_proficient:
            proficiency = sheet.get(
                "proficiency_bonus", srd2024.proficiency_bonus(sheet.get("level", 1))
            )
        if "ability_modifiers" in sheet:
            modifier = sheet["ability_modifiers"].get(ability, 0)
        elif sheet.get("abilities"):
            modifier = srd2024.ability_modifier(sheet["abilities"].get(ability, 10))
        else:
            modifier = 0
        advantage = clamp_advantage(
            request["advantage"] + (1 if skill_proficient and tool_proficient else 0)
        )
        if request["auto_success"]:
            roll, rolls, total, success = None, [], None, True
            dice_mode = None
            natural = None
        else:
            dice = self._take_player_dice(
                "check", advantage=advantage
            ) if player_controlled else None
            if dice is None:
                roll, rolls = self.roll_d20(advantage)
                total = roll + modifier + proficiency + request["bonus"]
                dice_mode = None
                natural = roll
            else:
                roll = dice["roll"]
                rolls = dice["rolls"]
                dice_mode = dice["mode"]
                natural = dice["natural"]
                total = roll if dice_mode == "total" else roll + modifier + proficiency + request["bonus"]
            success = total >= request["dc"]
        return {
            "ability": ability, "skill": skill, "tool": tool, "dc": request["dc"],
            "ability_modifier": modifier, "proficiency_bonus": proficiency,
            "bonus": request["bonus"], "advantage": advantage,
            "proficient": skill_proficient or tool_proficient,
            "roll": roll, "rolls": rolls, "total": total,
            "dice_roll": roll, "dice_mode": dice_mode, "natural": natural,
            "success": success, "auto_success": request["auto_success"],
        }

    def ability_check(self, state, actor_id, ability, dc, skill=None, tool=None,
                      advantage=0, bonus=0, auto_success=False):
        error, request = self._validate_check(
            ability, dc, skill, tool, advantage, bonus, auto_success
        )
        if error:
            return error
        actor = state.character(actor_id)
        error = self._character_can_act(actor)
        if error:
            return error
        result = self._check_from_sheet(actor, request, player_controlled=True)
        return {"action": "ability_check", "actor": actor_id, **result}

    def passive_check(self, state, actor_id, ability, skill=None, tool=None, bonus=0):
        error, request = self._validate_check(
            ability, 10, skill, tool, 0, bonus, True
        )
        if error:
            return error
        actor = state.character(actor_id)
        error = self._character_can_act(actor)
        if error:
            return error
        result = self._check_from_sheet(actor, request, player_controlled=True)
        result["total"] = 10 + result["ability_modifier"] + result["proficiency_bonus"] + bonus
        result["passive"] = True
        return {"action": "passive_check", "actor": actor_id, **result}

    def contest(self, state, actor_id, target_id, ability, skill=None, advantage=0):
        error, request = self._validate_check(
            ability, 1, skill, None, advantage, 0, False
        )
        if error:
            return error
        actor = state.character(actor_id)
        error = self._character_can_act(actor)
        if error:
            return error
        target = state.character(target_id) or state.monster(target_id)
        if not target:
            return refuse("unknown contestant")
        first = self._check_from_sheet(actor, request, player_controlled=True)
        second = self._check_from_sheet(
            target, request,
            player_controlled="max_hp" in target and "inventory" in target,
        )
        winner = None if first["total"] == second["total"] else (
            actor_id if first["total"] > second["total"] else target_id
        )
        return {
            "action": "contest", "ability": ability, "skill": request["skill"],
            "participants": [
                {"actor": actor_id, **first}, {"actor": target_id, **second},
            ],
            "winner": winner, "tie": winner is None,
        }

    def gain_experience(self, state, actor_id, amount):
        actor = state.character(actor_id)
        if not actor:
            return refuse("unknown character")
        if isinstance(amount, bool) or not isinstance(amount, int) or amount < 0:
            return refuse("experience amount must be a non-negative integer")
        experience = actor["experience"] + amount
        level = srd2024.level_for_xp(experience)
        state.update_character(actor_id, experience=experience, level=level)
        return {
            "action": "gain_experience", "actor": actor_id,
            "experience": experience, "level": level,
            "proficiency_bonus": srd2024.proficiency_bonus(level),
        }

    def buy_item(self, state, actor_id, item_id, quantity=1):
        actor = state.character(actor_id)
        error = self._character_can_act(actor)
        if error:
            return error
        if isinstance(quantity, bool) or not isinstance(quantity, int) or quantity < 1:
            return refuse("quantity must be a positive integer")
        item = srd2024.item(item_id)
        if not item or item.get("cost_cp") is None:
            return refuse("item is not available for purchase")
        cost = item["cost_cp"] * quantity
        available = state.currency_cp(actor_id)
        if available < cost:
            return refuse("not enough currency")
        state.set_currency(actor_id, srd2024.currency_from_cp(available - cost))
        state.add_item(actor_id, item["id"], quantity)
        return {
            "action": "purchase", "actor": actor_id, "item": item["id"],
            "quantity": quantity, "cost_cp": cost,
            "currency": state.character(actor_id)["currency"],
        }

    def sell_item(self, state, actor_id, item_id, quantity=1):
        actor = state.character(actor_id)
        error = self._character_can_act(actor)
        if error:
            return error
        if isinstance(quantity, bool) or not isinstance(quantity, int) or quantity < 1:
            return refuse("quantity must be a positive integer")
        item = srd2024.item(item_id)
        if not item or item.get("cost_cp") is None:
            return refuse("item has no sale value")
        if state.item_count(actor_id, item["id"]) < quantity:
            return refuse("not enough items to sell")
        proceeds = item["cost_cp"] * quantity // 2
        state.remove_item(actor_id, item["id"], quantity)
        state.add_currency(actor_id, cp=proceeds)
        return {
            "action": "sale", "actor": actor_id, "item": item["id"],
            "quantity": quantity, "proceeds_cp": proceeds,
            "currency": state.character(actor_id)["currency"],
        }

    def equip_item(self, state, actor_id, item_id):
        actor = state.character(actor_id)
        error = self._character_can_act(actor)
        if error:
            return error
        item = srd2024.item(item_id)
        if not item or item["id"] not in actor["inventory"]:
            return refuse("item is not in inventory")
        category = item["category"]
        fields = {}
        if "melee" in category or "ranged" in category:
            fields["equipped_weapon"] = item["id"]
        elif category.endswith("_armor") and category != "shield_armor":
            fields["equipped_armor"] = item["id"]
        elif category == "shield_armor":
            fields["equipped_shield"] = True
        else:
            return refuse("item is not equipment")
        state.update_character(actor_id, **fields)
        return {"action": "equip", "actor": actor_id, "item": item["id"], **fields}

    def armor_class(self, state, actor_id):
        actor = state.character(actor_id)
        if not actor:
            return refuse("unknown character")
        dexterity = srd2024.ability_modifier(actor["abilities"].get("dexterity", 10))
        base = 10 + dexterity
        ac = base
        armor = srd2024.item(actor.get("equipped_armor"))
        if armor:
            if armor.get("uses_dexterity"):
                if armor.get("max_dex_modifier") is not None:
                    dexterity = min(dexterity, armor["max_dex_modifier"])
                ac = armor["ac_base"] + dexterity
            else:
                ac = armor["ac_base"]
        shield_bonus = 0
        if actor.get("equipped_shield"):
            training = actor.get("proficiencies", {}).get("armor", [])
            if "shield" in training or "all" in training:
                shield_bonus = 2
                ac += shield_bonus
        return {
            "action": "armor_class", "actor": actor_id, "ac": ac,
            "base_ac": base, "armor": armor["id"] if armor else None,
            "shield_bonus": shield_bonus,
        }

    def _fresh_economy(self):
        return {"action": True, "bonus": True, "reaction": True, "movement": 1}

    def start_combat(self, state, pc_id):
        pc = state.character(pc_id)
        dexterity_modifier = srd2024.ability_modifier(pc["abilities"].get("dexterity", 10))
        initiative_dice = self._take_player_dice("initiative")
        if initiative_dice is None:
            raw_roll = self.rng.randint(1, 20)
            pc_roll = raw_roll + dexterity_modifier
            initiative_rolls = [raw_roll]
            initiative_mode = None
        else:
            raw_roll = initiative_dice["roll"]
            pc_roll = raw_roll if initiative_dice["mode"] == "total" else raw_roll + dexterity_modifier
            initiative_rolls = initiative_dice["rolls"]
            initiative_mode = initiative_dice["mode"]
        rolls = [(pc_roll, pc_id)]
        for monster in state.monsters():
            if monster["alive"]:
                rolls.append((self.rng.randint(1, 20), monster["id"]))
        order = [cid for _, cid in sorted(rolls, key=lambda r: -r[0])]
        state.set_combat({
            "active": True, "round": 0, "order": order,
            "turn_index": len(order) - 1, "pc_id": pc_id, "started": False,
            "economy": self._fresh_economy(), "disengaged": False, "hidden": False,
            "dodging": False, "readied": False, "last_action": None, "helped": [],
            "initiative": {cid: roll for roll, cid in rolls},
            "initiative_dice": {
                "mode": initiative_mode, "rolls": initiative_rolls,
                "total": pc_roll, "modifier": dexterity_modifier,
            },
        })

    def begin_combat(self, state, pc_id):
        self.start_combat(state, pc_id)
        combat = state.combat()
        combat["started"] = True
        combat["turn_index"] = combat["order"].index(pc_id)
        state.set_combat(combat)
        return {"action": "combat_started", "combat": combat}

    def current_actor(self, state):
        combat = state.combat()
        if not combat or not combat.get("order"):
            return None
        return combat["order"][combat["turn_index"]]

    def check_end(self, state):
        combat = state.combat()
        if not combat or not combat["active"]:
            return None
        if not any(m["alive"] for m in state.monsters()):
            state.set_combat(None)
            return {"event": "victory"}
        return self._pc_defeat(state, combat)

    def _pc_defeat(self, state, combat):
        pc = state.character(combat["pc_id"])
        if pc and pc["alive"]:
            return None
        state.set_combat(None)
        return {"event": "defeat", "character": combat["pc_id"]}

    def _death_save(self, state, combat):
        pc = state.character(combat["pc_id"])
        if not pc or not pc["alive"]:
            return self._pc_defeat(state, combat)
        if pc["hp"] > 0:
            return None
        if pc.get("stable"):
            state.set_combat(None)
            return {"event": "stable", "character": pc["id"], "hp": 0}
        dice = self._take_player_dice("death_save")
        if dice is None:
            roll, rolls = self.roll_d20()
            dice_mode = None
        else:
            roll = dice["roll"]
            rolls = dice["rolls"]
            dice_mode = dice["mode"]
        successes = pc["death_successes"]
        failures = pc["death_failures"]
        if roll == 20:
            state.update_character(
                pc["id"], hp=1, alive=True, stable=False,
                death_successes=0, death_failures=0,
            )
            state.remove_condition(pc["id"], "Unconscious")
            return {
                "event": "death_save", "character": pc["id"], "roll": roll,
                "rolls": rolls, "dice_mode": dice_mode, "success": True, "result": "regain_1_hp", "hp": 1,
            }
        success = roll >= 10 and roll != 1
        if roll == 1:
            failures += 2
        elif success:
            successes += 1
        else:
            failures += 1
        save = {
            "event": "death_save", "character": pc["id"], "roll": roll,
            "rolls": rolls, "dice_mode": dice_mode, "success": success, "successes": successes,
            "failures": failures, "hp": 0,
        }
        if failures >= 3:
            state.update_character(
                pc["id"], alive=False, hp=0, stable=False,
                death_successes=successes, death_failures=failures,
            )
            state.set_combat(None)
            return {"event": "defeat", "character": pc["id"], "death_save": save}
        if successes >= 3:
            state.update_character(
                pc["id"], stable=True, death_successes=0, death_failures=0,
            )
            state.set_combat(None)
            return {
                "event": "stable", "character": pc["id"], "hp": 0,
                "death_save": save,
            }
        state.update_character(
            pc["id"], death_successes=successes, death_failures=failures,
        )
        return save

    def _reset_pc_turn(self, combat):
        combat["economy"] = self._fresh_economy()
        combat["disengaged"] = False
        combat["hidden"] = False
        combat["dodging"] = False
        combat["readied"] = False
        combat["last_action"] = None

    def advance_to_player_turn(self, state):
        combat = state.combat()
        events = []
        if not combat or not combat["active"]:
            return events
        if not combat.get("order"):
            state.set_combat(None)
            return events
        if combat.get("pending_death_save"):
            try:
                save = self._death_save(state, combat)
            except DiceError as e:
                events.append({
                    "event": "dice_required", "character": combat["pc_id"],
                    "purpose": "death_save", "reason": str(e),
                })
                state.set_combat(combat)
                return events
            combat["pending_death_save"] = False
            if save:
                events.append(save)
            if not state.combat() or not state.combat().get("active"):
                return events
            self._reset_pc_turn(combat)
            state.set_combat(combat)
            return events
        combat["turn_index"] = (combat["turn_index"] + 1) % len(combat["order"])
        if combat["turn_index"] == 0:
            combat["round"] += 1
        while True:
            actor_id = combat["order"][combat["turn_index"]]
            if actor_id == combat["pc_id"]:
                pc = state.character(actor_id)
                if not pc or not pc["alive"]:
                    death = self._pc_defeat(state, combat)
                    if death:
                        events.append(death)
                    return events
                if pc["hp"] <= 0:
                    try:
                        save = self._death_save(state, combat)
                    except DiceError as e:
                        combat["pending_death_save"] = True
                        events.append({
                            "event": "dice_required", "character": actor_id,
                            "purpose": "death_save", "reason": str(e),
                        })
                        state.set_combat(combat)
                        return events
                    if save:
                        events.append(save)
                    if not state.combat() or not state.combat().get("active"):
                        return events
                    self._reset_pc_turn(combat)
                    state.set_combat(combat)
                    return events
                if "Stunned" in pc["conditions"]:
                    state.remove_condition(actor_id, "Stunned")
                    events.append({"event": "stunned_skip", "character": actor_id})
                else:
                    self._reset_pc_turn(combat)
                    state.set_combat(combat)
                    return events
            else:
                monster = state.monster(actor_id)
                if monster is not None and monster["alive"]:
                    pc = state.character(combat["pc_id"])
                    death = self._pc_defeat(state, combat)
                    if death:
                        events.append(death)
                        return events
                    if monster["room"] != pc["room"]:
                        state.update_monster(actor_id, room=pc["room"])
                        events.append({"event": "chase", "monster": actor_id, "room": pc["room"]})
                        if combat.get("readied") and combat["economy"]["reaction"]:
                            events.append(self._pc_attack(state, state.monster(actor_id), combat, readied=True))
                            combat["readied"] = False
                            combat["economy"]["reaction"] = False
                            state.set_combat(combat)
                            end = self.check_end(state)
                            if end:
                                events.append(end)
                                if not state.combat() or not state.combat().get("active"):
                                    return events
                        monster = state.monster(actor_id)
                    pc = state.character(combat["pc_id"])
                    if not pc or not pc["alive"]:
                        death = self._pc_defeat(state, combat)
                        if death:
                            events.append(death)
                        return events
                    if combat.get("hidden"):
                        events.append({"event": "hold", "monster": actor_id, "reason": "hidden"})
                    elif monster["alive"] and monster["room"] == pc["room"]:
                        events.append(self._monster_attack(state, monster, combat))
                        pc = state.character(combat["pc_id"])
                        if not pc["alive"]:
                            death = self._pc_defeat(state, combat)
                            if death:
                                events.append(death)
                            return events
                    else:
                        events.append({"event": "hold", "monster": actor_id})
            combat["turn_index"] = (combat["turn_index"] + 1) % len(combat["order"])
            if combat["turn_index"] == 0:
                combat["round"] += 1
            state.set_combat(combat)

    def _consume_action(self, combat, name):
        if not combat["economy"]["action"]:
            return refuse("no action left this turn")
        combat["economy"]["action"] = False
        combat["last_action"] = name
        return None

    def _character_can_act(self, actor):
        if not actor or not actor["alive"]:
            return refuse("character is not alive")
        if actor["hp"] <= 0 or "Unconscious" in actor.get("conditions", []):
            return refuse("character is unconscious")
        return None

    def _validate_actor_turn(self, state, actor_id):
        combat = state.combat()
        if not combat or not combat["active"]:
            return None, refuse("no active combat")
        actor = state.character(actor_id)
        error = self._character_can_act(actor)
        if error:
            return combat, error
        if self.current_actor(state) != actor_id:
            return combat, refuse("not your turn")
        return combat, None

    def _pc_attack(self, state, target, combat, readied=False):
        pc = state.character(combat["pc_id"])
        advantage = 0
        if "Prone" in pc["conditions"] or "Poisoned" in pc["conditions"]:
            advantage -= 1
        if "Prone" in target["conditions"]:
            advantage += 1
        advantage = clamp_advantage(advantage)
        weapon = srd2024.item(pc.get("equipped_weapon"))
        if not weapon or not weapon.get("damage"):
            result = self.resolve_attack(
                pc["name"], target, 3, 8, 2, advantage=advantage,
                player_controlled=True,
            )
        else:
            damage = weapon["damage"]
            attack_ability = weapon.get("attack_ability", "strength")
            properties = [str(value).lower() for value in weapon.get("properties", [])]
            if "finesse" in properties:
                attack_ability = (
                    "dexterity"
                    if pc["abilities"].get("dexterity", 10) > pc["abilities"].get("strength", 10)
                    else "strength"
                )
            modifier = srd2024.ability_modifier(pc["abilities"].get(attack_ability, 10))
            weapon_training = pc.get("proficiencies", {}).get("weapons", [])
            category = weapon["category"]
            proficient = bool(
                weapon["id"] in weapon_training
                or category in weapon_training
                or category.split("_")[0] in weapon_training
                or "all" in weapon_training
            )
            attack_bonus = modifier + (
                srd2024.proficiency_bonus(pc.get("level", 1)) if proficient else 0
            )
            if damage.get("sides") is None:
                damage_sides, damage_count = 1, 1
                damage_bonus = damage.get("fixed", 1) - 1 + modifier
            else:
                damage_sides = damage["sides"]
                damage_count = damage.get("count", 1)
                damage_bonus = modifier
            result = self.resolve_attack(
                pc["name"], target, attack_bonus, damage_sides, damage_bonus,
                advantage=advantage, damage_count=damage_count,
                player_controlled=True,
            )
            result.update({
                "weapon": weapon["id"], "attack_ability": attack_ability,
                "attack_bonus": attack_bonus, "damage_dice": damage,
            })
        result["action"] = "readied_attack" if readied else "attack"
        if result["hit"]:
            result["target_hp"] = self._damage_monster(state, target["id"], result["damage"])
        return result

    def _monster_attack(self, state, monster, combat):
        pc = state.character(combat["pc_id"])
        advantage = 0
        if "Prone" in pc["conditions"] or "Stunned" in pc["conditions"]:
            advantage += 1
        if combat.get("dodging"):
            advantage -= 1
        if monster["id"] in combat.get("helped", []):
            advantage -= 1
            combat["helped"] = [m for m in combat["helped"] if m != monster["id"]]
        result = self.resolve_attack(
            monster["name"], pc, 1, 6, 1, advantage=clamp_advantage(advantage)
        )
        if result["hit"]:
            was_unconscious = pc["hp"] <= 0
            result["pc_hp"] = self._damage_character(
                state, pc["id"], result["damage"], critical=result.get("critical", False)
            )
            if was_unconscious:
                updated = state.character(pc["id"])
                result["death_failures"] = updated["death_failures"]
                result["damage_at_zero"] = True
            if result["pc_hp"] <= 0:
                result["unconscious"] = state.character(pc["id"])["alive"]
            if result.get("critical") and state.character(pc["id"])["alive"]:
                state.add_condition(pc["id"], "Prone")
                result["condition"] = "Prone"
        state.set_combat(combat)
        return result

    def get_state_tool(self, state):
        return {"snapshot": state.snapshot(include_world_memory=False)}

    def _perception_observations(self, state, actor):
        room = actor["room"]
        known = set(state.known_rooms())
        exits = [exit_room for exit_room in state.room_graph().get(room, []) if exit_room in known]
        creatures = [
            f"{monster['name']} ({monster['id']})"
            for monster in state.monsters()
            if monster["alive"] and monster["room"] == room
        ]
        observations = [
            "Known exits: " + (", ".join(exits) if exits else "none")
        ]
        observations.append(
            "Visible creatures: " + (", ".join(creatures) if creatures else "none")
        )
        return observations

    def attempt(self, state, actor_id, description, ability="dexterity", dc=12,
                advantage=0, auto_success=False, skill=None, tool=None, bonus=0):
        if not isinstance(description, str) or not description.strip():
            return refuse("description must be a non-empty string")
        error, request = self._validate_check(
            ability, dc, skill, tool, advantage, bonus, auto_success
        )
        if error:
            return error
        actor = state.character(actor_id)
        error = self._character_can_act(actor)
        if error:
            return error
        combat = state.combat()
        in_combat = bool(combat and combat.get("active"))
        if in_combat:
            if self.current_actor(state) != actor_id:
                return refuse("not your turn")
            if not combat["economy"]["action"]:
                return refuse("no action left this turn")
        result = self._check_from_sheet(actor, request, player_controlled=True)
        if in_combat:
            error = self._consume_action(combat, "attempt")
            if error:
                return error
            state.set_combat(combat)
        response = {
            "action": "attempt", "description": description.strip(),
            "actor": actor_id, **result,
        }
        if result.get("skill") == "perception":
            response["observations"] = (
                self._perception_observations(state, actor) if result.get("success") else []
            )
        return response

    def exploration_action(self, state, actor_id, name, description, target=None):
        config = EXPLORATION_ACTIONS.get(name)
        if not config:
            return refuse(f"unknown exploration action: {name}")
        if target is not None and (not isinstance(target, str) or not target.strip()):
            return refuse("target must be a non-empty string")
        result = self.attempt(
            state, actor_id, description, ability=config["ability"],
            skill=config["skill"], dc=config["dc"]
        )
        if result.get("refused"):
            return result
        result["action"] = name
        result["target"] = target.strip() if target else None
        if target and result["success"] and name in ("persuade", "intimidate", "deceive"):
            target = target.strip()
            if name == "deceive":
                record = state.remember(target, f"Ada deceived {target}.", kind="flag")
            else:
                disposition = 1 if name == "persuade" else -1
                verb = "persuaded" if name == "persuade" else "intimidated"
                record = state.remember(
                    target, f"Ada {verb} {target}.", kind="npc", disposition=disposition
                )
            result["memory"] = record
        return result

    def attack(self, state, actor_id, target_id):
        combat = state.combat()
        actor = state.character(actor_id)
        target = state.monster(target_id)
        error = self._character_can_act(actor)
        if error:
            return error
        if not target or not target["alive"]:
            return refuse("target is not alive")
        if target["room"] != actor["room"]:
            return refuse("target is not in your room")
        if not combat or not combat["active"]:
            self.start_combat(state, actor_id)
            combat = state.combat()
            combat["started"] = True
            combat["turn_index"] = combat["order"].index(actor_id)
            state.set_combat(combat)
        elif self.current_actor(state) != actor_id:
            return refuse("not your turn")
        if not combat["economy"]["action"]:
            return refuse("no action left this turn")
        result = self._pc_attack(state, target, combat)
        if result.get("refused"):
            state.set_combat(combat)
            return result
        error = self._consume_action(combat, "attack")
        if error:
            return error
        state.set_combat(combat)
        return result

    def offhand_attack(self, state, actor_id, target_id):
        combat, error = self._validate_actor_turn(state, actor_id)
        if error:
            return error
        if combat["last_action"] != "attack":
            return refuse("offhand attack requires an attack action this turn")
        if not combat["economy"]["bonus"]:
            return refuse("no bonus action left this turn")
        target = state.monster(target_id)
        if not target or not target["alive"]:
            return refuse("target is not alive")
        actor = state.character(actor_id)
        if target["room"] != actor["room"]:
            return refuse("target is not in your room")
        result = self._pc_attack(state, target, combat)
        if result.get("refused"):
            state.set_combat(combat)
            return result
        combat["economy"]["bonus"] = False
        result["action"] = "offhand_attack"
        state.set_combat(combat)
        return result

    def cast_spell(self, state, actor_id, spell):
        combat = state.combat()
        actor = state.character(actor_id)
        error = self._character_can_act(actor)
        if error:
            return error
        if spell != "fireball":
            return refuse("M2 spell subset: only 'fireball' is available")
        targets = [m for m in state.monsters() if m["alive"] and m["room"] == actor["room"]]
        if not targets:
            return refuse("no targets in your room")
        if not combat or not combat["active"]:
            self.start_combat(state, actor_id)
            combat = state.combat()
            combat["started"] = True
            combat["turn_index"] = combat["order"].index(actor_id)
            state.set_combat(combat)
        elif self.current_actor(state) != actor_id:
            return refuse("not your turn")
        if not combat["economy"]["action"]:
            return refuse("no action left this turn")
        damage_dice = self._take_player_dice("damage", sides=6, count=2)
        error = self._consume_action(combat, "cast_spell")
        if error:
            return error
        results = []
        for target in targets:
            save = self.saving_throw(target, "dexterity", 15)
            if damage_dice is None:
                base = self.roll(6, 2)
            elif damage_dice["mode"] == "face":
                base = damage_dice["roll"]
            else:
                base = damage_dice["roll"]
            damage = base if not save["success"] else base // 2
            new_hp = self._damage_monster(state, target["id"], damage) if damage else target["hp"]
            results.append({**save, "damage": damage, "target_hp": new_hp})
        state.set_combat(combat)
        return {
            "action": "cast_spell", "spell": "fireball", "targets": results,
            "damage_mode": damage_dice["mode"] if damage_dice else None,
        }

    def stand(self, state, actor_id):
        actor = state.character(actor_id)
        error = self._character_can_act(actor)
        if error:
            return error
        if "Prone" not in actor["conditions"]:
            return refuse("character is not prone")
        if actor.get("speed", 30) <= 0:
            return refuse("character cannot right themselves with 0 speed")
        combat = state.combat()
        if combat and combat.get("active"):
            if self.current_actor(state) != actor_id:
                return refuse("not your turn")
            if combat["economy"]["movement"] < 0.5:
                return refuse("no movement left to stand")
            combat["economy"]["movement"] -= 0.5
        state.remove_condition(actor_id, "Prone")
        if combat and combat.get("active"):
            state.set_combat(combat)
        return {
            "action": "stand", "actor": actor_id,
            "movement": combat["economy"]["movement"] if combat and combat.get("active") else None,
        }

    def dash(self, state, actor_id):
        combat, error = self._validate_actor_turn(state, actor_id)
        if error:
            return error
        error = self._consume_action(combat, "dash")
        if error:
            return error
        combat["economy"]["movement"] += 1
        state.set_combat(combat)
        return {"action": "dash", "movement": combat["economy"]["movement"]}

    def disengage(self, state, actor_id):
        combat, error = self._validate_actor_turn(state, actor_id)
        if error:
            return error
        error = self._consume_action(combat, "disengage")
        if error:
            return error
        combat["disengaged"] = True
        state.set_combat(combat)
        return {"action": "disengage"}

    def dodge(self, state, actor_id):
        combat, error = self._validate_actor_turn(state, actor_id)
        if error:
            return error
        error = self._consume_action(combat, "dodge")
        if error:
            return error
        combat["dodging"] = True
        state.set_combat(combat)
        return {"action": "dodge"}

    def help(self, state, actor_id, target_id):
        combat, error = self._validate_actor_turn(state, actor_id)
        if error:
            return error
        target = state.monster(target_id)
        if not target or not target["alive"]:
            return refuse("target is not alive")
        error = self._consume_action(combat, "help")
        if error:
            return error
        combat["helped"] = combat.get("helped", []) + [target_id]
        state.set_combat(combat)
        return {"action": "help", "target": target_id, "effect": "next attack has disadvantage"}

    def hide(self, state, actor_id):
        combat, error = self._validate_actor_turn(state, actor_id)
        if error:
            return error
        error = self._consume_action(combat, "hide")
        if error:
            return error
        combat["hidden"] = True
        state.set_combat(combat)
        return {"action": "hide"}

    def ready(self, state, actor_id):
        combat, error = self._validate_actor_turn(state, actor_id)
        if error:
            return error
        error = self._consume_action(combat, "ready")
        if error:
            return error
        combat["readied"] = True
        state.set_combat(combat)
        return {"action": "ready", "trigger": "a monster enters your room"}

    def use_item(self, state, actor_id, item):
        actor = state.character(actor_id)
        error = self._character_can_act(actor)
        if error:
            return error
        if item not in actor["inventory"]:
            return refuse(f"no {item} in inventory")
        if item != "potion":
            return refuse(f"cannot use {item}")
        combat = state.combat()
        if combat and combat["active"]:
            if self.current_actor(state) != actor_id:
                return refuse("not your turn")
            error = self._consume_action(combat, "use_item")
            if error:
                return error
        new_hp = min(actor["hp"] + 4, actor["max_hp"])
        remaining = [i for i in actor["inventory"] if i != item]
        state.update_character(
            actor_id, hp=new_hp, alive=True, stable=False,
            death_successes=0, death_failures=0,
        )
        state.set_inventory(actor_id, remaining)
        if combat and combat["active"]:
            state.set_combat(combat)
        return {"action": "use_item", "item": item, "hp": new_hp}

    WANDERERS = [
        {"name": "Wolf", "hp": 7, "ac": 12},
        {"name": "Bandit", "hp": 9, "ac": 13},
        {"name": "Giant Rat", "hp": 4, "ac": 11},
    ]

    def _spawn_wanderer(self, state, room, pc_id):
        idx = self.rng.randint(1, len(self.WANDERERS)) - 1
        template = self.WANDERERS[idx]
        new_id = f"wand{len(state.monsters()) + 1}"
        state.spawn_monster(new_id, template["name"], template["hp"], template["ac"], room)
        event = {"event": "encounter", "monster": template["name"], "room": room, "id": new_id}
        combat = state.combat()
        if not combat or not combat["active"]:
            try:
                self.begin_combat(state, pc_id)
            except DiceError as e:
                if not isinstance(e, DiceRequired):
                    self.clear_player_dice()
                event["dice_required"] = e.purpose or "initiative"
                event["reason"] = str(e)
                event["pending_combat"] = True
                return event
            event["combat_started"] = True
        return event

    def move(self, state, actor_id, room, action="move"):
        actor = state.character(actor_id)
        error = self._character_can_act(actor)
        if error:
            return error
        graph = state.room_graph()
        if room not in graph:
            return refuse(f"unknown room: {room}")
        current = actor["room"]
        if room == current:
            return refuse(f"already in {room}")
        if room not in graph.get(current, []):
            return refuse(f"no path from {current} to {room}")
        combat = state.combat()
        had_combat = bool(combat and combat["active"])
        if had_combat:
            if self.current_actor(state) != actor_id:
                return refuse("not your turn")
            if combat["economy"]["movement"] <= 0:
                return refuse("no movement left this turn")
            combat["economy"]["movement"] -= 1
        if "Prone" in actor["conditions"]:
            state.remove_condition(actor_id, "Prone")
        if had_combat and combat.get("hidden"):
            combat["hidden"] = False
        opportunity_attacks = []
        if had_combat and not combat.get("disengaged"):
            for monster in state.monsters():
                if monster["alive"] and monster["room"] == current:
                    if combat["economy"]["reaction"]:
                        result = self.resolve_attack(monster["name"], actor, 1, 6, 1)
                        if result["hit"]:
                            was_unconscious = actor["hp"] <= 0
                            result["pc_hp"] = self._damage_character(
                                state, actor_id, result["damage"],
                                critical=result.get("critical", False),
                            )
                            if was_unconscious:
                                result["death_failures"] = state.character(actor_id)["death_failures"]
                                result["damage_at_zero"] = True
                            if result.get("critical") and state.character(actor_id)["alive"]:
                                state.add_condition(actor_id, "Prone")
                                result["condition"] = "Prone"
                        opportunity_attacks.append(result)
                        combat["economy"]["reaction"] = False
                    else:
                        opportunity_attacks.append({"event": "no_reaction", "monster": monster["id"]})
                    break
        if had_combat:
            current_pc = state.character(actor_id)
            if not current_pc["alive"]:
                death = self._pc_defeat(state, combat)
                if death:
                    opportunity_attacks.append(death)
                return {"action": action, "room": current, "opportunity_attacks": opportunity_attacks}
            if current_pc["hp"] <= 0:
                opportunity_attacks.append({"event": "unconscious", "character": actor_id})
                state.set_combat(combat)
                return {"action": action, "room": current, "opportunity_attacks": opportunity_attacks}
        state.update_character(actor_id, room=room)
        state.advance_time(5)
        travel_events = []
        known = state.known_rooms()
        if room not in known:
            known.append(room)
            state.set_known_rooms(known)
            gold = self.rng.randint(5, 15)
            state.add_gold(actor_id, gold)
            travel_events.append({"event": "discovery", "room": room, "gold": gold})
        if self.rng.randint(1, 20) <= 4:
            travel_events.append(self._spawn_wanderer(state, room, actor_id))
        if had_combat:
            state.set_combat(combat)
        return {"action": action, "room": room, "opportunity_attacks": opportunity_attacks, "events": travel_events}

    def flee(self, state, actor_id):
        combat = state.combat()
        if not combat or not combat["active"]:
            return refuse("not in combat")
        if self.current_actor(state) != actor_id:
            return refuse("not your turn")
        return self.move(state, actor_id, state.safe_room(), action="flee")

    def _damage_character(self, state, char_id, amount, critical=False):
        char = state.character(char_id)
        if not char or not char["alive"] or amount <= 0:
            return char["hp"] if char else 0
        if char["hp"] <= 0:
            failures = char["death_failures"] + (2 if critical else 1)
            if amount >= char["max_hp"] or failures >= 3:
                state.update_character(
                    char_id, hp=0, alive=False, stable=False,
                    death_failures=failures,
                )
            else:
                state.update_character(
                    char_id, hp=0, alive=True, stable=False,
                    death_failures=failures,
                )
                state.add_condition(char_id, "Unconscious")
            return 0
        remaining = amount - char["hp"]
        new_hp = max(char["hp"] - amount, 0)
        if new_hp == 0:
            if remaining >= char["max_hp"]:
                state.update_character(
                    char_id, hp=0, alive=False, stable=False,
                    death_successes=0, death_failures=0,
                )
            else:
                state.update_character(
                    char_id, hp=0, alive=True, stable=False,
                    death_successes=0, death_failures=0,
                )
                state.add_condition(char_id, "Unconscious")
        else:
            state.update_character(char_id, hp=new_hp, alive=True)
            if "Unconscious" in char["conditions"]:
                state.remove_condition(char_id, "Unconscious")
        return new_hp

    def _damage_monster(self, state, monster_id, amount):
        monster = state.monster(monster_id)
        new_hp = max(monster["hp"] - amount, 0)
        state.update_monster(monster_id, hp=new_hp, alive=new_hp > 0)
        return new_hp
