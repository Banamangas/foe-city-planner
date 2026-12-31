from __future__ import annotations

from collections import OrderedDict
import glob
import heapq
import hashlib
import json
import os
import tempfile
import threading
import time
import uuid
from typing import NamedTuple

from flask import Flask, abort, Response, jsonify, request, send_from_directory

from foeopt import efficiency, great_buildings, population, production
from foeopt.production_scores import score_production
from foeopt.army import CASTLE_COMBAT, army
from foeopt.expansions import expansions
import foeopt.loader as loader
import foeopt.machine as machine
from foeopt.catalog_store import start_background_check
from foeopt.catalog import Catalog
from foeopt.chains import linked_groups
from foeopt.editing import MAX_ADD_COUNT, UNPLACEABLE_TYPES, EditError, apply_edits, loose_chain_pieces
from foeopt.export_v3 import ExportError, can_export, to_v3
from foeopt.planned import PlanError, check_plan, differs, is_plan, use_plan
from foeopt.legality import MILITARY_POLICIES, check as check_legality
from foeopt.loader import (UnknownBuildings, city_catalog_defs, count_city_buildings, is_v3,
                           load_layout_from_dict, load_layout)
from foeopt.report import road_estimate
from foeopt.stats import city_stats
from foeopt.viz import layout_to_view
from webapp.about import about
from webapp.pictures import Pictures
from webapp.settings import Settings
from webapp.cache import CityCache
from webapp.collector import layout_from_dict
from foeopt.bounds import screen_city
from webapp.params import (
    BEST_PRESET, GROUP_HELP, GROUP_LABELS, GROUP_ORDER, OPTION_SPECS, SMOKE_PRESET, OptionError,
    parse_options,
)
from webapp.runner import JobBusy, JobManager

_DIST = os.path.join(os.path.dirname(__file__), "dist")


class _CityEffects(NamedTuple):
    city_id: str
    revision: str
    bundle: dict
    effects: list[tuple[str, int | None]]
    monuments: dict


def _city_effects(data, layout, catalog, sources=None):
    sources = loader.index_sources(data) if sources is None else sources
    monuments = great_buildings.placed(sources, layout)
    return monuments, population.placed(data, layout, sources, monuments, catalog)


def _copy_identity(data, layout, sources, catalog, bundled) -> dict[int, dict]:
    """What tells copies of one building apart in a bulk removal: the effective
    era, and the main building a chain piece hangs on (None when unknown)."""
    current = data.get("currentEra")
    current = current if isinstance(current, str) and current else None
    out = {}
    for b in layout.buildings:
        source = sources.get((str(b.entity_id), b.cityentity_id, b.footprint.x, b.footprint.y))
        era = (population.effective_era(b.cityentity_id, source[1], current, bundled)
               if source and source[1] else None)
        duplicate = b.entity_id in out
        row = {"era": era if isinstance(era, str) else None, "chain_main": None}
        out[b.entity_id] = row
        if source and source[1] and not duplicate:
            rooms = bundled.ally_rooms(b.cityentity_id, row["era"])
            if rooms and bundled.size(b.cityentity_id) == (b.footprint.width, b.footprint.length):
                row["ally_rooms"] = rooms
    for group in linked_groups(layout):
        heads = [b.entity_id for b in group if catalog.is_chain_head(b.cityentity_id)]
        if len(heads) == 1:
            for b in group:
                out[b.entity_id]["chain_main"] = heads[0]
    return out


def _city_hash(payload: bytes) -> str:
    return hashlib.sha256(payload).hexdigest()[:16]


def _v3_slim(data: dict) -> dict:
    """What the upload worker cached of a v3 file before plan X (its old
    stripV3, same key order): the part the optimizer reads. cityData keys go in
    JavaScript's order (integer-like keys ascending, then the rest as given),
    which is the order every browser upload arrived in, whatever the file's."""
    src = data.get("cityData") or {}
    ints = sorted((k for k in src if k.isdigit() and (k == "0" or k[0] != "0")), key=int)
    int_set = set(ints)
    keys = ints + [k for k in src if k not in int_set]
    city = {}
    for key in keys:
        e = src[key]
        out = {"id": e.get("id"), "cityentity_id": e.get("cityentity_id"), "type": e.get("type")}
        for c in ("x", "y"):
            if c in e:
                out[c] = e[c]
        city[key] = out
    slim = {"version": data.get("version"), "cityData": city, "mapData": data.get("mapData") or []}
    if "helper_data" in data:
        slim["helper_data"] = data["helper_data"]
    return slim


def city_id_for(data: dict) -> str:
    """A v3 city is identified by its slim part, so the full file (cached since
    plan X) gets the SAME id as its slim cache from before: re-uploading keeps
    the saved edits and layouts, and upgrades the cache to the full file."""
    return _city_hash(json.dumps(_v3_slim(data) if is_v3(data) else data).encode())


def _safe_stem(name: str | None, fallback: str) -> str:
    stem = os.path.splitext(os.path.basename(name or ""))[0]
    # ASCII only: the name goes into a Content-Disposition header.
    stem = "".join(ch for ch in stem
                   if ch.isascii() and (ch.isalnum() or ch in "-_. ")).strip()
    return stem or fallback


def _lang() -> str | None:
    """The `lang` query parameter when it is a supported language, else None.

    Server-side building names exist only for en/fr: a new UI language (one
    more wizard translation file) gets None here, so names fall back to the
    catalog default."""
    lang = request.args.get("lang")
    return lang if lang in ("en", "fr") else None


def _buildings_summary(layout, catalog: Catalog | None = None,
                       lang: str | None = None) -> list[dict]:
    """Per-building rows for the UI. The chain fields drive the edit panel
    (chain removal notices, the main-building picker for added patches)."""
    def head(b):
        return bool(b.chain_id) and catalog is not None and catalog.is_chain_head(b.cityentity_id)

    def name(b):
        if lang and catalog is not None and b.cityentity_id in catalog.ids():
            return catalog.name(b.cityentity_id, lang)
        return b.name
    return [{
        "entity_id": b.entity_id, "name": name(b),
        "width": b.footprint.width, "length": b.footprint.length,
        "needs_road": b.needs_road, "is_townhall": b.is_townhall,
        "cityentity_id": b.cityentity_id, "type": b.type, "chain_id": b.chain_id,
        "is_chain_head": head(b),
    } for b in layout.buildings]


MAX_CATALOG_RESULTS = 30


# How long a repack may take, and how often its live pictures are sent.
REPACK_MIN_S, REPACK_MAX_S, REPACK_DEFAULT_S = 10, 1800, 60
ATTEMPT_EVERY_S = 0.4


def _is_id_list(ids) -> bool:
    return isinstance(ids, list) and all(type(i) is int for i in ids)


def _off_road(layout, keep: list[int]) -> frozenset[int]:
    """The requested ids of buildings in `layout` that need a road; removed,
    unknown and road-free ids are dropped."""
    needing = {b.entity_id for b in layout.road_needing()}
    return frozenset(i for i in keep if i in needing)


def _catalog_row(catalog: Catalog, cid: str, lang: str | None = None) -> dict | None:
    etype = catalog.entity_type(cid)
    size = catalog.size(cid)
    if size is None or etype in UNPLACEABLE_TYPES or etype == "main_building":
        return None
    req = catalog.street_requirement(cid)
    chain = catalog.chain_id(cid)
    return {"id": cid, "name": catalog.name(cid, lang), "type": etype,
            "width": size[0], "length": size[1], "needs_road": req > 0,
            "road_level": catalog.required_level(cid) if req > 0 else 0,
            "chain_id": chain, "is_chain_head": bool(chain) and catalog.is_chain_head(cid)}


def search_catalog(catalog: Catalog, q: str, limit: int = MAX_CATALOG_RESULTS,
                   lang: str | None = None,
                   stored: dict[str, int] | None = None) -> list[dict]:
    """Placeable catalog entries whose name (default or `lang`) or id contains
    `q` (case-insensitive). Name matches rank before id-only matches, prefix
    matches first. Every row carries `stored`, how many of that type sit in
    the player's storage (`stored`: cityentity_id -> count); types in storage
    come first when `q` is empty or not."""
    stored = stored or {}
    ql = q.strip().lower()
    if not ql and not stored:
        return []
    hits = []
    for cid, key, default, local in catalog.search_terms(lang):
        in_name = ql in default or ql in local
        if not in_name and ql not in key:
            continue
        name = local if ql in local else default
        rank = 0 if name.startswith(ql) else 1 if in_name else 2
        hits.append((0 if stored.get(cid) else 1, rank, len(name), name, cid))

    # Order is independent of geometry, chain and road requirements. Resolve
    # those only for the rows we return, skipping any unplaceable entries.
    heapq.heapify(hits)
    rows = []
    while hits and len(rows) < limit:
        cid = heapq.heappop(hits)[-1]
        row = _catalog_row(catalog, cid, lang)
        if row is not None:
            row["stored"] = stored.get(cid, 0)
            rows.append(row)
    return rows


_SESSION_MAX_BYTES = 5 * 1024 * 1024
_LOCAL_HOSTS = ("127.0.0.1", "localhost")


def _local_host(host: str, port: int | None) -> bool:
    """Whether a Host header names this computer's server: 127.0.0.1 or
    localhost, without a port or with `port` (any port while it is unknown)."""
    name, sep, given = host.lower().partition(":")
    if name not in _LOCAL_HOSTS:
        return False
    if not sep:
        return True
    return given.isdigit() and (port is None or int(given) == port)


def _remove_leftover_tmp(data_dir: str) -> None:
    """Session writes interrupted by a crash leave `tmp*.tmp` files behind."""
    for path in glob.glob(os.path.join(glob.escape(data_dir), "tmp*.tmp")):
        try:
            os.remove(path)
        except OSError:
            pass


def create_app(db_path: str | None = None, *, data_dir: str | None = None) -> Flask:
    """`data_dir` switches on desktop mode: the city db lives there, only the
    last city is kept, the session/ping routes exist, and only requests for
    127.0.0.1 / localhost are served (on `app.config["FOEOPT_PORT"]` once
    set, as `desktop.shell.start_server` does)."""
    app = Flask(__name__, static_folder=_DIST, static_url_path="/assets_root")
    if data_dir is not None:
        os.makedirs(data_dir, exist_ok=True)
        db_path = os.path.join(data_dir, "cities.db")
        _remove_leftover_tmp(data_dir)

        @app.before_request
        def _local_only():
            # DNS-rebinding guard: a page from another site must not reach the
            # local server through a name that resolves to 127.0.0.1.
            if not _local_host(request.host, app.config.get("FOEOPT_PORT")):
                abort(403)
    cache = CityCache(db_path or os.path.join(os.path.dirname(__file__), "cities.db"))
    jobs = JobManager()
    app.extensions["foeopt_jobs"] = jobs
    settings = app.extensions["foeopt_settings"] = Settings()
    pictures = app.extensions["foeopt_pictures"] = Pictures()
    start_background_check()  # no-op under FOEOPT_NO_UPDATE=1

    def _save_tmp(file_storage) -> str:
        fd, path = tempfile.mkstemp(suffix=".json")
        os.close(fd)
        file_storage.save(path)
        return path

    def _custom_entities(data, custom) -> dict:
        """CityEntities entries for the player's own sizes of unknown buildings.
        Raises ValueError (-> 400) on anything malformed."""
        if not isinstance(custom, dict):
            raise ValueError("custom_buildings must be an object {cityentity_id: {width, length, road}}")
        present = {(e.get("cityentity_id") or e.get("entityId") or "")
                   for e in (data.get("cityData") or {}).values()} if is_v3(data) else set()
        out = {}
        for cid, spec in custom.items():
            if cid not in present:
                raise ValueError(f"custom building {cid!r} is not in this city")
            if not isinstance(spec, dict):
                raise ValueError(f"custom building {cid!r}: expected {{width, length, road}}")
            dims = {}
            for key in ("width", "length"):
                v = spec.get(key)
                if isinstance(v, bool) or not isinstance(v, int) or not 1 <= v <= 20:
                    raise ValueError(f"custom building {cid!r}: {key} must be a whole number from 1 to 20")
                dims[key] = v
            road = spec.get("road", 0)
            if isinstance(road, bool) or road not in (0, 1, 2):
                raise ValueError(f"custom building {cid!r}: road must be 0, 1 or 2")
            entry = {"id": cid, "name": cid, "type": "generic_building", **dims}
            if road:
                entry["requirements"] = {"street_connection_level": road}
            out[cid] = entry
        return out

    def _unknown_buildings_response(data, exc: UnknownBuildings):
        counts = count_city_buildings(data, exc.ids)
        return jsonify(error=str(exc),
                       unknown_buildings=[{"cityentity_id": c, "count": n}
                                          for c, n in counts.items()]), 422

    # Keep only the last city's direct effects. A v3 city ID alone does not
    # distinguish uploads with different eras, levels or bonuses.
    effect_cache = None

    def _layout_choice(data: dict) -> dict:
        """The two layouts of a v3 file whose plan differs from the in-game
        city. `roads` is null while some building sizes are unknown."""
        def summary(doc, check=None):
            out = {"buildings": sum(1 for e in doc["cityData"].values() if e.get("type") != "street"
                                    and e.get("type") not in loader._OFF_GRID_TYPES),
                   "roads": None, "usable": True}
            try:
                if check:
                    check(doc)
                out["roads"] = len(load_layout_from_dict(doc).roads)
            except UnknownBuildings:
                pass
            return out
        try:
            plan = summary(use_plan(data), check_plan)
        except PlanError:
            plan = {"buildings": None, "roads": None, "usable": False}
        return {"city": summary(data), "plan": plan}

    def _parse_and_cache(data, helper_data: dict | None = None,
                         name: str | None = None, custom=None,
                         lang: str | None = None, start_from: str = "city") -> dict:
        if not isinstance(data, dict):
            raise ValueError("expected a JSON object")
        if start_from == "plan" and not is_plan(data):
            if not can_export(data):
                raise ValueError("this file has no planned layout")
            data = use_plan(data)
        if custom:
            entries = _custom_entities(data, custom)
            base = (helper_data if helper_data is not None
                    else data.get("helper_data")) or {}
            helper_data = {**base, "CityEntities": {**(base.get("CityEntities") or {}), **entries}}
        if helper_data is not None and ("entities" in data or is_v3(data)):
            # Split export: keep the helper's catalog INSIDE the cached payload
            # so later loads (optimize, export, re-import) still resolve sizes,
            # road levels and chains. Only CityEntities is needed.
            data = {**data, "helper_data": {"CityEntities": helper_data.get("CityEntities", {})}}
        layout = load_layout_from_dict(data)
        if is_plan(data):
            check_plan(data)
        bundle = loader._bundled_catalog()
        sources = loader.index_sources(data)
        monuments, effects = _city_effects(data, layout, Catalog(bundle), sources)
        payload = json.dumps(data).encode()
        city_id = city_id_for(data)
        catalog = Catalog(city_catalog_defs(data))
        copies = _copy_identity(data, layout, sources, catalog, Catalog(bundle))
        buildings = _buildings_summary(layout, catalog)
        stats = city_stats(layout)
        estimate = road_estimate(layout)
        revision = cache.store_city(city_id, payload, buildings,
                                    len(layout.region.cells), estimate, name=name)
        nonlocal effect_cache
        effect_cache = _CityEffects(city_id, revision, bundle, effects, monuments)
        if data_dir is not None:
            cache.keep_only_city(city_id)
        inputs = cache.get_population(city_id, revision) if any(n is None for _, n in effects) else None
        view = layout_to_view(layout)
        # Exports call most event buildings generic_building. Forge Hammer
        # uses the catalogue type for colouring. Leave solver inputs intact.
        for b in view["buildings"]:
            if b["type"] in ("", "generic_building"):
                cid = b["cityentity_id"]
                b["type"] = catalog.entity_type(cid) or bundle.get(cid, {}).get("type") or b["type"]
        return {
            "city_id": city_id,
            "buildings": [{**row, **copies[row["entity_id"]]} for row in
                          (_buildings_summary(layout, catalog, lang) if lang else buildings)],
            "great_buildings": monuments,
            **({"bonus_revision": _city_hash(payload)}
               if any("other_partial" in m for m in monuments.values()) else {}),
            "expansions": expansions(data),
            **_population_state(city_id, revision, effects, inputs),
            "max_add_count": MAX_ADD_COUNT,
            "exportable": can_export(data),
            "start_from": "plan" if is_plan(data) else "city",
            "region_cells": len(layout.region.cells),
            "road_estimate": estimate,
            # Microsecond instance screen (foeopt.bounds.screen_city): tells the
            # user up front whether this city is one the optimiser can help with,
            # instead of returning an empty result after a full time box. FR24
            # consumed 13 core-hours across 1182 probes before this existed.
            # Advisory only -- the UI must never use it to block a run.
            "screen": screen_city(layout),
            "map_view": view,
            "stats": stats,
            # Load-time problems worth flagging to the player.
            "checks": {"unconnected": stats["unconnected"],
                       "loose_chain_pieces": loose_chain_pieces(layout, catalog)},
            # Edits saved for this city (survive a reload of the same file).
            "edits": cache.get_edits(city_id),
        }

    # Keep one active city. A catalog update replaces the bundled object,
    # and reloading the same city id can change its stored buildings.
    search_lock = threading.Lock()
    search_cache = None

    def _catalog_for(city: dict) -> Catalog:
        return Catalog(city_catalog_defs(city["payload"]))

    def _search_data(city_id):
        nonlocal search_cache
        with search_lock:
            bundle = loader._bundled_catalog()
            key = (city_id, cache.revision() if city_id else None)
            if search_cache is not None and search_cache[0] == key and search_cache[1] is bundle:
                return search_cache[2]
            city = cache.get_city(city_id) if city_id else None
            if city_id and city is None:
                return None
            catalog = _catalog_for(city) if city else Catalog(bundle)
            stored = {}
            if city:
                for e in city["payload"].get("storedBuildings") or []:
                    if isinstance(e, dict) and e.get("metaId"):
                        stored[e["metaId"]] = stored.get(e["metaId"], 0) + 1
            search_cache = (key, bundle, (catalog, stored))
            return catalog, stored

    # The loader swaps the whole bundle on refresh. Keep a strong reference
    # so a recycled Python object address can never validate an old preview.
    preview_bundle = None
    bundle_revision = None
    preview_lock = threading.Lock()
    # A short, bounded history of successful previews. No city payloads or
    # layouts. Eviction just means a full validation on the next save.
    validated = OrderedDict()

    def _preview_id(city, edits, relink_chains):
        nonlocal preview_bundle, bundle_revision
        with preview_lock:
            bundle = loader._bundled_catalog()
            if preview_bundle is not bundle:
                preview_bundle, bundle_revision = bundle, uuid.uuid4().hex
            inputs = [city["id"], city["upload_revision"], bundle_revision,
                      edits.get("remove", []), edits.get("add", []),
                      edits.get("relink", {}), relink_chains]
        return hashlib.sha256(json.dumps(inputs, sort_keys=True).encode()).hexdigest()

    def _validate_edit_shape(edits, relink_chains):
        if not isinstance(edits, dict) or edits.keys() - {"remove", "add", "relink"}:
            raise EditError("expected an edits object with remove, add or relink")
        if not isinstance(relink_chains, bool):
            raise EditError("relink_chains must be true or false")
        for field in ("remove", "add"):
            if field in edits and not isinstance(edits[field], list):
                raise EditError(f"{field} must be a list")
        if "relink" in edits and not isinstance(edits["relink"], dict):
            raise EditError("relink must map removed chain heads to kept heads")

    def _cached_effects(city, bundle):
        saved = effect_cache
        if (saved and saved.city_id == city["id"] and saved.revision == city["upload_revision"]
                and saved.bundle is bundle):
            return saved
        return None

    def _population_state(city_id, revision, effects, saved):
        rows, inputs = population.corrected(effects, saved)
        result = {"population": population.starting_balance(rows, inputs)}
        if any(n is None for _, n in effects):
            result["population_inputs"] = {
                "revision": _preview_id({"id": city_id, "upload_revision": revision}, {}, True),
                "editable": population.editable(effects),
                "free": inputs["free"] if inputs else None,
                "effects": inputs["effects"] if inputs else {},
                "confirmed_at": inputs["confirmed_at"] if inputs else None,
            }
        return result

    def _placed_effects(city, bundle, layout=None):
        saved = _cached_effects(city, bundle)
        if saved:
            return saved.effects
        payload = city["payload"]
        return _city_effects(payload, layout or load_layout_from_dict(payload), Catalog(bundle))[1]

    @app.post("/api/cities/<city_id>/population")
    def api_population_inputs(city_id):
        nonlocal effect_cache
        city = cache.get_city(city_id)
        if city is None:
            return jsonify(error="Unknown city"), 404
        data = request.get_json(silent=True)
        if not isinstance(data, dict) or set(data) != {"revision", "effects", "free"}:
            return jsonify(error="Expected a revision, effects and free population"), 400
        bundle = loader._bundled_catalog()
        if data["revision"] != _preview_id(city, {}, True):
            return jsonify(error="Population data changed", stale_population=True), 409
        effects = _placed_effects(city, bundle)
        try:
            saved = population.confirm(effects, data["free"], data["effects"])
        except ValueError as exc:
            return jsonify(error=str(exc)), 400
        if loader._bundled_catalog() is not bundle:
            return jsonify(error="Population data changed", stale_population=True), 409
        revision = cache.save_population(city_id, city["upload_revision"], saved)
        if not revision:
            return jsonify(error="Population data changed", stale_population=True), 409
        # The manual inputs are applied separately. The original signed
        # effects can still serve subsequent previews without a fresh join.
        cached = _cached_effects(city, bundle)
        if cached:
            effect_cache = cached._replace(revision=revision)
        return jsonify(_population_state(city_id, revision, effects, saved))

    def _population(city, report, layout=None):
        # Use the original placements, never totals supplied by a client.
        bundle = loader._bundled_catalog()
        effects = _placed_effects(city, bundle, layout)
        return population.preview(city["payload"], effects, report, Catalog(bundle),
                                  inputs=city.get("population_inputs"))

    def _population_error(plan):
        if plan["shortfall"]:
            n = plan["shortfall"]
            return jsonify(error=f"Short by {n} people. Adjust the building changes first.",
                           population_shortfall=n), 400
        if plan["needs_proof"]:
            return jsonify(error="Unverified buildings cannot cover a population shortage.",
                           population_unverified=True), 400
        return None

    def _edit_city(city, edits, relink_chains, *, layout=None, catalog=None):
        """Recompute the edited layout even for clients without preview IDs."""
        _validate_edit_shape(edits, relink_chains)
        token = _preview_id(city, edits, relink_chains)
        if layout is None:
            layout = load_layout_from_dict(city["payload"])
        result, report = apply_edits(
            layout, edits.get("remove", []), edits.get("add", []),
            catalog=catalog or _catalog_for(city), relink=edits.get("relink", {}),
            relink_loose=relink_chains)
        report["preview_id"] = token
        return result, report

    def _edit_error(exc: EditError):
        return jsonify(error=str(exc), **exc.detail), 400

    @app.get("/")
    def index():
        if not os.path.exists(os.path.join(_DIST, "index.html")):
            return jsonify(error="frontend not built; run `npm run build` in frontend/"), 503
        return send_from_directory(_DIST, "index.html")

    @app.post("/api/load")
    def api_load():
        data = request.get_json(silent=True)
        if data is None:
            return jsonify(error="invalid JSON body"), 400
        custom = data.pop("custom_buildings", None) if isinstance(data, dict) else None
        start_from = request.args.get("start_from")
        if start_from not in (None, "city", "plan"):
            return jsonify(error="start_from must be city or plan"), 400
        try:
            if (start_from is None and isinstance(data, dict) and can_export(data)
                    and differs(data)):
                # Nothing is stored until the player picks one.
                return jsonify(error="this file holds two different layouts; load it again "
                                     "with start_from=city or start_from=plan",
                               layout_choice=_layout_choice(data)), 409
            return jsonify(_parse_and_cache(data, name=request.args.get("name") or None,
                                            custom=custom, lang=_lang(),
                                            start_from=start_from or "city"))
        except UnknownBuildings as exc:
            return _unknown_buildings_response(data, exc)
        except Exception as exc:
            return jsonify(error=f"could not parse city: {exc}"), 400

    @app.post("/api/load/raw")
    def api_load_raw():
        if "city" not in request.files:
            return jsonify(error="no city file"), 400
        city_name = request.files["city"].filename or None
        city_path = _save_tmp(request.files["city"])
        helper_path = _save_tmp(request.files["helper"]) if "helper" in request.files else None
        try:
            from foeopt.loader import read_json
            data = read_json(city_path)
            helper_data = read_json(helper_path) if helper_path else None
        except Exception as exc:
            return jsonify(error=f"could not read file: {exc}"), 400
        finally:
            for p in (city_path, helper_path):
                if p:
                    os.unlink(p)
        custom = None
        if request.form.get("custom_buildings"):
            try:
                custom = json.loads(request.form["custom_buildings"])
            except ValueError:
                return jsonify(error="custom_buildings is not valid JSON"), 400
        try:
            return jsonify(_parse_and_cache(data, helper_data, name=city_name, custom=custom,
                                            lang=_lang()))
        except UnknownBuildings as exc:
            return _unknown_buildings_response(data, exc)
        except Exception as exc:
            return jsonify(error=f"could not parse city: {exc}"), 400

    @app.get("/api/options")
    def api_options():
        """Serve the run-parameter spec the Optimize panel renders itself from.

        webapp/params.py is the single source of truth: every knob, its type,
        range, default, help text and the CLI flag it mirrors.
        """
        return jsonify(options=OPTION_SPECS, groups=GROUP_LABELS,
                       group_order=GROUP_ORDER, group_help=GROUP_HELP,
                       presets={"smoke": SMOKE_PRESET, "best": BEST_PRESET},
                       machine=machine.machine_info())

    @app.post("/api/optimize")
    def api_optimize():
        data = request.get_json(silent=True)
        if not isinstance(data, dict):
            return jsonify(error="expected a JSON object"), 400
        city_id = data.get("city_id")
        if not isinstance(city_id, str) or not city_id:
            return jsonify(error="city_id is required"), 400
        city = cache.get_city(city_id)
        if city is None:
            return jsonify(error="city not found, load it first"), 400
        try:
            options = parse_options(data)
        except OptionError as exc:
            return jsonify(error=str(exc)), 400
        # Size parallelism to this machine unless the request chose it.
        all_cores = data.get("all_cores", False)
        if not isinstance(all_cores, bool):
            return jsonify(error="all_cores must be true or false"), 400
        sized = machine.machine_info(all_cores=all_cores)
        for key in ("workers", "probe_workers", "rebase_first"):
            if key not in data:
                options[key] = sized[key]
        keep = data.get("keep_unconnected", [])
        if not _is_id_list(keep):
            return jsonify(error="keep_unconnected must be a list of entity ids"), 400
        edits = data.get("edits", {})
        relink_chains = data.get("relink_chains", True)
        try:
            _validate_edit_shape(edits, relink_chains)
        except EditError as exc:
            return _edit_error(exc)
        layout = load_layout_from_dict(city["payload"])
        catalog = _catalog_for(city) if relink_chains else None
        has_loose = relink_chains and bool(loose_chain_pieces(layout, catalog))
        if not has_loose and not any(edits.values()) and "preview_id" not in data:
            refusal = _population_error(_population(city, {"to_store": [], "added": []}, layout))
            if refusal:
                return refusal
            try:
                job_id = jobs.submit(layout, off_road=_off_road(layout, keep), **options)
            except JobBusy as exc:
                return jsonify(error=str(exc), active_job_id=exc.job_id), 409
            # Echo the resolved options so the client can show exactly what ran.
            return jsonify(job_id=job_id, options=options)
        try:
            original_layout = layout
            layout, report = _edit_city(city, edits or {}, relink_chains,
                                        layout=layout, catalog=catalog)
        except EditError as exc:
            return _edit_error(exc)
        if "preview_id" in data and data["preview_id"] != report["preview_id"]:
            return jsonify(error="City, catalogue or edits changed. Retry the preview.",
                           stale_preview=True), 409
        space = report["space"]
        if not space["fits_without_roads"]:
            return jsonify(
                error=(f"the new buildings do not fit: they need {space['overflow']} more "
                       f"cells than the city has free, even with zero roads"),
                space=space, report=report), 400
        if report["not_composable"]:
            return jsonify(error="; ".join(w for w in report["warnings"]
                                           if "rigid block" in w),
                           report=report), 400
        report["population"] = _population(city, report, original_layout)
        refusal = _population_error(report["population"])
        if refusal:
            return refusal
        # Bind every result to the original draft and the actual stored/added instances.
        edit_info = {"to_store": report["to_store"], "added": report["added"], "edits": edits}
        try:
            job_id = jobs.submit(layout, edit_info=edit_info,
                                 off_road=_off_road(layout, keep), **options)
        except JobBusy as exc:
            return jsonify(error=str(exc), active_job_id=exc.job_id), 409
        return jsonify(job_id=job_id, options=options, edits=edits, report=report)

    @app.post("/api/repack")
    def api_repack():
        """Group the free squares of one layout the player picked. The layout
        comes from the browser (it may be from a restored session), so it is
        rebuilt on the cached city and checked like any other result."""
        data = request.get_json(silent=True)
        if not isinstance(data, dict):
            return jsonify(error="expected a JSON object"), 400
        city = cache.get_city(data["city_id"]) if isinstance(data.get("city_id"), str) else None
        if city is None:
            return jsonify(error="city not found, load it first"), 400
        seconds, seed = data.get("seconds", REPACK_DEFAULT_S), data.get("seed", 0)
        if type(seconds) not in (int, float) or not REPACK_MIN_S <= seconds <= REPACK_MAX_S:
            return jsonify(error=f"seconds must be from {REPACK_MIN_S} to {REPACK_MAX_S}"), 400
        if type(seed) is not int or not 0 <= seed < 2 ** 20:
            return jsonify(error="seed must be a whole number"), 400
        military = data.get("military", "connect")
        if military not in MILITARY_POLICIES:
            return jsonify(error="unknown military setting"), 400
        keep, edits = data.get("keep_unconnected", []), data.get("edits", {})
        if not _is_id_list(keep):
            return jsonify(error="keep_unconnected must be a list of entity ids"), 400
        edit_info = None
        try:
            _validate_edit_shape(edits, True)
            layout = original_layout = load_layout_from_dict(city["payload"])
            report = {"to_store": [], "added": []}
            if any(edits.values()) or loose_chain_pieces(layout, _catalog_for(city)):
                layout, report = _edit_city(city, edits, True, layout=layout)
                if report["not_composable"]:
                    return jsonify(error="; ".join(w for w in report["warnings"]
                                                   if "rigid block" in w), report=report), 400
                edit_info = {"to_store": report["to_store"], "added": report["added"],
                             "edits": edits}
        except EditError as exc:
            return _edit_error(exc)
        refusal = _population_error(_population(city, report, original_layout))
        if refusal:
            return refusal
        off_road = _off_road(layout, keep)
        try:
            source = layout_from_dict(data.get("layout"), layout)
        except ValueError as exc:
            return jsonify(error=str(exc)), 400
        if check_legality(source, layout, military=military, off_road=off_road).status != "valid":
            return jsonify(error="this layout does not fit the city any more"), 400
        k = data["layout"].get("k")
        try:
            job_id = jobs.submit_repack(
                source, layout, seconds=seconds, seed=seed, k=k if type(k) is int else None,
                threads=machine.machine_info()["threads"], military=military,
                off_road=off_road, edit_info=edit_info)
        except JobBusy as exc:
            return jsonify(error=str(exc), active_job_id=exc.job_id), 409
        return jsonify(job_id=job_id)

    @app.get("/api/catalog")
    def api_catalog():
        """Search placeable building types: the bundled catalog plus the
        city's own definitions when `city_id` names a cached city."""
        context = _search_data(request.args.get("city_id"))
        if context is None:
            return jsonify(error="city not found"), 404
        catalog, stored = context
        return jsonify(results=search_catalog(catalog, request.args.get("q", ""),
                                              lang=_lang(), stored=stored))

    @app.post("/api/edits/preview")
    def api_edits_preview():
        """What an edit set would do, without running anything: buildings to
        store, chain reattachments, the space pre-check and the seed verdict."""
        data = request.get_json(silent=True)
        if not isinstance(data, dict) or not isinstance(data.get("city_id"), str) or not data["city_id"]:
            return jsonify(error="city_id is required"), 400
        city = cache.get_city(data["city_id"])
        if city is None:
            return jsonify(error="city not found, load it first"), 400
        try:
            payload = city["payload"]
            layout = load_layout_from_dict(payload)
            _, report = _edit_city(city, data.get("edits", {}),
                                   data.get("relink_chains", True), layout=layout)
            report["population"] = _population(city, report, layout)
        except EditError as exc:
            return _edit_error(exc)
        if data.get("relink_chains", True):
            with preview_lock:
                validated[report["preview_id"]] = city["upload_revision"]
                if len(validated) > 32:
                    validated.popitem(last=False)
        return jsonify(report=report)

    @app.put("/api/cities/<city_id>/edits")
    def api_cities_edits(city_id):
        edits = request.get_json(silent=True)
        token = request.headers.get("X-Preview-Id")
        with preview_lock:
            hit = token in validated
            revision = validated.get(token)
        try:
            if hit:
                _validate_edit_shape(edits, True)
                expected = _preview_id({"id": city_id, "upload_revision": revision}, edits, True)
            else:
                city = cache.get_city(city_id)
                if city is None:
                    return jsonify(error="not found"), 404
                _, report = _edit_city(city, edits, True)
                expected = report["preview_id"]
                revision = city["upload_revision"]
        except EditError as exc:
            return _edit_error(exc)
        # Keep valid work in progress even when it cannot fit yet. Starting a
        # run always recomputes the layout and enforces the space and chain rules.
        if (token is not None and token != expected) or not cache.save_edits(city_id, edits, revision):
            return jsonify(error="Retry the preview before saving"), 409
        return jsonify(ok=True)

    @app.get("/api/stream/<job_id>")
    def api_stream(job_id):
        if not jobs.open_stream(job_id):
            return jsonify(error="unknown job"), 404

        def layout_events():
            # Every kept layout (webapp.collector), as soon as it is found.
            while (entry := jobs.pop_layout(job_id)) is not None:
                yield f"event: layout\ndata: {json.dumps(entry)}\n\n"

        seen: dict[int, int] = {}
        shown = 0.0

        def attempt_events():
            # A repack's attempts as they are now; steps in between are skipped.
            nonlocal shown
            if time.monotonic() - shown >= ATTEMPT_EVERY_S:
                for attempt in jobs.changed_attempts(job_id, seen):
                    yield f"event: attempt\ndata: {json.dumps(attempt)}\n\n"
                shown = time.monotonic()

        def generate():
            while not jobs.is_done(job_id):
                imp = jobs.pop_improvement(job_id, timeout=0.2)
                yield from layout_events()
                yield from attempt_events()
                if imp is not None:
                    yield f"event: improvement\ndata: {json.dumps(imp)}\n\n"
                elif not jobs.is_done(job_id):
                    st = jobs.status(job_id)
                    yield f"event: heartbeat\ndata: {json.dumps(st)}\n\n"
            while True:
                imp = jobs.pop_improvement(job_id, timeout=0)
                yield from layout_events()
                if imp is None:
                    break
                yield f"event: improvement\ndata: {json.dumps(imp)}\n\n"
            # Terminal envelope: state (done | error), result, error, elapsed,
            # stopped -- one coherent snapshot, so an error is never a bare null.
            final = jobs.snapshot(job_id)
            yield f"event: done\ndata: {json.dumps(final, default=str)}\n\n"
        response = Response(generate(), mimetype="text/event-stream")
        response.call_on_close(lambda: jobs.close_stream(job_id))
        return response

    @app.post("/api/stop/<job_id>")
    def api_stop(job_id):
        if not jobs.exists(job_id):
            return jsonify(error="not found"), 404
        if not jobs.is_done(job_id):
            jobs.stop(job_id)
            return jsonify(ok=True)
        return jsonify(ok=True, already_done=True)

    @app.get("/api/cities")
    def api_cities_list():
        return jsonify(cache.list_cities())

    @app.get("/api/cities/<city_id>")
    def api_cities_get(city_id):
        city = cache.get_city(city_id)
        if city is None:
            return jsonify(error="not found"), 404
        city.pop("population_inputs", None)
        # Session restore re-uploads this payload. Sorting mapData or helper
        # fields would change the existing city ID and orphan the saved edits.
        payload = app.json.dumps(city, sort_keys=False, separators=(",", ":"))
        return Response(payload, mimetype="application/json")

    def city_monuments(city, bundle):
        saved = _cached_effects(city, bundle)
        payload = city["payload"]
        records = saved.monuments if saved else great_buildings.placed(
            loader.index_sources(payload), load_layout_from_dict(payload))
        if request.method != "POST":
            return records, None
        body = request.get_json(silent=True)
        if not isinstance(body, dict) or set(body) != {"revision", "values"}:
            return None, (jsonify(error="Invalid bonus preview"), 400)
        # City IDs omit bonus changes. Population confirmations can change the
        # cache revision without changing this upload, so check the payload.
        if body["revision"] != _city_hash(json.dumps(payload).encode()):
            return None, (jsonify(error="stale_upload"), 409)
        try:
            return great_buildings.corrected(records, body["values"]), None
        except ValueError as exc:
            return None, (jsonify(error=str(exc)), 400)

    @app.get("/api/cities/<city_id>/efficiency")
    @app.post("/api/cities/<city_id>/efficiency")
    def api_efficiency(city_id):
        city = cache.get_city(city_id)
        if city is None:
            return jsonify(error="unknown_city"), 404
        data = efficiency.active()
        if data is None:
            return jsonify(error="no_statistics"), 503
        payload = city["payload"]
        bundle = loader._bundled_catalog()
        monuments, error = city_monuments(city, bundle)
        if error:
            return error
        projection = efficiency.project(city, data, city_catalog_defs(payload), bundle, reference_ids=True)
        return jsonify(score_production(city["buildings"], projection, data, monuments, catalog=bundle))

    @app.get("/api/cities/<city_id>/production")
    @app.post("/api/cities/<city_id>/production")
    def api_production(city_id):
        # The selection belongs to this view only, never the cached upload.
        level = request.args.get("castle_level")
        if level is not None and level not in {str(n) for n in range(len(CASTLE_COMBAT))}:
            return jsonify(error="Invalid Castle System level"), 400
        city = cache.get_city(city_id)
        if city is None:
            return jsonify(error="unknown_city"), 404
        data = efficiency.active()
        if data is None:
            return jsonify(error="no_statistics"), 503
        payload = city["payload"]
        bundle = loader._bundled_catalog()
        monuments, error = city_monuments(city, bundle)
        if error:
            return error
        projection = efficiency.project(city, data, city_catalog_defs(payload), bundle)
        combat = army(city["buildings"], projection, monuments,
                      castle_level=int(level) if level is not None else None)
        return jsonify(metrics=projection["metrics"], army=combat,
                       **production.overview(city["buildings"], projection, data, monuments, catalog=bundle))

    @app.get("/api/cities/<city_id>/export")
    def api_cities_export(city_id):
        city = cache.get_city(city_id)
        if city is None:
            return jsonify(error="not found"), 404
        resp = Response(json.dumps(city["payload"]), mimetype="application/json")
        resp.headers["Content-Disposition"] = f'attachment; filename="{city_id}.city"'
        return resp

    @app.post("/api/cities/import")
    def api_cities_import():
        data = request.get_json(silent=True)
        if data is None:
            return jsonify(error="invalid JSON body"), 400
        try:
            return jsonify(_parse_and_cache(data))
        except Exception as exc:
            return jsonify(error=f"could not parse city: {exc}"), 400

    @app.get("/api/layouts")
    def api_layouts_list():
        city_id = request.args.get("city_id")
        return jsonify(cache.list_layouts(city_id=city_id))

    @app.get("/api/layouts/<layout_id>")
    def api_layouts_get(layout_id):
        layout = cache.get_layout(layout_id)
        if layout is None:
            return jsonify(error="not found"), 404
        return jsonify(layout)

    @app.post("/api/layouts")
    def api_layouts_save():
        data = request.get_json(silent=True)
        if not isinstance(data, dict):
            return jsonify(error="expected a JSON object"), 400
        city_id = data.get("city_id")
        if not city_id:
            return jsonify(error="city_id is required"), 400
        if cache.get_city(city_id) is None:
            return jsonify(error="city not found"), 400
        try:
            k, achieved, roads_count = (int(data.get(f, 0))
                                        for f in ("k", "achieved", "roads_count"))
        except (TypeError, ValueError, OverflowError):
            return jsonify(error="k, achieved and roads_count must be integers"), 400
        layout_json = data.get("layout_json", {})
        if not isinstance(layout_json, dict):
            return jsonify(error="layout_json must be an object"), 400
        layout_id = uuid.uuid4().hex[:12]
        cache.store_layout(layout_id, city_id, k, achieved, layout_json, roads_count)
        return jsonify(id=layout_id)

    @app.delete("/api/layouts/<layout_id>")
    def api_layouts_delete(layout_id):
        ok = cache.delete_layout(layout_id)
        if ok:
            return jsonify(ok=True)
        return jsonify(error="not found"), 404

    def _export_v3(city: dict, layout_json):
        """Download the result as a v3 city file for Forge Hammer (plan X)."""
        if not isinstance(layout_json, dict):
            return jsonify(error="layout must be an object"), 400
        warnings: list[str] = []
        try:
            written = []
            stored = layout_json.get("to_store") or []
            doc = to_v3(city["payload"], layout_json, stored,
                        layout_json.get("added") or [], catalog=_catalog_for(city),
                        warnings=warnings, written_additions=written)
            changes = {"to_store": [{"entity_id": int(b["entity_id"])} for b in stored],
                       "added": written}
        except ExportError as exc:
            return jsonify(error=str(exc),
                           reupload=not can_export(city["payload"])), 400
        except (KeyError, TypeError, ValueError, IndexError, AttributeError, OverflowError):
            return jsonify(error="Invalid layout or building list"), 400
        refusal = _population_error(_population(city, changes))
        if refusal:
            return refusal
        stem = _safe_stem(city.get("name"), city["id"])
        resp = Response(json.dumps(doc), mimetype="application/json")
        resp.headers["Content-Disposition"] = f'attachment; filename="{stem}-optimized.json"'
        if warnings:
            resp.headers["X-Export-Warnings"] = json.dumps(warnings)   # ASCII-escaped
        return resp

    @app.post("/api/export/v3")
    def api_export_v3():
        data = request.get_json(silent=True)
        if not isinstance(data, dict) or not data.get("city_id"):
            return jsonify(error="city_id is required"), 400
        city = cache.get_city(data["city_id"])
        if city is None:
            return jsonify(error="city not found, load it first"), 400
        return _export_v3(city, data.get("layout"))

    @app.get("/api/layouts/<layout_id>/export.v3")
    def api_layouts_export_v3(layout_id):
        rec = cache.get_layout(layout_id)
        if rec is None:
            return jsonify(error="not found"), 404
        city = cache.get_city(rec["city_id"])
        if city is None:
            return jsonify(error="the layout's city is no longer cached"), 400
        return _export_v3(city, rec["layout"])

    session_path = os.path.join(data_dir, "last-session.json") if data_dir is not None else None

    @app.route("/api/session", methods=["GET", "PUT", "DELETE"])
    def api_session():
        if session_path is None:
            abort(404)
        if request.method == "GET":
            try:
                with open(session_path, "rb") as f:
                    return Response(f.read(), mimetype="application/json")
            except FileNotFoundError:
                return jsonify(error="no session"), 404
        if request.method == "DELETE":
            try:
                os.remove(session_path)
            except FileNotFoundError:
                pass
            return "", 204
        if request.content_length is not None and request.content_length > _SESSION_MAX_BYTES:
            return jsonify(error="session too large"), 400
        raw = request.get_data()
        if len(raw) > _SESSION_MAX_BYTES:
            return jsonify(error="session too large"), 400
        try:
            body = json.loads(raw)
        except ValueError:
            body = None
        if not isinstance(body, dict):
            return jsonify(error="expected a JSON object"), 400
        fd, tmp = tempfile.mkstemp(dir=data_dir, suffix=".tmp")
        try:
            with os.fdopen(fd, "wb") as f:
                f.write(raw)
            os.replace(tmp, session_path)
        except BaseException:
            try:
                os.remove(tmp)
            except OSError:
                pass
            raise
        return "", 204

    @app.route("/api/settings", methods=["GET", "PUT"])
    def api_settings():
        if request.method == "PUT":
            try:
                settings.update(request.get_json(silent=True))
            except ValueError as exc:
                return jsonify(error=str(exc)), 400
        from desktop import __version__
        return jsonify(**settings.read(), pictures_cached=pictures.usage(), version=__version__)

    @app.get("/api/about")
    def api_about():
        # Shown in Settings for bug reports; the player copies it, nothing is sent.
        return jsonify(about(data_dir, settings.read()))

    @app.delete("/api/pictures")
    def api_pictures_clear():
        pictures.clear()
        return jsonify(pictures_cached=pictures.usage())

    @app.get("/api/picture/<cid>")
    def api_picture(cid):
        # Off means nothing is downloaded and nothing is shown, cached or not.
        if not settings.read()["pictures"]:
            return jsonify(error="pictures are off"), 404
        data = pictures.get(cid)
        if data is None:
            return jsonify(error="no picture"), 404
        resp = Response(data, mimetype="image/png")
        resp.headers["Cache-Control"] = "private, max-age=86400"
        return resp

    @app.post("/api/ping")
    def api_ping():
        if data_dir is None:
            abort(404)
        app.config["LAST_PING"] = time.monotonic()
        return "", 204

    @app.get("/assets/<path:filename>")
    def spa_assets(filename):
        return send_from_directory(os.path.join(_DIST, "assets"), filename)

    @app.get("/<path:path>")
    def spa_fallback(path):
        if path.startswith("api/"):
            return jsonify(error="not found"), 404
        full = os.path.join(_DIST, path)
        if os.path.isfile(full):
            return send_from_directory(_DIST, path)
        if not os.path.exists(os.path.join(_DIST, "index.html")):
            return jsonify(error="frontend not built; run `npm run build` in frontend/"), 503
        return send_from_directory(_DIST, "index.html")

    return app


if __name__ == "__main__":
    create_app().run(port=5000, debug=False)
