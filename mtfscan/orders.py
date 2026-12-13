"""What to change in the broker today: compare today's zone plan with the last message's plan.

The daily digest otherwise repeats the whole plan, and the user has to match every line against the orders
already sitting in Dhan. This turns it into a short to-do list: NEW (place), MODIFY (edit), SAME (leave),
CANCEL (was planned, not any more). State is a small JSON file next to the journal (cached by the workflow).
"""
import json
import os

FIELDS = ("entry", "stop_loss", "target", "shares")


def _key(t):
    return str(t).replace(".NS", "")


def _slim(x):
    return {"ticker": _key(x["ticker"]), "entry": float(x["entry"]), "stop_loss": float(x["stop_loss"]),
            "target": float(x["target"]), "shares": int(x["shares"]),
            "t1": float(x["t1"]) if x.get("t1") else None, "t1_qty": int(x["t1_qty"]) if x.get("t1_qty") else None}


def load_last(journal_dir):
    p = os.path.join(journal_dir, "last_plan.json")
    try:
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None                                        # first run / unreadable -> everything is NEW


def save_last(journal_dir, positions):
    os.makedirs(journal_dir, exist_ok=True)
    p = os.path.join(journal_dir, "last_plan.json")
    tmp = p + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump([_slim(x) for x in positions], f)
    os.replace(tmp, p)


def diff(prev, positions, held=(), tol_pct=0.1):
    """prev: list from load_last (or None). held: tickers already bought (journal OPEN) - their old orders
    filled, so they are not 'cancel'. Returns list of {action, ticker, now, before, changes}."""
    prev = {x["ticker"]: x for x in (prev or [])}
    held = {_key(t) for t in held}
    out, seen = [], set()
    for x in positions:
        now = _slim(x)
        t = now["ticker"]
        seen.add(t)
        b = prev.get(t)
        if b is None:
            out.append({"action": "NEW", "ticker": t, "now": now, "before": None, "changes": []})
            continue
        ch = []
        for k in FIELDS:
            old, new = b.get(k), now[k]
            if k == "shares":
                if old != new:
                    ch.append((k, old, new))
            elif old is None or abs(new - old) > abs(old) * tol_pct / 100:
                ch.append((k, old, new))
        out.append({"action": "MODIFY" if ch else "SAME", "ticker": t, "now": now, "before": b, "changes": ch})
    for t, b in prev.items():
        if t not in seen and t not in held:
            out.append({"action": "CANCEL", "ticker": t, "now": None, "before": b, "changes": []})
    order = {"NEW": 0, "MODIFY": 1, "CANCEL": 2, "SAME": 3}
    return sorted(out, key=lambda d: order[d["action"]])
