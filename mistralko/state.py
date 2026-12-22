import json
import sqlite3
import time


class GameState:
    def __init__(self, path=":memory:"):
        self.db = sqlite3.connect(path, check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.executescript(
            """
            CREATE TABLE IF NOT EXISTS characters(
                id TEXT PRIMARY KEY, name TEXT, hp INTEGER, max_hp INTEGER,
                ac INTEGER, room TEXT, inventory TEXT, alive INTEGER,
                conditions TEXT DEFAULT '[]', gold INTEGER DEFAULT 0
            );
            CREATE TABLE IF NOT EXISTS monsters(
                id TEXT PRIMARY KEY, name TEXT, hp INTEGER, max_hp INTEGER,
                ac INTEGER, room TEXT, alive INTEGER,
                conditions TEXT DEFAULT '[]'
            );
            CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY, value TEXT);
            CREATE TABLE IF NOT EXISTS turns(
                id INTEGER PRIMARY KEY AUTOINCREMENT, player_input TEXT,
                narration TEXT, status TEXT, error TEXT, created_at REAL
            );
            """
        )
        for table in ("characters", "monsters"):
            cols = [r["name"] for r in self.db.execute(f"PRAGMA table_info({table})")]
            if "conditions" not in cols:
                self.db.execute(f"ALTER TABLE {table} ADD COLUMN conditions TEXT DEFAULT '[]'")
        cols = [r["name"] for r in self.db.execute("PRAGMA table_info(characters)")]
        if "gold" not in cols:
            self.db.execute("ALTER TABLE characters ADD COLUMN gold INTEGER DEFAULT 0")
        self.db.commit()

    def setup_map(self, graph, known_rooms, safe_room, time_minutes=540):
        self._set_meta("room_graph", json.dumps(graph))
        self._set_meta("known_rooms", json.dumps(known_rooms))
        self._set_meta("safe_room", safe_room)
        self._set_meta("time", time_minutes)

    def room_graph(self):
        raw = self._get_meta("room_graph")
        if raw:
            return json.loads(raw)
        rooms = json.loads(self._get_meta("rooms") or "[]")
        return {room: [r for r in rooms if r != room] for room in rooms}

    def known_rooms(self):
        raw = self._get_meta("known_rooms")
        if raw:
            return json.loads(raw)
        return json.loads(self._get_meta("rooms") or "[]")

    def set_known_rooms(self, known):
        self._set_meta("known_rooms", json.dumps(known))

    def time_minutes(self):
        raw = self._get_meta("time")
        return int(raw) if raw else 540

    def advance_time(self, minutes):
        self._set_meta("time", self.time_minutes() + minutes)

    def add_gold(self, id, amount):
        self._update("characters", id, {"gold": self.character(id)["gold"] + amount})

    def set_rooms(self, rooms, safe_room):
        self._set_meta("rooms", json.dumps(rooms))
        self._set_meta("safe_room", safe_room)

    def rooms(self):
        return json.loads(self._get_meta("rooms") or "[]")

    def safe_room(self):
        return self._get_meta("safe_room")

    def create_character(self, id, name, hp, ac, room, inventory=None):
        self.db.execute(
            "INSERT INTO characters(id,name,hp,max_hp,ac,room,inventory,alive,conditions) "
            "VALUES(?,?,?,?,?,?,?,1,'[]')",
            (id, name, hp, hp, ac, room, json.dumps(inventory or [])),
        )
        self.db.commit()

    def spawn_monster(self, id, name, hp, ac, room):
        self.db.execute(
            "INSERT INTO monsters(id,name,hp,max_hp,ac,room,alive,conditions) "
            "VALUES(?,?,?,?,?,?,1,'[]')",
            (id, name, hp, hp, ac, room),
        )
        self.db.commit()

    def character(self, id):
        if not isinstance(id, str):
            return None
        row = self.db.execute("SELECT * FROM characters WHERE id=?", (id,)).fetchone()
        return self._character(row) if row else None

    def monster(self, id):
        if not isinstance(id, str):
            return None
        row = self.db.execute("SELECT * FROM monsters WHERE id=?", (id,)).fetchone()
        return self._monster(row) if row else None

    def characters(self):
        return [self._character(r) for r in self.db.execute("SELECT * FROM characters")]

    def monsters(self):
        return [self._monster(r) for r in self.db.execute("SELECT * FROM monsters")]

    def update_character(self, id, **fields):
        self._update("characters", id, fields)

    def update_monster(self, id, **fields):
        self._update("monsters", id, fields)

    def set_inventory(self, id, items):
        self._update("characters", id, {"inventory": json.dumps(items)})

    def _update(self, table, id, fields):
        sets = ", ".join(f"{k}=?" for k in fields)
        self.db.execute(f"UPDATE {table} SET {sets} WHERE id=?", (*fields.values(), id))
        self.db.commit()

    def _character(self, row):
        return {
            "id": row["id"], "name": row["name"], "hp": row["hp"],
            "max_hp": row["max_hp"], "ac": row["ac"], "room": row["room"],
            "inventory": json.loads(row["inventory"] or "[]"), "alive": bool(row["alive"]),
            "conditions": json.loads(row["conditions"] or "[]"), "gold": row["gold"] or 0,
        }

    def _monster(self, row):
        return {
            "id": row["id"], "name": row["name"], "hp": row["hp"],
            "max_hp": row["max_hp"], "ac": row["ac"], "room": row["room"],
            "alive": bool(row["alive"]),
            "conditions": json.loads(row["conditions"] or "[]"),
        }

    def _table_for(self, id):
        if self.db.execute("SELECT 1 FROM characters WHERE id=?", (id,)).fetchone():
            return "characters"
        if self.db.execute("SELECT 1 FROM monsters WHERE id=?", (id,)).fetchone():
            return "monsters"
        return None

    def get_conditions(self, id):
        table = self._table_for(id)
        if not table:
            return []
        row = self.db.execute(f"SELECT conditions FROM {table} WHERE id=?", (id,)).fetchone()
        return json.loads(row["conditions"] or "[]") if row else []

    def add_condition(self, id, condition):
        table = self._table_for(id)
        if not table:
            return
        current = self.get_conditions(id)
        if condition not in current:
            current.append(condition)
            self.db.execute(
                f"UPDATE {table} SET conditions=? WHERE id=?", (json.dumps(current), id)
            )
            self.db.commit()

    def remove_condition(self, id, condition):
        table = self._table_for(id)
        if not table:
            return
        current = [c for c in self.get_conditions(id) if c != condition]
        self.db.execute(
            f"UPDATE {table} SET conditions=? WHERE id=?", (json.dumps(current), id)
        )
        self.db.commit()

    def combat(self):
        raw = self._get_meta("combat")
        return json.loads(raw) if raw else None

    def set_combat(self, combat):
        if combat is None:
            self.db.execute("DELETE FROM meta WHERE key='combat'")
            self.db.commit()
        else:
            self._set_meta("combat", json.dumps(combat))

    def snapshot(self):
        return {
            "room_graph": self.room_graph(),
            "known_rooms": self.known_rooms(),
            "safe_room": self.safe_room(),
            "time": self.time_minutes(),
            "characters": self.characters(),
            "monsters": self.monsters(),
            "combat": self.combat(),
        }

    def start_turn(self, player_input):
        cur = self.db.execute(
            "INSERT INTO turns(player_input, status, created_at) VALUES(?,?,?)",
            (player_input, "running", time.time()),
        )
        self.db.commit()
        return cur.lastrowid

    def complete_turn(self, id, narration):
        self.db.execute(
            "UPDATE turns SET status='completed', narration=? WHERE id=?", (narration, id)
        )
        self.db.commit()

    def fail_turn(self, id, error):
        self.db.execute(
            "UPDATE turns SET status='failed', error=? WHERE id=?", (error, id)
        )
        self.db.commit()

    def history(self, limit=20):
        rows = self.db.execute(
            "SELECT player_input, narration FROM turns WHERE status='completed' ORDER BY id DESC LIMIT ?",
            (limit,),
        ).fetchall()
        return [
            {"player_input": r["player_input"], "narration": r["narration"]}
            for r in reversed(rows)
        ]

    def recover_stale_turns(self, max_age_seconds=300):
        cutoff = time.time() - max_age_seconds
        cur = self.db.execute(
            "UPDATE turns SET status='failed', error='stale turn released' "
            "WHERE status='running' AND created_at<?",
            (cutoff,),
        )
        self.db.commit()
        return cur.rowcount

    def _set_meta(self, key, value):
        self.db.execute(
            "INSERT INTO meta(key,value) VALUES(?,?) "
            "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
            (key, value),
        )
        self.db.commit()

    def _get_meta(self, key):
        row = self.db.execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
        return row["value"] if row else None
