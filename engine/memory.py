"""Remembered classification corrections and rule files."""
import json
import re
from pathlib import Path

STORE = Path(__file__).resolve().parent.parent / "data" / "corrections.json"


def column_key(name):
    return re.sub(r"[^a-z0-9]", "", name.lower()) or name


def load_corrections():
    try:
        data = json.loads(STORE.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def save_corrections(data):
    STORE.parent.mkdir(exist_ok=True)
    STORE.write_text(json.dumps(data, indent=2), encoding="utf-8")


def dump_rules(rules, orders):
    return json.dumps({"version": 1, "rules": rules,
                       "date_order": {c: "day" if d else "month" for c, d in orders.items()}}, indent=2)


def parse_rules(raw, operators):
    """Return (rules, date orders); raise ValueError for anything that is not a rule file."""
    try:
        data = json.loads(raw.decode("utf-8-sig"))
        rules = [{k: str(r.get(k, "")) for k in ("column", "op", "a", "b")} for r in data["rules"]]
        orders = {str(c): v != "month" for c, v in data.get("date_order", {}).items()}
    except (KeyError, TypeError, AttributeError, UnicodeDecodeError) as e:
        raise ValueError("not a DATATRACE rules file") from e
    if any(r["op"] not in operators or not r["column"] for r in rules):
        raise ValueError("a rule has an unknown condition or no column")
    return rules, orders
