import json
import re
import sqlite3
import time

from . import srd_data as srd2024


_MEMORY_STOPWORDS = {
    "about", "after", "again", "against", "are", "because", "been", "before",
    "being", "between", "could", "does", "doesn", "doesn't", "from", "have",
    "having", "into", "its", "just", "like", "more", "most", "not", "now",
    "only", "other", "our", "over", "own", "same", "some", "such", "than",
    "that", "the", "their", "them", "then", "there", "these", "they", "this",
    "those", "through", "under", "until", "very", "was", "were", "what", "when",
    "where", "which", "while", "who", "will", "with", "would", "you", "your",
}


def _memory_terms(text):
    return [
        term for term in re.findall(r"[a-z0-9]+", text.lower())
        if len(term) > 2 and term not in _MEMORY_STOPWORDS
    ]


def snapshot_diff(before, after):
    before = before or {}
    after = after or {}
    diff = {}
    for key in ("room_graph", "known_rooms", "safe_room", "time", "combat"):
        if before.get(key) != after.get(key):
            diff[key] = {"before": before.get(key), "after": after.get(key)}
    for collection in ("characters", "monsters"):
        old_rows = {row.get("id"): row for row in before.get(collection, [])}
        new_rows = {row.get("id"): row for row in after.get(collection, [])}
        changes = []
        for entity_id in sorted(set(old_rows) | set(new_rows)):
            old = old_rows.get(entity_id)
            new = new_rows.get(entity_id)
            if old == new:
                continue
            if old is None or new is None:
                changes.append({"id": entity_id, "before": old, "after": new})
                continue
            fields = {
                key: {"before": old.get(key), "after": new.get(key)}
                for key in sorted(set(old) | set(new))
                if old.get(key) != new.get(key)
            }
            if fields:
                changes.append({"id": entity_id, "fields": fields})
        if changes:
            diff[collection] = changes
    return diff


class GameState:
    def __init__(self, path=":memory:"):
        self.db = sqlite3.connect(path, check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.executescript(
            """
            CREATE TABLE IF NOT EXISTS characters(
                id TEXT PRIMARY KEY, name TEXT, hp INTEGER, max_hp INTEGER,
                ac INTEGER, room TEXT, inventory TEXT, alive INTEGER,
                conditions TEXT DEFAULT '[]', gold INTEGER DEFAULT 0,
                level INTEGER DEFAULT 1, abilities TEXT DEFAULT '{}',
                proficiencies TEXT DEFAULT '{}', currency TEXT DEFAULT '{}',
                class_name TEXT, background TEXT, species TEXT,
                experience INTEGER DEFAULT 0, speed INTEGER DEFAULT 30,
                equipped_weapon TEXT, equipped_armor TEXT,
                equipped_shield INTEGER DEFAULT 0,
                death_successes INTEGER DEFAULT 0, death_failures INTEGER DEFAULT 0,
                stable INTEGER DEFAULT 0
            );
            CREATE TABLE IF NOT EXISTS monsters(
                id TEXT PRIMARY KEY, name TEXT, hp INTEGER, max_hp INTEGER,
                ac INTEGER, room TEXT, alive INTEGER,
                conditions TEXT DEFAULT '[]'
            );
            CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY, value TEXT);
            CREATE TABLE IF NOT EXISTS turns(
                id INTEGER PRIMARY KEY AUTOINCREMENT, player_input TEXT,
                narration TEXT, status TEXT, error TEXT, created_at REAL,
                state_diff TEXT, pending_calls TEXT NOT NULL DEFAULT '[]',
                pending_dice_purpose TEXT, resume_pending INTEGER NOT NULL DEFAULT 0
            );
            CREATE TABLE IF NOT EXISTS world_memory(
                id INTEGER PRIMARY KEY AUTOINCREMENT, subject TEXT NOT NULL,
                kind TEXT NOT NULL DEFAULT 'fact', fact TEXT NOT NULL,
                disposition INTEGER DEFAULT 0, tags TEXT DEFAULT '[]',
                created_at REAL
            );
            CREATE TABLE IF NOT EXISTS events(
                id INTEGER PRIMARY KEY AUTOINCREMENT, turn_id INTEGER,
                action_id TEXT NOT NULL, event_type TEXT NOT NULL,
                payload TEXT NOT NULL, state_diff TEXT, created_at REAL
            );
            CREATE TABLE IF NOT EXISTS roll_requests(
                id TEXT PRIMARY KEY, turn_id INTEGER, participant_id TEXT NOT NULL,
                purpose TEXT NOT NULL, mode TEXT, dice_values TEXT NOT NULL,
                advantage INTEGER NOT NULL DEFAULT 0,
                status TEXT NOT NULL DEFAULT 'pending', created_at REAL,
                resolved_at REAL, action_id TEXT, result TEXT
            );
            CREATE TABLE IF NOT EXISTS knowledge_records(
                id INTEGER PRIMARY KEY AUTOINCREMENT, subject TEXT NOT NULL,
                fact TEXT NOT NULL, source TEXT NOT NULL,
                confidence REAL NOT NULL, visibility TEXT NOT NULL,
                scope TEXT NOT NULL, pc_id TEXT, npc_id TEXT,
                valid_turn INTEGER, created_at REAL
            );
            CREATE TABLE IF NOT EXISTS usage_records(
                id INTEGER PRIMARY KEY AUTOINCREMENT, turn_id INTEGER,
                model TEXT NOT NULL, calls INTEGER NOT NULL,
                prompt_tokens INTEGER NOT NULL DEFAULT 0,
                completion_tokens INTEGER NOT NULL DEFAULT 0,
                cost_cp INTEGER NOT NULL DEFAULT 0, created_at REAL
            );
            CREATE INDEX IF NOT EXISTS events_turn_idx ON events(turn_id);
            CREATE INDEX IF NOT EXISTS roll_requests_status_idx ON roll_requests(status);
            CREATE INDEX IF NOT EXISTS knowledge_pc_idx ON knowledge_records(pc_id);
            CREATE INDEX IF NOT EXISTS usage_turn_idx ON usage_records(turn_id);
            """
        )
        for table in ("characters", "monsters"):
            cols = [r["name"] for r in self.db.execute(f"PRAGMA table_info({table})")]
            if "conditions" not in cols:
                self.db.execute(f"ALTER TABLE {table} ADD COLUMN conditions TEXT DEFAULT '[]'")
        cols = [r["name"] for r in self.db.execute("PRAGMA table_info(characters)")]
        additions = {
            "gold": "INTEGER DEFAULT 0",
            "level": "INTEGER DEFAULT 1",
            "abilities": "TEXT DEFAULT '{}'",
            "proficiencies": "TEXT DEFAULT '{}'",
            "currency": "TEXT DEFAULT '{}'",
            "class_name": "TEXT",
            "background": "TEXT",
            "species": "TEXT",
            "experience": "INTEGER DEFAULT 0",
            "speed": "INTEGER DEFAULT 30",
            "equipped_weapon": "TEXT",
            "equipped_armor": "TEXT",
            "equipped_shield": "INTEGER DEFAULT 0",
            "death_successes": "INTEGER DEFAULT 0",
            "death_failures": "INTEGER DEFAULT 0",
            "stable": "INTEGER DEFAULT 0",
        }
        for name, definition in additions.items():
            if name not in cols:
                self.db.execute(f"ALTER TABLE characters ADD COLUMN {name} {definition}")
        table_additions = {
            "turns": {
                "state_diff": "TEXT",
                "pending_calls": "TEXT NOT NULL DEFAULT '[]'",
                "pending_dice_purpose": "TEXT",
                "resume_pending": "INTEGER NOT NULL DEFAULT 0",
            },
            "events": {"state_diff": "TEXT"},
            "roll_requests": {"action_id": "TEXT", "result": "TEXT"},
        }
        for table, columns in table_additions.items():
            existing = [r["name"] for r in self.db.execute(f"PRAGMA table_info({table})")]
            for name, definition in columns.items():
                if name not in existing:
                    self.db.execute(f"ALTER TABLE {table} ADD COLUMN {name} {definition}")
        self.db.execute(
            "INSERT OR IGNORE INTO meta(key,value) VALUES('contract_schema_version','2')"
        )
        self.db.execute(
            "UPDATE meta SET value='2' WHERE key='contract_schema_version' AND value<'2'"
        )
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
        if isinstance(amount, bool) or not isinstance(amount, int):
            raise ValueError("gold amount must be an integer")
        self.add_currency(id, gp=amount)

    def set_currency(self, id, currency):
        character = self.character(id)
        if not character:
            raise ValueError("unknown character")
        normalized = srd2024.normalize_currency(currency)
        canonical = srd2024.currency_from_cp(srd2024.currency_to_cp(normalized))
        self._update("characters", id, {
            "currency": json.dumps(canonical), "gold": canonical["gp"],
        })
        return canonical

    def add_currency(self, id, **amounts):
        character = self.character(id)
        if not character:
            raise ValueError("unknown character")
        unknown = set(amounts) - set(srd2024.normalize_currency())
        if unknown:
            raise ValueError("unknown currency")
        current = srd2024.currency_to_cp(character["currency"])
        delta = 0
        values = srd2024.core()["coins"]
        for coin, amount in amounts.items():
            if isinstance(amount, bool) or not isinstance(amount, int):
                raise ValueError("currency amounts must be integers")
            delta += amount * values[coin]
        if current + delta < 0:
            raise ValueError("currency cannot be negative")
        return self.set_currency(id, srd2024.currency_from_cp(current + delta))

    def currency_cp(self, id):
        character = self.character(id)
        if not character:
            raise ValueError("unknown character")
        return srd2024.currency_to_cp(character["currency"])

    def remember(self, subject, fact, kind="fact", disposition=0, tags=None):
        if not isinstance(subject, str) or not subject.strip():
            raise ValueError("subject must be a non-empty string")
        if not isinstance(fact, str) or not fact.strip():
            raise ValueError("fact must be a non-empty string")
        if not isinstance(kind, str) or not kind.strip():
            raise ValueError("kind must be a non-empty string")
        if isinstance(disposition, bool) or not isinstance(disposition, int):
            raise ValueError("disposition must be an integer")
        if tags is None:
            tags = []
        if not isinstance(tags, list) or not all(isinstance(tag, str) for tag in tags):
            raise ValueError("tags must be a list of strings")
        cur = self.db.execute(
            "INSERT INTO world_memory(subject,kind,fact,disposition,tags,created_at) "
            "VALUES(?,?,?,?,?,?)",
            (subject.strip(), kind.strip(), fact.strip(), disposition, json.dumps(tags), time.time()),
        )
        self.db.commit()
        row = self.db.execute("SELECT * FROM world_memory WHERE id=?", (cur.lastrowid,)).fetchone()
        return self._memory_record(row)

    def _memory_record(self, row):
        return {
            "id": row["id"], "subject": row["subject"], "kind": row["kind"],
            "fact": row["fact"], "disposition": row["disposition"] or 0,
            "tags": json.loads(row["tags"] or "[]"), "created_at": row["created_at"],
        }

    def world_memory(self, subject=None, query=None, limit=50):
        if isinstance(limit, bool) or not isinstance(limit, int) or limit < 1:
            raise ValueError("limit must be a positive integer")
        clauses = []
        params = []
        if subject is not None:
            if not isinstance(subject, str):
                raise ValueError("subject must be a string")
            clauses.append("LOWER(subject)=LOWER(?)")
            params.append(subject)
        if query is not None:
            if not isinstance(query, str):
                raise ValueError("query must be a string")
            terms = _memory_terms(query)
            if terms:
                term_clauses = []
                for term in terms:
                    pattern = f"%{term}%"
                    term_clauses.append(
                        "(LOWER(subject) LIKE ? OR LOWER(fact) LIKE ? "
                        "OR LOWER(kind) LIKE ? OR LOWER(tags) LIKE ?)"
                    )
                    params.extend([pattern, pattern, pattern, pattern])
                clauses.append("(" + " OR ".join(term_clauses) + ")")
        sql = "SELECT * FROM world_memory"
        if clauses:
            sql += " WHERE " + " AND ".join(clauses)
        sql += " ORDER BY id DESC LIMIT ?"
        params.append(limit)
        rows = self.db.execute(sql, params).fetchall()
        return [self._memory_record(row) for row in rows]

    def world_memory_context(self, text, limit=8):
        if not isinstance(text, str):
            text = str(text)
        terms = _memory_terms(text)
        if not terms:
            return self.world_memory(limit=limit)
        records = self.world_memory(query=text, limit=100)
        lowered = text.lower()
        scored = []
        for record in records:
            subject = record["subject"].lower()
            haystack = " ".join([
                subject, record["fact"].lower(), record["kind"].lower(),
                " ".join(record["tags"]).lower(),
            ])
            score = sum(2 for term in terms if term in haystack)
            if subject and subject in lowered:
                score += 5
            if score:
                scored.append((score, record["id"], record))
        scored.sort(key=lambda item: (item[0], item[1]), reverse=True)
        return [item[2] for item in scored[:limit]]

    def llm_snapshot(self, player_input=""):
        snapshot = self.snapshot(include_world_memory=False)
        snapshot["world_memory"] = self.world_memory_context(player_input)
        return snapshot

    def set_rooms(self, rooms, safe_room):
        self._set_meta("rooms", json.dumps(rooms))
        self._set_meta("safe_room", safe_room)

    def rooms(self):
        return json.loads(self._get_meta("rooms") or "[]")

    def safe_room(self):
        return self._get_meta("safe_room")

    def create_character(
        self, id, name, hp, ac, room, inventory=None, *, gold=0, level=1,
        abilities=None, proficiencies=None, currency=None, class_name=None,
        background=None, species=None, experience=0, speed=30,
        equipped_weapon=None, equipped_armor=None, equipped_shield=False,
        death_successes=0, death_failures=0, stable=False,
    ):
        if currency is None:
            currency = {"gp": gold}
        currency = srd2024.currency_from_cp(srd2024.currency_to_cp(currency))
        abilities = abilities or {}
        if not isinstance(abilities, dict):
            raise ValueError("abilities must be an object")
        abilities = {name: int(score) for name, score in abilities.items()}
        proficiencies = proficiencies or {}
        if not isinstance(proficiencies, dict):
            raise ValueError("proficiencies must be an object")
        proficiencies = {
            key: list(value) if isinstance(value, (list, tuple, set)) else value
            for key, value in proficiencies.items()
        }
        values = {
            "id": id, "name": name, "hp": hp, "max_hp": hp, "ac": ac,
            "room": room, "inventory": json.dumps(inventory or []), "alive": 1,
            "conditions": "[]", "gold": currency["gp"], "level": int(level),
            "abilities": json.dumps(abilities), "proficiencies": json.dumps(proficiencies),
            "currency": json.dumps(currency), "class_name": class_name,
            "background": background, "species": species, "experience": int(experience),
            "speed": int(speed), "equipped_weapon": equipped_weapon,
            "equipped_armor": equipped_armor, "equipped_shield": int(bool(equipped_shield)),
            "death_successes": int(death_successes), "death_failures": int(death_failures),
            "stable": int(bool(stable)),
        }
        columns = ",".join(values)
        placeholders = ",".join("?" for _ in values)
        self.db.execute(
            f"INSERT INTO characters({columns}) VALUES({placeholders})",
            tuple(values.values()),
        )
        self.db.commit()

    def add_item(self, id, item, quantity=1):
        if not isinstance(item, str) or not item.strip():
            raise ValueError("item must be a non-empty string")
        if isinstance(quantity, bool) or not isinstance(quantity, int) or quantity < 1:
            raise ValueError("quantity must be a positive integer")
        character = self.character(id)
        if not character:
            raise ValueError("unknown character")
        self.set_inventory(id, character["inventory"] + [item] * quantity)

    def remove_item(self, id, item, quantity=1):
        if isinstance(quantity, bool) or not isinstance(quantity, int) or quantity < 1:
            raise ValueError("quantity must be a positive integer")
        character = self.character(id)
        if not character or character["inventory"].count(item) < quantity:
            return False
        remaining = list(character["inventory"])
        for _ in range(quantity):
            remaining.remove(item)
        self.set_inventory(id, remaining)
        return True

    def item_count(self, id, item):
        character = self.character(id)
        return character["inventory"].count(item) if character else 0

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
        if "currency" in fields:
            currency = srd2024.currency_from_cp(srd2024.currency_to_cp(fields["currency"]))
            fields["currency"] = json.dumps(currency)
            fields["gold"] = currency["gp"]
        for key in ("abilities", "proficiencies"):
            if key in fields and not isinstance(fields[key], str):
                fields[key] = json.dumps(fields[key])
        for key in ("equipped_shield", "stable"):
            if key in fields:
                fields[key] = int(bool(fields[key]))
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
        abilities = {name: 10 for name in srd2024.ability_names()}
        stored_abilities = json.loads(row["abilities"] or "{}")
        if isinstance(stored_abilities, dict):
            abilities.update(stored_abilities)
        proficiencies = {
            "skills": [], "saves": [], "tools": [], "weapons": [], "armor": [],
        }
        stored_proficiencies = json.loads(row["proficiencies"] or "{}")
        if isinstance(stored_proficiencies, dict):
            for key in proficiencies:
                value = stored_proficiencies.get(key, [])
                if isinstance(value, (list, tuple, set)):
                    proficiencies[key] = list(value)
        currency = json.loads(row["currency"] or "{}")
        if not currency:
            currency = {"gp": row["gold"] or 0}
        currency = srd2024.normalize_currency(currency)
        return {
            "id": row["id"], "name": row["name"], "hp": row["hp"],
            "max_hp": row["max_hp"], "ac": row["ac"], "room": row["room"],
            "inventory": json.loads(row["inventory"] or "[]"), "alive": bool(row["alive"]),
            "conditions": json.loads(row["conditions"] or "[]"), "gold": row["gold"] or 0,
            "level": row["level"] or 1, "abilities": abilities,
            "proficiencies": proficiencies, "currency": currency,
            "class_name": row["class_name"], "background": row["background"],
            "species": row["species"], "experience": row["experience"] or 0,
            "speed": row["speed"] or 30, "equipped_weapon": row["equipped_weapon"],
            "equipped_armor": row["equipped_armor"],
            "equipped_shield": bool(row["equipped_shield"]),
            "death_successes": row["death_successes"] or 0,
            "death_failures": row["death_failures"] or 0,
            "stable": bool(row["stable"]),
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

    def snapshot(self, include_world_memory=True):
        snapshot = {
            "room_graph": self.room_graph(),
            "known_rooms": self.known_rooms(),
            "safe_room": self.safe_room(),
            "time": self.time_minutes(),
            "characters": self.characters(),
            "monsters": [monster for monster in self.monsters() if monster["alive"]],
            "combat": self.combat(),
        }
        if include_world_memory:
            snapshot["world_memory"] = self.world_memory(limit=8)
        return snapshot

    def start_turn(
        self, player_input, pending_calls=None, pending_dice_purpose=None,
        resume_pending=False, state_diff=None,
    ):
        cur = self.db.execute(
            "INSERT INTO turns(player_input,status,created_at,state_diff,pending_calls,"
            "pending_dice_purpose,resume_pending) VALUES(?,?,?,?,?,?,?)",
            (
                player_input, "running", time.time(),
                json.dumps(state_diff, sort_keys=True) if state_diff is not None else None,
                json.dumps(pending_calls or []), pending_dice_purpose, int(bool(resume_pending)),
            ),
        )
        self.db.commit()
        return cur.lastrowid

    def turn(self, id):
        row = self.db.execute("SELECT * FROM turns WHERE id=?", (id,)).fetchone()
        if row is None:
            return None
        result = dict(row)
        for key in ("state_diff", "pending_calls"):
            if result.get(key):
                result[key] = json.loads(result[key])
        return result

    def update_turn_progress(
        self, id, pending_calls=None, pending_dice_purpose=None, resume_pending=None,
        state_diff=None,
    ):
        fields = {}
        if pending_calls is not None:
            fields["pending_calls"] = json.dumps(pending_calls)
        if pending_dice_purpose is not None:
            fields["pending_dice_purpose"] = pending_dice_purpose
        if resume_pending is not None:
            fields["resume_pending"] = int(bool(resume_pending))
        if state_diff is not None:
            fields["state_diff"] = json.dumps(state_diff, sort_keys=True)
        if fields:
            sets = ",".join(f"{key}=?" for key in fields)
            self.db.execute(
                f"UPDATE turns SET {sets} WHERE id=?", (*fields.values(), id)
            )
            self.db.commit()

    def complete_turn(self, id, narration, state_diff=None):
        self.db.execute(
            "UPDATE turns SET status='completed',narration=?,state_diff=?,pending_calls='[]',"
            "pending_dice_purpose=NULL,resume_pending=0 WHERE id=?",
            (narration, json.dumps(state_diff, sort_keys=True) if state_diff is not None else None, id),
        )
        self.db.commit()

    def pause_turn(self, id, narration, pending_calls, pending_dice_purpose, state_diff=None):
        self.db.execute(
            "UPDATE turns SET status='awaiting_dice',narration=?,state_diff=?,pending_calls=?,"
            "pending_dice_purpose=?,resume_pending=0 WHERE id=?",
            (
                narration, json.dumps(state_diff, sort_keys=True) if state_diff is not None else None,
                json.dumps(pending_calls), pending_dice_purpose, id,
            ),
        )
        self.db.commit()

    def resume_turn(self, id):
        self.db.execute("UPDATE turns SET status='resumed' WHERE id=? AND status='awaiting_dice'", (id,))
        self.db.commit()

    def cancel_turn(self, id):
        self.db.execute(
            "UPDATE turns SET status='cancelled',pending_calls='[]',pending_dice_purpose=NULL,"
            "resume_pending=0 WHERE id=?", (id,),
        )
        self.db.execute("UPDATE roll_requests SET status='cancelled',resolved_at=? WHERE turn_id=? AND status='pending'", (time.time(), id))
        self.db.commit()

    def latest_pending_turn(self):
        row = self.db.execute(
            "SELECT id FROM turns WHERE status='awaiting_dice' ORDER BY id DESC LIMIT 1"
        ).fetchone()
        return self.turn(row["id"]) if row else None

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

    def contract_version(self):
        return int(self._get_meta("contract_schema_version") or 2)

    def record_event(self, turn_id, action_id, event_type, payload, state_diff=None):
        if not isinstance(action_id, str) or not action_id.strip():
            raise ValueError("action_id must be a non-empty string")
        if not isinstance(event_type, str) or not event_type.strip():
            raise ValueError("event_type must be a non-empty string")
        cur = self.db.execute(
            "INSERT INTO events(turn_id,action_id,event_type,payload,state_diff,created_at) "
            "VALUES(?,?,?,?,?,?)",
            (
                turn_id, action_id, event_type, json.dumps(payload, sort_keys=True),
                json.dumps(state_diff, sort_keys=True) if state_diff is not None else None,
                time.time(),
            ),
        )
        self.db.commit()
        return cur.lastrowid

    def event_by_action_id(self, action_id):
        row = self.db.execute(
            "SELECT * FROM events WHERE action_id=? ORDER BY id DESC LIMIT 1", (action_id,)
        ).fetchone()
        if row is None:
            return None
        item = dict(row)
        item["payload"] = json.loads(item["payload"])
        item["state_diff"] = json.loads(item["state_diff"]) if item.get("state_diff") else None
        return item

    def events(self, turn_id=None):
        if turn_id is None:
            rows = self.db.execute("SELECT * FROM events ORDER BY id").fetchall()
        else:
            rows = self.db.execute(
                "SELECT * FROM events WHERE turn_id=? ORDER BY id", (turn_id,)
            ).fetchall()
        result = []
        for row in rows:
            item = dict(row)
            item["payload"] = json.loads(item["payload"])
            item["state_diff"] = json.loads(item["state_diff"]) if item.get("state_diff") else None
            result.append(item)
        return result

    def record_roll_request(
        self, id, turn_id, participant_id, purpose, values, mode=None, advantage=0,
        action_id=None, result=None,
    ):
        if not isinstance(id, str) or not id.strip():
            raise ValueError("roll request id must be a non-empty string")
        if not isinstance(participant_id, str) or not participant_id.strip():
            raise ValueError("participant_id must be a non-empty string")
        if not isinstance(purpose, str) or not purpose.strip():
            raise ValueError("purpose must be a non-empty string")
        if mode not in (None, "face", "total"):
            raise ValueError("mode must be face, total, or None")
        if isinstance(advantage, bool) or not isinstance(advantage, int) or advantage not in (-1, 0, 1):
            raise ValueError("advantage must be -1, 0, or 1")
        if not isinstance(values, list) or any(
            isinstance(value, bool) or not isinstance(value, int) for value in values
        ):
            raise ValueError("values must be a list of integers")
        self.db.execute(
            "INSERT INTO roll_requests(id,turn_id,participant_id,purpose,mode,dice_values,advantage,"
            "created_at,action_id,result) VALUES(?,?,?,?,?,?,?,?,?,?)",
            (
                id, turn_id, participant_id, purpose, mode, json.dumps(values), advantage,
                time.time(), action_id, json.dumps(result, sort_keys=True) if result is not None else None,
            ),
        )
        self.db.commit()
        return id

    def roll_request(self, id):
        row = self.db.execute("SELECT * FROM roll_requests WHERE id=?", (id,)).fetchone()
        if row is None:
            return None
        result = dict(row)
        result["values"] = json.loads(result.pop("dice_values"))
        result["result"] = json.loads(result["result"]) if result.get("result") else None
        return result

    def pending_roll_requests(self, participant_id=None):
        if participant_id is None:
            rows = self.db.execute(
                "SELECT id FROM roll_requests WHERE status='pending' ORDER BY created_at,id"
            ).fetchall()
        else:
            rows = self.db.execute(
                "SELECT id FROM roll_requests WHERE status='pending' AND participant_id=? ORDER BY created_at,id",
                (participant_id,),
            ).fetchall()
        return [self.roll_request(row["id"]) for row in rows]

    def resolve_roll_request(
        self, id, status="resolved", values=None, mode=None, advantage=None, result=None
    ):
        if status not in ("pending", "resolved", "failed", "cancelled"):
            raise ValueError("invalid roll request status")
        if values is not None and (
            not isinstance(values, list)
            or any(isinstance(value, bool) or not isinstance(value, int) for value in values)
        ):
            raise ValueError("values must be a list of integers")
        if mode is not None and mode not in ("face", "total"):
            raise ValueError("mode must be face, total, or None")
        if advantage is not None and (
            isinstance(advantage, bool) or not isinstance(advantage, int) or advantage not in (-1, 0, 1)
        ):
            raise ValueError("advantage must be -1, 0, or 1")
        resolved_at = None if status == "pending" else time.time()
        fields = {"status": status, "resolved_at": resolved_at}
        if values is not None:
            fields["dice_values"] = json.dumps(values)
        if mode is not None:
            fields["mode"] = mode
        if advantage is not None:
            fields["advantage"] = advantage
        if result is not None:
            fields["result"] = json.dumps(result, sort_keys=True)
        sets = ",".join(f"{key}=?" for key in fields)
        self.db.execute(f"UPDATE roll_requests SET {sets} WHERE id=?", (*fields.values(), id))
        self.db.commit()
        return self.roll_request(id)

    def record_knowledge(
        self, subject, fact, source, confidence, visibility, scope,
        pc_id=None, npc_id=None, valid_turn=None,
    ):
        for value, label in ((subject, "subject"), (fact, "fact"), (source, "source")):
            if not isinstance(value, str) or not value.strip():
                raise ValueError(f"{label} must be a non-empty string")
        if isinstance(confidence, bool) or not isinstance(confidence, (int, float)) or not 0 <= confidence <= 1:
            raise ValueError("confidence must be between 0 and 1")
        if visibility not in ("dm", "public", "pc", "npc"):
            raise ValueError("invalid knowledge visibility")
        if scope not in ("dm_truth", "public", "pc", "npc"):
            raise ValueError("invalid knowledge scope")
        self.db.execute(
            "INSERT INTO knowledge_records(subject,fact,source,confidence,visibility,scope,pc_id,npc_id,valid_turn,created_at) "
            "VALUES(?,?,?,?,?,?,?,?,?,?)",
            (subject, fact, source, confidence, visibility, scope, pc_id, npc_id, valid_turn, time.time()),
        )
        self.db.commit()

    def knowledge_records(self, pc_id=None, visibility=None, scope=None, subject=None):
        clauses = []
        params = []
        for column, value in (("pc_id", pc_id), ("visibility", visibility), ("scope", scope), ("subject", subject)):
            if value is not None:
                clauses.append(f"{column}=?")
                params.append(value)
        query = "SELECT * FROM knowledge_records"
        if clauses:
            query += " WHERE " + " AND ".join(clauses)
        query += " ORDER BY id"
        return [dict(row) for row in self.db.execute(query, params).fetchall()]

    def record_usage(
        self, turn_id, model, calls, prompt_tokens=0, completion_tokens=0, cost_cp=0
    ):
        if not isinstance(model, str) or not model.strip():
            raise ValueError("model must be a non-empty string")
        for value, label in ((calls, "calls"), (prompt_tokens, "prompt_tokens"), (completion_tokens, "completion_tokens"), (cost_cp, "cost_cp")):
            if isinstance(value, bool) or not isinstance(value, int) or value < 0:
                raise ValueError(f"{label} must be a non-negative integer")
        self.db.execute(
            "INSERT INTO usage_records(turn_id,model,calls,prompt_tokens,completion_tokens,cost_cp,created_at) "
            "VALUES(?,?,?,?,?,?,?)",
            (turn_id, model, calls, prompt_tokens, completion_tokens, cost_cp, time.time()),
        )
        self.db.commit()

    def usage_totals(self, turn_id=None):
        if turn_id is None:
            row = self.db.execute(
                "SELECT COALESCE(SUM(calls),0) AS calls,COALESCE(SUM(prompt_tokens),0) AS prompt_tokens,"
                "COALESCE(SUM(completion_tokens),0) AS completion_tokens,COALESCE(SUM(cost_cp),0) AS cost_cp "
                "FROM usage_records"
            ).fetchone()
        else:
            row = self.db.execute(
                "SELECT COALESCE(SUM(calls),0) AS calls,COALESCE(SUM(prompt_tokens),0) AS prompt_tokens,"
                "COALESCE(SUM(completion_tokens),0) AS completion_tokens,COALESCE(SUM(cost_cp),0) AS cost_cp "
                "FROM usage_records WHERE turn_id=?", (turn_id,)
            ).fetchone()
        return dict(row)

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
