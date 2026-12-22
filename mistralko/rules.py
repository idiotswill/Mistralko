import random


def refuse(reason):
    return {"refused": True, "reason": reason}


class Rules:
    def __init__(self, rng=None):
        self.rng = rng or random.Random()

    def roll(self, sides, count=1):
        return sum(self.rng.randint(1, sides) for _ in range(count))

    def resolve_attack(self, attacker, target, attack_bonus, damage_sides, damage_bonus):
        attack_roll = self.rng.randint(1, 20)
        total = attack_roll + attack_bonus
        hit = attack_roll == 20 or (attack_roll != 1 and total >= target["ac"])
        result = {
            "attacker": attacker, "target": target["id"], "attack_roll": attack_roll,
            "total": total, "hit": hit,
        }
        if hit:
            result["damage"] = self.roll(damage_sides) + damage_bonus
        return result

    def start_combat(self, state, pc_id):
        combatants = [pc_id] + [m["id"] for m in state.monsters() if m["alive"]]
        rolls = [(self.rng.randint(1, 20), cid) for cid in combatants]
        order = [cid for _, cid in sorted(rolls, key=lambda r: -r[0])]
        state.set_combat({
            "active": True, "round": 0, "order": order,
            "turn_index": len(order) - 1, "pc_id": pc_id, "started": False,
        })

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
        pc = state.character(combat["pc_id"])
        if not pc or not pc["alive"]:
            state.set_combat(None)
            return {"event": "defeat"}
        return None

    def advance_to_player_turn(self, state):
        combat = state.combat()
        events = []
        if not combat or not combat["active"]:
            return events
        combat["turn_index"] = (combat["turn_index"] + 1) % len(combat["order"])
        if combat["turn_index"] == 0:
            combat["round"] += 1
        while True:
            actor_id = combat["order"][combat["turn_index"]]
            if actor_id == combat["pc_id"]:
                state.set_combat(combat)
                return events
            monster = state.monster(actor_id)
            if monster is not None and monster["alive"]:
                pc = state.character(combat["pc_id"])
                if not pc["alive"]:
                    state.set_combat(None)
                    events.append({"event": "defeat"})
                    return events
                if monster["room"] == pc["room"]:
                    result = self.resolve_attack(monster["name"], pc, 1, 6, 1)
                    if result["hit"]:
                        result["pc_hp"] = self._damage_character(state, pc["id"], result["damage"])
                    events.append(result)
                    if not state.character(pc["id"])["alive"]:
                        state.set_combat(None)
                        events.append({"event": "defeat"})
                        return events
                else:
                    events.append({"event": "hold", "monster": monster["id"]})
            combat["turn_index"] = (combat["turn_index"] + 1) % len(combat["order"])
            if combat["turn_index"] == 0:
                combat["round"] += 1
            state.set_combat(combat)

    def get_state_tool(self, state):
        return {"snapshot": state.snapshot()}

    def attack(self, state, actor_id, target_id):
        combat = state.combat()
        actor = state.character(actor_id)
        target = state.monster(target_id)
        if not combat or not combat["active"]:
            return refuse("no active combat")
        if not actor or not actor["alive"]:
            return refuse("character is not alive")
        if not target or not target["alive"]:
            return refuse("target is not alive")
        if self.current_actor(state) != actor_id:
            return refuse("not your turn")
        if target["room"] != actor["room"]:
            return refuse("target is not in your room")
        result = self.resolve_attack(actor["name"], target, 3, 8, 2)
        result["action"] = "attack"
        if result["hit"]:
            result["target_hp"] = self._damage_monster(state, target_id, result["damage"])
        return result

    def move(self, state, actor_id, room, action="move"):
        actor = state.character(actor_id)
        if not actor or not actor["alive"]:
            return refuse("character is not alive")
        if room not in state.rooms():
            return refuse(f"unknown room: {room}")
        if room == actor["room"]:
            return refuse(f"already in {room}")
        combat = state.combat()
        opportunity_attacks = []
        if combat and combat["active"]:
            for monster in state.monsters():
                if monster["alive"] and monster["room"] == actor["room"]:
                    result = self.resolve_attack(monster["name"], actor, 1, 6, 1)
                    if result["hit"]:
                        result["pc_hp"] = self._damage_character(state, actor_id, result["damage"])
                    opportunity_attacks.append(result)
                    if not state.character(actor_id)["alive"]:
                        state.set_combat(None)
                        return {
                            "action": action, "refused": False,
                            "opportunity_attacks": opportunity_attacks, "event": "defeat",
                        }
        state.update_character(actor_id, room=room)
        return {"action": action, "room": room, "opportunity_attacks": opportunity_attacks}

    def flee(self, state, actor_id):
        combat = state.combat()
        if not combat or not combat["active"]:
            return refuse("not in combat")
        if self.current_actor(state) != actor_id:
            return refuse("not your turn")
        return self.move(state, actor_id, state.safe_room(), action="flee")

    def use_item(self, state, actor_id, item):
        actor = state.character(actor_id)
        if not actor or not actor["alive"]:
            return refuse("character is not alive")
        if item not in actor["inventory"]:
            return refuse(f"no {item} in inventory")
        if item != "potion":
            return refuse(f"cannot use {item}")
        new_hp = min(actor["hp"] + 4, actor["max_hp"])
        remaining = [i for i in actor["inventory"] if i != item]
        state.update_character(actor_id, hp=new_hp)
        state.set_inventory(actor_id, remaining)
        return {"action": "use_item", "item": item, "hp": new_hp}

    def _damage_character(self, state, char_id, amount):
        char = state.character(char_id)
        new_hp = max(char["hp"] - amount, 0)
        state.update_character(char_id, hp=new_hp, alive=new_hp > 0)
        return new_hp

    def _damage_monster(self, state, monster_id, amount):
        monster = state.monster(monster_id)
        new_hp = max(monster["hp"] - amount, 0)
        state.update_monster(monster_id, hp=new_hp, alive=new_hp > 0)
        return new_hp
