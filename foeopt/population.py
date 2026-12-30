"""Direct population checks, independent of playstyle scores."""
from __future__ import annotations

from collections import Counter
from datetime import datetime, timezone
import hashlib
import json

from foeopt.catalog import Catalog, valid_population
from foeopt.great_buildings import is_great_building
from foeopt.model import Layout


def _monument(record: dict | None, entity: dict) -> int | None:
    if not record or record["level"] is None:
        return None
    effects = [e for e in record["effects"] if e["type"] == "population"]
    if record["partial"]:
        # Inspection can drop malformed rows or collapse duplicates. An
        # unrelated bonus is harmless only if we can identify its type.
        bonuses = entity.get("bonuses")
        if not isinstance(bonuses, list) or not bonuses:
            return None
        count = 0
        for bonus in bonuses:
            kind = bonus.get("type") if isinstance(bonus, dict) else None
            if not isinstance(kind, str) or not kind.strip():
                return None
            if kind.strip() == "population":
                count += 1
        if count != len(effects):
            return None
    if not effects:
        return 0
    effect = effects[0]
    value = effect["value"]
    if (len(effects) == 1 and effect["category"] == "passiveBonus"
            and effect["target"] in (None, "all") and effect["unit"] == "number"
            and not effect["multiplier"] and effect["amount"] is None and valid_population(value)):
        return value
    return None


def balance(rows):
    provided = required = 0
    unknown = []
    for key, n in rows:
        if n is None:
            unknown.append(key)
        elif n > 0:
            provided += n
        else:
            required -= n
    return dict(total=len(rows), provided=provided, required=required, unknown=unknown,
                free=None if unknown else provided - required)


def _era(data):
    current = data.get("currentEra")
    return current if isinstance(current, str) and current else None


def effective_era(cid: str, entity: dict, current: str | None, cat: Catalog):
    """The era whose values apply: some buildings follow the player's era."""
    return current if cat.upgrades_automatically(cid, current or "AllAge") else entity.get("era")


def placed(data: dict, layout: Layout, sources: dict, monuments: dict, cat: Catalog):
    """Match original instances once. Use only the app catalogue for effects."""
    current = _era(data)
    ids = Counter(str(b.entity_id) for b in layout.buildings)

    def effect(b, key):
        cid, fp = b.cityentity_id, b.footprint
        source = sources.get((key, cid, fp.x, fp.y))
        if ids[key] != 1 or not source or not source[1]:
            return None
        if is_great_building(cid, b.type):
            return _monument(monuments.get(key), source[1])
        if cat.size(cid) != (fp.width, fp.length):
            return None
        return cat.population(cid, effective_era(cid, source[1], current, cat))

    return [(str(b.entity_id), effect(b, str(b.entity_id))) for b in layout.buildings]


def _signature(rows):
    # The cache also checks the exact upload bytes. Invalidate confirmations
    # when the catalogue changes a placed building's signed effect.
    return hashlib.sha256(json.dumps(rows, separators=(",", ":")).encode()).hexdigest()


def editable(rows):
    counts = Counter(key for key, _ in rows)
    return [key for key, n in rows if n is None and counts[key] == 1]


def confirm(rows, free, effects):
    """Only fill missing placed values. A reported balance is never extra housing."""
    if (free is not None and not valid_population(free)) or not isinstance(effects, dict):
        raise ValueError("Invalid population input")
    if not effects and free is None:
        return None
    if not any(n is None for _, n in rows) or effects.keys() - set(editable(rows)):
        raise ValueError("Only missing population values can be entered")
    if not all(valid_population(n) for n in effects.values()):
        raise ValueError("Invalid population effect")
    check = balance([(key, effects.get(key, n)) for key, n in rows])
    if check["free"] is not None and free is not None and free != check["free"]:
        raise ValueError("Available population disagrees with the completed balance")
    return dict(free=free, effects=effects, signature=_signature(rows),
                confirmed_at=datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z"))


def corrected(rows, saved):
    if not saved or saved["signature"] != _signature(rows):
        return rows, None
    return [(key, saved["effects"].get(key, n)) for key, n in rows], saved


def starting_balance(rows, inputs):
    result = balance(rows)
    if inputs and inputs["free"] is not None:
        result["free"] = inputs["free"]
    return result


def preview(data: dict, placed, report: dict, cat: Catalog, *, inputs=None) -> dict:
    """Count cascading storage and each planned copy, even when it needs
    the optimizer to find a spot. Relinked instances stay on the map."""
    current = _era(data)
    placed, inputs = corrected(placed, inputs)
    before = starting_balance(placed, inputs)
    stored = {str(b["entity_id"]) for b in report["to_store"]}
    kept = [(key, n) for key, n in placed if key not in stored]
    changes = [(key, True, None if n is None else -n) for key, n in placed if key in stored]
    for b in report["added"]:
        cid = b["cityentity_id"]
        # Forge Hammer exports additions at the player's era.
        n = None
        if cid == "custom":
            # Size-only placeholders never inherit effects from the catalogue.
            n = b.get("custom_population")
        elif (not is_great_building(cid, cat.entity_type(cid))
              and cat.size(cid) == (b["width"], b["length"])):
            n = cat.population(cid, current)
        kept.append((str(b["entity_id"]), n))
        changes.append((str(b["entity_id"]), False, n))

    after = balance(kept)
    deltas = [n for _, _, n in changes]
    delta = None if None in deltas else sum(deltas)
    anchored = inputs is not None and inputs["free"] is not None
    if anchored:
        # Retained unknowns cancel out. A change to an unknown cannot be
        # priced from the starting balance, even if it removes the last gap.
        after["free"] = None if delta is None else before["free"] + delta
    complete = before["free"] is not None and after["free"] is not None
    # Even an unknown addition must not paper over a deficit in an otherwise
    # fully covered city. An incomplete starting city has no such baseline.
    needs_proof = (before["free"] is not None and after["free"] is None
                   and after["provided"] < after["required"])
    if anchored and delta is None:
        needs_proof = True
    order = None
    if complete and before["free"] >= 0 and after["free"] >= 0:
        # A cascade or relink can make individual moves inseparable. Do not
        # promise a sequence until those dependencies are resolved.
        linked = (report.get("cascades") or report.get("reattached") or report.get("relinked")
                  or any(b.get("chain_id") for b in report["added"]))
        if not linked:
            # Release workers first, then add housing before spending any of
            # that population. This is a population order, not a space check.
            order = [dict(store=store, id=key, delta=n)
                     for key, store, n in sorted(changes, key=lambda x: (x[2] < 0, not x[1])) if n]
    return dict(before=before, after=after, delta=delta,
                shortfall=None if after["free"] is None else max(0, -after["free"]),
                needs_proof=needs_proof, order=order)
