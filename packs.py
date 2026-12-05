"""Painted art packs for the web page.

The original procedural SVG tiles stay the default. A pack may supply a
ground tile, a crop overlay, and a weed overlay for a sprite key. If any
layer a key needs is missing, the page falls back to the SVG for that tile.
"""

from __future__ import annotations

import json
from pathlib import Path

from sprites import parse_sprite_key

ROOT = Path(__file__).resolve().parent
PACKS_ROOT = ROOT / "static" / "packs"
ALLOWED_STATIC_SUFFIXES = {".png", ".json"}
CLASSIC_PACK = {
    "id": "classic",
    "name": "Classic",
    "description": "The original procedural SVG tiles.",
}


def _pack_dir(pack_id: str) -> Path | None:
    name = (pack_id or "").strip()
    if not name or name.startswith(".") or "/" in name or "\\" in name or name != Path(name).name:
        return None
    path = (PACKS_ROOT / name).resolve()
    try:
        path.relative_to(PACKS_ROOT.resolve())
    except ValueError:
        return None
    if not path.is_dir():
        return None
    return path


def load_manifest(pack_id: str) -> dict | None:
    folder = _pack_dir(pack_id)
    if folder is None:
        return None
    path = folder / "manifest.json"
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError, UnicodeError):
        return None
    if not isinstance(data, dict):
        return None
    data.setdefault("id", pack_id)
    data.setdefault("name", pack_id)
    data.setdefault("description", "")
    data.setdefault("grounds", {})
    data.setdefault("overlays", {})
    data.setdefault("items", {})
    if not isinstance(data["grounds"], dict) or not isinstance(data["overlays"], dict):
        return None
    if not isinstance(data.get("items"), dict):
        data["items"] = {}
    return data


def public_packs() -> list[dict]:
    """Pack list injected into the page: Classic first, then any installed packs."""
    packs = [dict(CLASSIC_PACK)]
    if not PACKS_ROOT.is_dir():
        return packs
    seen = {CLASSIC_PACK["id"]}
    for child in sorted(PACKS_ROOT.iterdir(), key=lambda p: p.name):
        if not child.is_dir() or child.name in seen:
            continue
        man = load_manifest(child.name)
        if not man:
            continue
        packs.append({
            "id": man["id"],
            "name": man.get("name") or man["id"],
            "description": man.get("description") or "",
            "grounds": man.get("grounds") or {},
            "overlays": man.get("overlays") or {},
            "cabins": man.get("cabins") or {},
            "items": man.get("items") or {},
        })
        seen.add(man["id"])
    return packs


def ground_key_for(parsed: dict) -> str | None:
    kind = (parsed or {}).get("kind")
    if kind in {None, "cabin", "unknown"}:
        return None
    typ = parsed.get("type") or kind
    if parsed.get("kind") == "cabin_interior":
        if parsed.get("floor_kind"):
            return f"cabin_floor_{parsed['floor_kind']}"
        return "cabin_floor"
    if parsed.get("kind") == "cellar_interior":
        return "cellar_floor"
    if parsed.get("mine") or typ in {"mine_floor", "mine_safe"}:
        return typ
    if parsed.get("town") or kind == "town":
        return "town_grass_snow" if parsed.get("snow") else "town_grass"
    if parsed.get("hills"):
        typ = parsed.get("type") or kind
        if typ == "pond":
            return "hills_pond_frozen" if parsed.get("frozen") else "hills_pond"
        if typ == "mine_entrance":
            base = "mine_entrance_closed" if parsed.get("closed") else "mine_entrance"
        elif typ == "hillside":
            base = "hillside"
        else:
            base = "hills_grass"
        if parsed.get("snow"):
            return f"{base}_snow"
        return base
    if kind == "soil":
        if parsed.get("tilled") and parsed.get("watered"):
            base = "soil_watered"
        elif parsed.get("tilled"):
            base = "soil_tilled"
        elif parsed.get("watered"):
            base = "soil_wet"
        else:
            base = "soil"
    elif parsed.get("watered"):
        base = "soil_watered"
    else:
        base = "soil_tilled"
    if parsed.get("snow"):
        return f"{base}_snow"
    return base



def crop_overlay_key(parsed: dict) -> str | None:
    kind = (parsed or {}).get("kind")
    stage = (parsed or {}).get("stage")
    if not kind or kind in {"soil", "cabin", "unknown"} or not stage:
        return None
    return f"{kind}_{stage}"


def weed_overlay_key(parsed: dict) -> str | None:
    if (parsed or {}).get("weedy"):
        return "weedy"
    if (parsed or {}).get("weed"):
        return "weed"
    return None


def _pack_file(manifest: dict, rel: str) -> str | None:
    pack_id = manifest.get("id") or ""
    folder = _pack_dir(pack_id)
    if folder is None or not rel or not isinstance(rel, str):
        return None
    if rel.startswith("/") or ".." in Path(rel).parts:
        return None
    path = (folder / rel).resolve()
    try:
        path.relative_to(folder.resolve())
    except ValueError:
        return None
    if not path.is_file():
        return None
    return rel


def layers_for_key(key: str, manifest: dict | None) -> list[dict] | None:
    """Return stacked layers for a sprite key, or None to use the default SVG.

    Each layer is ``{"role": "ground"|"fertilizer"|"crop"|"vine"|"weed", "file": "grounds/soil.png"}``.
    Cabin tiles and any key missing a required layer fall back to the SVG.
    """
    if not manifest or manifest.get("id") in {None, "", "classic"}:
        return None
    parsed = parse_sprite_key(key)
    if parsed.get("kind") == "unknown":
        return None
    if parsed.get("kind") == "cabin":
        cabins = manifest.get("cabins") or {}
        weather = parsed.get("weather") or "sun"
        ckey = "cabin" if weather in {"sun", ""} else f"cabin_{weather}"
        cfile = _pack_file(manifest, cabins.get(ckey) or "") or _pack_file(
            manifest, cabins.get("cabin") or ""
        )
        if not cfile:
            return None
        layers = [{"role": "cabin", "file": cfile}]
        if parsed.get("fire"):
            overlays = manifest.get("overlays") or {}
            sfile = _pack_file(manifest, overlays.get("cabin_smoke") or "")
            if sfile:
                layers.append({"role": "smoke", "file": sfile})
        if parsed.get("porch"):
            # LUM-132: full tile-size overlay with the lit porch lantern.
            overlays = manifest.get("overlays") or {}
            pfile = _pack_file(manifest, overlays.get("cabin_porch_lantern_lit") or "")
            if pfile:
                layers.append({"role": "porch", "file": pfile})
        return layers
    grounds = manifest.get("grounds") or {}
    overlays = manifest.get("overlays") or {}
    layers: list[dict] = []
    gkey = ground_key_for(parsed)
    if not gkey:
        return None
    gfile = _pack_file(manifest, grounds.get(gkey) or "")
    if not gfile and gkey.startswith("cabin_floor_"):
        # A pack without that floor art still shows its ordinary cabin floor.
        gfile = _pack_file(manifest, grounds.get("cabin_floor") or "")
    if not gfile and gkey.endswith("_snow"):
        # Missing snowy ground still uses the pack's ordinary soil so crops can layer.
        gfile = _pack_file(manifest, grounds.get(gkey[: -len("_snow")]) or "")
    if not gfile:
        return None
    layers.append({"role": "ground", "file": gfile})
    typ = parsed.get("type") or parsed.get("kind")
    if parsed.get("town") or typ in {"town_grass", "town_stall", "town_store", "town_forge"}:
        tile = parsed.get("tile") or ""
        if typ in {"town_stall", "town_store", "town_forge"} or tile in {"stall", "store", "forge"}:
            okey = typ if typ in {"town_stall", "town_store", "town_forge"} else f"town_{tile}"
            ffile = _pack_file(manifest, overlays.get(okey) or "")
            if not ffile:
                return None
            layers.append({"role": "crop", "file": ffile})
        return layers
    if parsed.get("kind") == "cabin_interior":
        tile = parsed.get("tile") or "floor"
        if tile != "floor":
            if parsed.get("fire") and tile in {"fireplace", "kitchen"}:
                name = f"cabin_{tile}_lit"
            else:
                name = f"cabin_{tile}"
            if tile == "kitchen" and parsed.get("pantry"):
                name += "_pantry"
            tier = str(parsed.get("tier") or "").strip().lower()
            if tile == "chest" and tier in {"copper", "iron", "gold"}:
                name = f"cabin_chest_{tier}"
            if tile == "table" and str(parsed.get("stage") or "").strip().lower() in {"crafting", "basic", "plain"}:
                name = "cabin_table_basic"
            if tile == "bed" and str(parsed.get("stage") or "").strip().lower() in {"single", "singles"}:
                name = "cabin_bed_single"
            ffile = _pack_file(manifest, overlays.get(name) or overlays.get(f"cabin_{tile}") or "")
            if not ffile:
                return None
            layers.append({"role": "crop", "file": ffile})
        return layers
    if parsed.get("kind") == "cellar_interior":
        tile = parsed.get("tile") or "floor"
        if tile != "floor":
            ffile = _pack_file(
                manifest,
                overlays.get("cellar_stairs") or overlays.get("cabin_stairs") or "",
            )
            if ffile:
                layers.append({"role": "crop", "file": ffile})
        return layers
    if parsed.get("mine") or typ in {"mine_floor", "mine_safe"}:
        def add_ov(name: str, role: str = "crop") -> bool:
            ffile = _pack_file(manifest, overlays.get(name) or "")
            if not ffile:
                return False
            layers.append({"role": role, "file": ffile})
            return True
        rock = parsed.get("rock")
        if rock:
            if rock == "copper_ore":
                okey = "mine_rock_copper"
            elif rock == "iron_ore":
                okey = "mine_rock_iron"
            elif rock == "gold_ore":
                okey = "mine_rock_gold"
            elif rock == "runestone_ore":
                okey = "mine_rock_runestone"
            else:
                okey = "mine_rock"
            if not add_ov(okey):
                return None
        else:
            if parsed.get("ladder") == "open" and not add_ov("mine_ladder"):
                return None
            if parsed.get("ladder_up"):
                if not add_ov("mine_ladder_up"):
                    return None
            elif parsed.get("exit") or parsed.get("shaft"):
                if not add_ov("mine_shaft"):
                    return None
            if parsed.get("lantern") and not add_ov("mine_lantern"):
                return None
            ekind = parsed.get("elevator")
            if ekind in {"stop", "platform"}:
                if not add_ov(f"mine_elevator_{ekind}"):
                    return None
                if parsed.get("elevator_car") and not add_ov("mine_elevator"):
                    return None
            elif ekind and not add_ov("mine_elevator"):
                return None
        if parsed.get("drop"):
            dkey = "mine_drop_" + str(parsed.get("drop"))
            if not add_ov(dkey):
                return None
        if parsed.get("slime"):
            skey = "mine_slime_" + str(parsed.get("slime") or "grey")
            if not add_ov(skey):
                return None
        return layers
    fert = parsed.get("fertilizer")
    if fert:
        ffile = _pack_file(manifest, overlays.get(f"fertilizer_{fert}") or "")
        if ffile:
            layers.append({"role": "fertilizer", "file": ffile})
    if parsed.get("herbicide"):
        hfile = _pack_file(manifest, overlays.get("herbicide") or "")
        if hfile:
            layers.append({"role": "fertilizer", "file": hfile})
    if parsed.get("hills"):
        typ_tree = parsed.get("tree")
        typ_kind = parsed.get("tree_kind")
        used_nuts = False
        if typ_tree:
            name = f"tree_{typ_tree}"
            names = [name]
            if parsed.get("snow"):
                names = [f"{name}_snow", name]
            if typ_kind := parsed.get("tree_kind"):
                # A kind sprite when the pack has one; else the generic tree for the stage.
                kname = f"tree_{typ_kind}_{typ_tree}"
                names = ([f"{kname}_snow"] if parsed.get("snow") else [kname]) + names
            tfile = ""
            used_nuts = False
            harvestable = (
                typ_tree == "grown"
                and typ_kind == "chestnut"
                and parsed.get("forage") == "chestnut"
            )
            if harvestable:
                nuts_names = [f"tree_chestnut_grown_nuts{'_snow' if parsed.get('snow') else ''}"]
                if parsed.get("snow"):
                    nuts_names.append("tree_chestnut_grown_nuts")
                names = nuts_names + names
            for cand in names:
                tfile = _pack_file(manifest, overlays.get(cand) or "")
                if tfile:
                    used_nuts = "grown_nuts" in cand
                    break
            if not tfile:
                return None
            layers.append({"role": "crop", "file": tfile})
        if typ_forage := parsed.get("forage"):
            if typ_tree == "grown" and typ_kind == "chestnut" and typ_forage == "chestnut" and used_nuts:
                return layers
            ffile = _pack_file(manifest, overlays.get(f"forage_{typ_forage}") or "")
            if not ffile:
                return None
            layers.append({"role": "crop", "file": ffile})
        return layers
    vine = parsed.get("vine")
    if vine:
        vfile = _pack_file(manifest, overlays.get(f"vine_{vine}") or "")
        if vfile:
            layers.append({"role": "vine", "file": vfile})
    for direction in parsed.get("vine_out") or []:
        vfile = _pack_file(manifest, overlays.get(f"vine_out_{direction}") or "")
        if vfile:
            layers.append({"role": "vine", "file": vfile})
    ckey = crop_overlay_key(parsed)
    if ckey:
        cfile = _pack_file(manifest, overlays.get(ckey) or "")
        if not cfile:
            return None
        layers.append({"role": "crop", "file": cfile})
    wkey = weed_overlay_key(parsed)
    if wkey:
        wfile = _pack_file(manifest, overlays.get(wkey) or "")
        if not wfile:
            return None
        layers.append({"role": "weed", "file": wfile})
    import sprinklers as _spr
    skey = _spr.overlay_key(parsed.get("sprinkler"))
    if skey:
        sfile = _pack_file(manifest, overlays.get(skey) or "")
        if sfile:
            layers.append({"role": "crop", "file": sfile})
    return layers


def safe_pack_file(url_path: str) -> Path | None:
    """Resolve a ``/static/packs/...`` URL to a file inside PACKS_ROOT, or None."""
    path = (url_path or "").split("?", 1)[0]
    prefix = "/static/packs/"
    if not path.startswith(prefix):
        return None
    rel = path[len(prefix):]
    if not rel or rel.startswith("/") or rel.startswith("\\"):
        return None
    # Windows-style separators and empty parts are not allowed.
    if "\\" in rel or "//" in rel or "\x00" in rel:
        return None
    candidate = (PACKS_ROOT / rel).resolve()
    try:
        candidate.relative_to(PACKS_ROOT.resolve())
    except ValueError:
        return None
    if not candidate.is_file():
        return None
    if candidate.suffix.lower() not in ALLOWED_STATIC_SUFFIXES:
        return None
    return candidate


def content_type_for(path: Path) -> str:
    suffix = path.suffix.lower()
    if suffix == ".png":
        return "image/png"
    if suffix == ".json":
        return "application/json; charset=utf-8"
    return "application/octet-stream"
