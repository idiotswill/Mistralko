import re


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


PURPOSE_PATTERN = r"attack|damage|initiative|death(?:\s+save|_save)?|check|save"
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
    patterns = [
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
