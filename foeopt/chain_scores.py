"""Resolve conditional bonuses on the original city, before removal edits."""
from foeopt.chains import linked_groups
from foeopt.loader import load_layout_from_dict


def _combined(stats, bonus):
    values = stats[-1]
    totals = dict(zip(values[::2], values[1::2]))
    for key, n in zip(bonus[::2], bonus[1::2]):
        totals[key] = totals.get(key, 0) + n
    return [*stats[:-1], [x for i in sorted(totals) for x in (i, totals[i])]]


def attach_chains(city, rows, chains):
    """Attach the head's instance ID to every member of a verified group.

    Never match on family alone. Reuse the solver's exact link rectangles,
    even for old saved cities without positions in their building summaries.
    """
    members = {str(b["entity_id"]): b for b in city["buildings"]
               if b.get("chain_id") or b["cityentity_id"] in chains}
    if not members:
        return
    meta = {sid: chains.get(b["cityentity_id"], {}) for sid, b in members.items()}
    links = {sid for sid, b in members.items()
             if meta[sid].get("role") == "link" or
             (not meta[sid] and not b.get("is_chain_head"))}

    def unrate(sid, reason):
        row = rows.get(sid, {})
        if "stats" in row:
            del row["stats"]
            row["reason"] = reason

    if not links and all(meta.values()):
        return
    groups = linked_groups(load_layout_from_dict(city["payload"]))
    for group in groups:
        ids = [str(b.entity_id) for b in group]
        # Legacy geometry sometimes classifies same-size links as heads.
        # Without explicit metadata a connected group cannot be scored safely.
        if not links.intersection(ids) and all(meta.get(sid) for sid in ids):
            continue
        heads = [sid for sid in ids if meta.get(sid, {}).get("role") == "head"]
        complete = (len(heads) == 1 and all(
            meta.get(sid, {}).get("id") == group[0].chain_id and "stats" in rows.get(sid, {})
            and (sid == heads[0] or rows[sid]["era"] in meta[sid].get("bonuses", {}))
            for sid in ids))
        for sid in ids:
            links.discard(sid)
            if not complete:
                unrate(sid, "chainUnknown")
                continue
            row = rows[sid]
            row["group"] = heads[0]
            if sid != heads[0]:
                row["stats"] = _combined(row["stats"], meta[sid]["bonuses"][row["era"]])
    for sid in links:
        unrate(sid, "chainLoose" if meta[sid] else "chainUnknown")
