from __future__ import annotations


def _ability_value(defn: dict, key: str) -> str | None:
    for ability in defn.get("abilities", []):
        if isinstance(ability, dict) and key in ability:
            return ability[key]
    return None


def valid_population(n: object) -> bool:
    return type(n) is int and abs(n) <= 2**31 - 1


def valid_rooms(rooms) -> bool:
    return isinstance(rooms, list) and bool(rooms) and all(
        isinstance(room, dict) and room.keys() == {"role", "rarity"}
        and all(v is None or (isinstance(v, str) and v.strip()) for v in room.values())
        for room in rooms)


AUTO_UPGRADE = 4


class Catalog:
    def __init__(self, defs: dict[str, dict]):
        self._defs = defs
        self._search_terms = {}

    def _def(self, cityentity_id: str) -> dict:
        return self._defs.get(cityentity_id, {})

    def size(self, cityentity_id: str) -> tuple[int, int] | None:
        defn = self._def(cityentity_id)
        w, length = defn.get("width"), defn.get("length")
        if w and length:
            return (w, length)
        for comp in defn.get("components", {}).values():
            if not isinstance(comp, dict):
                continue
            placement = comp.get("placement")
            if isinstance(placement, dict):
                sz = placement.get("size")
                if isinstance(sz, dict) and sz.get("x") and sz.get("y"):
                    return (sz["x"], sz["y"])
        return None

    def street_requirement(self, cityentity_id: str) -> int:
        """The road level this entity requires, 0 if none. Older definitions
        declare it in `requirements.street_connection_level`, newer ones in a
        `components.<age>.streetConnectionRequirement` block."""
        defn = self._def(cityentity_id)
        lvl = (defn.get("requirements") or {}).get("street_connection_level")
        if lvl:
            return lvl
        for comp in (defn.get("components") or {}).values():
            req = comp.get("streetConnectionRequirement") if isinstance(comp, dict) else None
            if isinstance(req, dict):
                return req.get("requiredLevel") or 1
        return 0

    def required_level(self, cityentity_id: str) -> int:
        return self.street_requirement(cityentity_id) or 1

    # Streets carry their provided level in the same field.
    provided_level = required_level

    def upgrades_automatically(self, cityentity_id: str, era: str) -> bool:
        """The game moves this building to the player's era by itself. Same rule
        as the API's `upgrades_automatically` trait (website_resources.py): the
        era's components override AllAge's one by one, then flag 4 decides."""
        comps = self._def(cityentity_id).get("components") or {}
        merged = {**(comps.get("AllAge") or {}), **(comps.get(era) or {})}
        return bool(((merged.get("flags") or {}).get("flags") or 0) & AUTO_UPGRADE)

    def population(self, cid: str, era: str | None) -> int | None:
        """Resolve a signed effect for an already selected era and full ID."""
        values = self._def(cid).get("population_v1", {})
        if not isinstance(values, dict) or (era is not None and not isinstance(era, str)):
            return None
        n = values.get(era, values.get("AllAge"))
        return n if valid_population(n) else None

    def ally_rooms(self, cid: str, era: str | None) -> list[dict] | None:
        """Known capacity only. The catalogue cannot establish occupancy."""
        scopes = self._def(cid).get("ally_rooms_v1")
        if not isinstance(scopes, dict):
            return None
        common = scopes.get("AllAge")
        if common and len(scopes) > 1:
            # No verified stacking rule for overlapping room definitions.
            if not era or (era in scopes and scopes[era] != common):
                return None
        rooms = scopes.get(era, common)
        return rooms if valid_rooms(rooms) else None

    def set_id(self, cityentity_id: str) -> str | None:
        return _ability_value(self._def(cityentity_id), "setId")

    def _chain_block(self, cityentity_id: str) -> dict:
        """Newer definitions declare a chain in `components.<age>.chain`
        ({chainId, linkPositions}) instead of an ability."""
        for comp in (self._def(cityentity_id).get("components") or {}).values():
            block = comp.get("chain") if isinstance(comp, dict) else None
            if isinstance(block, dict):
                return block
        return {}

    def chain_id(self, cityentity_id: str) -> str | None:
        return (_ability_value(self._def(cityentity_id), "chainId")
                or self._chain_block(cityentity_id).get("chainId"))

    def link_positions(self, cityentity_id: str) -> tuple[tuple[int, int, int, int], ...]:
        """Chain linkPositions as inclusive (dx0, dy0, dx1, dy1) rectangles
        relative to the building's top-left; FoE omits zero coordinates."""
        rects = (_ability_value(self._def(cityentity_id), "linkPositions")
                 or self._chain_block(cityentity_id).get("linkPositions") or [])
        out = []
        for r in rects:
            tl, br = r.get("topLeftPoint") or {}, r.get("bottomRightPoint") or {}
            out.append((tl.get("x", 0), tl.get("y", 0), br.get("x", 0), br.get("y", 0)))
        return tuple(out)

    @property
    def known(self) -> bool:
        """True when catalog definitions were supplied (chains are detectable)."""
        return bool(self._defs)

    def name(self, cityentity_id: str, lang: str | None = None) -> str:
        """`names[lang]` when known, else the default `name`, else the id."""
        defn = self._def(cityentity_id)
        localized = (defn.get("names") or {}).get(lang) if lang else None
        return localized or defn.get("name", cityentity_id)

    def search_terms(self, lang: str | None = None):
        """Normalized ids and names for repeated incremental searches."""
        terms = self._search_terms.get(lang)
        if terms is None:
            terms = tuple((cid, cid.lower(), str(self.name(cid)).lower(),
                           str(self.name(cid, lang)).lower()) for cid in self._defs)
            self._search_terms[lang] = terms
        return terms

    def ids(self):
        return self._defs.keys()

    def entity_type(self, cityentity_id: str) -> str:
        return self._def(cityentity_id).get("type", "")

    def is_chain_head(self, cityentity_id: str) -> bool:
        """A chain's MAIN building (the piece patches link to), as opposed to
        a patch. Every main in the bundled catalog requires a road and no patch
        does, except upgraded mains whose definition lost the requirement
        (gentiana_windmill's CUP22A10 "Moulin des azalees", 5x4 like the other
        mains, patches 1x4). So: a chain member is a main when it needs a road
        or has the size of a road-needing member of its chain."""
        chain = self.chain_id(cityentity_id)
        if not chain:
            return False
        if self.street_requirement(cityentity_id) > 0:
            return True
        return self.size(cityentity_id) in self._head_sizes().get(chain, set())

    def _head_sizes(self) -> dict[str, set]:
        cached = getattr(self, "_head_sizes_cache", None)
        if cached is None:
            cached = {}
            for cid in self._defs:
                chain = self.chain_id(cid)
                if chain and self.street_requirement(cid) > 0:
                    cached.setdefault(chain, set()).add(self.size(cid))
            self._head_sizes_cache = cached
        return cached
