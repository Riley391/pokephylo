#!/usr/bin/env python3
"""
Generate the *backbone* of a Poképhylo CSV from PokéAPI.

The backbone is everything that is canonical and therefore automatable:
  - one node per Pokémon species (id = species slug, label, type, dex),
  - the in-game evolution chain as literal parent->child edges,
  - regional forms (Alolan/Galarian/Hisuian/Paldean) as SEPARATE nodes with
    their own reconstructed evolution lines,
  - Mega Evolutions and Gigantamax forms as SEPARATE child nodes of their base,
  - every other alternate form (cosmetic / type- or stat-changing) folded into
    the base species' node as extra sprites (the `forms` column),
  - fusion forms (Kyurem-Black, Calyrex-Ice, ...) as nodes carrying a
    `fusion_parent` (rendered later as a dashed second-parent edge).

What it deliberately leaves for you to do by hand (the creative phylogeny):
  - attaching each base-stage lineage to a clade connector,
  - nesting the clades up to a single root.
Base stages and unpaired regional bases are emitted with a BLANK parent so they
show up as roots until you attach them.

Output:
  - nodes.csv          the backbone, ready to open in tools/tree_editor.html
  - forms_report.csv   every non-default form seen, with how it was handled

Everything fetched from PokéAPI is cached under --cache-dir so re-runs are free
and polite to the API.

Usage:
  python tools/build_backbone.py                 # Gen 1 (1-151), the default
  python tools/build_backbone.py --gen 2         # Gen 2 only
  python tools/build_backbone.py --gen 1-3       # Gens 1 through 3
  python tools/build_backbone.py --all           # whole National Dex
  python tools/build_backbone.py --families      # + cross-gen evolution relatives
  python tools/build_backbone.py --art           # official artwork URLs for forms
  python tools/build_backbone.py --out data/nodes.csv --cache-dir data/api_cache
"""

import argparse
import csv
import json
import os
import sys
import time
import urllib.request

API = "https://pokeapi.co/api/v2"

# National Dex id ranges per generation (inclusive).
GEN_RANGES = {
    1: (1, 151), 2: (152, 251), 3: (252, 386), 4: (387, 493),
    5: (494, 649), 6: (650, 721), 7: (722, 809), 8: (810, 905),
    9: (906, 1025),
}

# Regional-form suffix -> human adjective for the label.
REGIONS = {"alola": "Alolan", "galar": "Galarian", "hisui": "Hisuian", "paldea": "Paldean"}

# Real-world costumes / promos with no in-universe biology — dropped entirely so the
# chart stays phylogenetic. Covers Pikachu's cosplay outfits and the Let's Go partner
# ("starter") forms; cap forms are caught separately by the 'cap' token. (Detective
# Pikachu was only ever a movie promo and isn't in PokéAPI.)
COSMETIC_SKIP = {"cosplay", "rock-star", "belle", "pop-star", "phd", "libre", "starter"}

# Known fusion forms -> the species slug of the SECOND contributor (the host
# species is the form's base). Rendered as a dashed second-parent edge. None of
# these are Gen 1; the map exists so scaling up Just Works.
FUSION_PARTNERS = {
    "kyurem-black": "zekrom",
    "kyurem-white": "reshiram",
    "necrozma-dusk": "solgaleo",      # Dusk Mane = Necrozma + Solgaleo
    "necrozma-dawn": "lunala",        # Dawn Wings = Necrozma + Lunala
    # Rider fusions branch off the steed (primary parent set in assign_clades LORE_PARENTS),
    # so the dashed fusion edge points back to Calyrex (the King, the other half).
    "calyrex-ice": "calyrex",
    "calyrex-shadow": "calyrex",
}

# Official display names for fusion forms (PokéAPI's slug-titleize gets the word order
# wrong, e.g. "Necrozma Dusk" / "Kyurem Black").
FUSION_LABELS = {
    "necrozma-dusk": "Dusk Mane Necrozma",
    "necrozma-dawn": "Dawn Wings Necrozma",
    "kyurem-black": "Black Kyurem",
    "kyurem-white": "White Kyurem",
    "calyrex-ice": "Ice Rider Calyrex",
    "calyrex-shadow": "Shadow Rider Calyrex",
}

# Output columns. First seven match the original schema; the last two are the
# new optional ones (older CSVs without them still load fine).
COLS = ["id", "label", "type", "parent", "kind", "dex", "sprite", "forms", "fusion_parent"]


# --------------------------------------------------------------------------- #
# cached fetch
# --------------------------------------------------------------------------- #
class Api:
    """Thin cached GET for PokéAPI JSON. One file per URL under cache_dir."""

    def __init__(self, cache_dir, delay=0.0):
        self.cache_dir = cache_dir
        self.delay = delay
        os.makedirs(cache_dir, exist_ok=True)

    def _path(self, url):
        safe = url.replace(API + "/", "").rstrip("/").replace("/", "__")
        return os.path.join(self.cache_dir, safe + ".json")

    def get(self, url):
        if not url.startswith("http"):
            url = f"{API}/{url.strip('/')}"
        path = self._path(url)
        if os.path.isfile(path):
            with open(path, encoding="utf-8") as f:
                return json.load(f)
        req = urllib.request.Request(url, headers={"User-Agent": "pokephylo-backbone/1.0"})
        with urllib.request.urlopen(req, timeout=30) as r:
            data = json.loads(r.read().decode("utf-8"))
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f)
        if self.delay:
            time.sleep(self.delay)
        return data


# --------------------------------------------------------------------------- #
# helpers
# --------------------------------------------------------------------------- #
def titleize(slug: str) -> str:
    """charmander -> Charmander, mr-mime -> Mr Mime, nidoran-f -> Nidoran F."""
    return " ".join(w.capitalize() for w in slug.split("-"))


def classify_variety(name: str, base_slug: str):
    """Return (kind, region_or_none) for a non-default variety name.

    kind is one of: 'mega', 'gmax', 'regional', 'fusion', 'other'.
    """
    if name in FUSION_PARTNERS:
        return "fusion", None
    suffix = name[len(base_slug):].lstrip("-")  # part after the species slug
    tokens = suffix.split("-")
    # Totem forms are oversized, game-exclusive duplicates of an existing form
    # (often the Alolan one — 'raticate-totem-alola', 'marowak-totem'); they add no
    # phylogenetic signal and their Alolan sprite would otherwise land in the base
    # node. Skip them entirely.
    if "totem" in tokens:
        return "skip", None
    if "cap" in tokens or suffix in COSMETIC_SKIP:   # costume/promo/partner forms
        return "skip", None
    if "mega" in tokens:
        return "mega", None
    if suffix == "gmax":
        return "gmax", None
    # Ultra Necrozma — a power-up form (via Ultra Burst), treated like a Mega: a
    # separate child node descending from the base.
    if "ultra" in tokens:
        return "ultra", None
    # Primal Groudon/Kyogre: ancient forms -> a node that comes BEFORE the standard
    # form (the standard form descends from the primal one), the reverse of a mega.
    if "primal" in tokens:
        return "primal", None
    # Origin Forme (Giratina's true Distortion-World form; Legends-Arceus revealed
    # Origin Dialga/Palkia too). Like primal, it's the ANCESTRAL form: the standard /
    # Altered form descends from it.
    if "origin" in tokens:
        return "origin", None
    # Therian Forme (Forces of Nature). The Reveal Glass shows the genie's TRUE form,
    # so — like Primal/Origin — it's ANCESTRAL: the Incarnate/standard form descends
    # from it (the humanoid genie is the form they take to manifest before humans).
    if "therian" in tokens:
        return "therian", None
    # Regional form: the suffix STARTS with a region token. This catches both the
    # simple case ('vulpix-alola') and multi-token breeds ('tauros-paldea-combat-
    # breed', 'darmanitan-galar-standard'). Cosmetic forms that merely *contain* a
    # region — 'pikachu-alola-cap' (a cap form), 'raticate-totem-alola' (a Totem
    # size form, region not first) — are excluded and fold into the base node.
    if tokens and tokens[0] in REGIONS and "cap" not in tokens:
        return "regional", tokens[0]
    return "other", None


def form_label(kind, region, base_label, variety_name, base_slug):
    """Human label for a separate form node."""
    suffix = variety_name[len(base_slug):].lstrip("-")
    if kind == "mega":
        extra = suffix.replace("mega", "").strip("-").upper()  # 'x' -> 'X'
        return f"Mega {base_label}" + (f" {extra}" if extra else "")
    if kind == "gmax":
        return f"Gigantamax {base_label}"
    if kind == "regional":
        # qualifier tokens after the region (e.g. paldea-combat-breed -> "Combat");
        # drop noise words so 'darmanitan-galar-standard' stays "Galarian Darmanitan".
        extra = [t for t in suffix.split("-")[1:] if t not in ("breed", "standard")]
        qual = f" ({' '.join(t.capitalize() for t in extra)})" if extra else ""
        return f"{REGIONS[region]} {base_label}{qual}"
    return titleize(variety_name)


def pokemon_type_and_sprite(api, variety_name, art=False):
    """First type (drives node color) and a sprite URL for a variety.

    art=True prefers the high-res official artwork, falling back to the pixel
    sprite only when a form has no artwork (keeps the tree from breaking)."""
    d = api.get(f"pokemon/{variety_name}")
    types = [t["type"]["name"] for t in d["types"]]
    sp = d.get("sprites") or {}
    sprite = sp.get("front_default") or ""
    if art:
        oa = ((sp.get("other") or {}).get("official-artwork") or {}).get("front_default")
        sprite = oa or sprite
    return (types[0] if types else ""), sprite


# --------------------------------------------------------------------------- #
# evolution chains -> species-level parent map
# --------------------------------------------------------------------------- #
def walk_chain(node, parent, edges, roots, base_forms):
    """Collect species parent->child edges; chain roots have parent None.

    PokéAPI chains are species-level, so a regional evolution like
    Galarian Meowth -> Perrserker shows up as the species edge meowth -> perrserker.
    The giveaway is `base_form` in the evolution details: when EVERY path into a
    child names a regional `base_form` (no default-form path), record it so the
    edge can later be re-pointed from the base species to the regional node."""
    sp = node["species"]["name"]
    if parent is None:
        roots.add(sp)
    else:
        edges[sp] = parent  # each species has exactly one pre-evolution
    for child in node["evolves_to"]:
        bfs = [d.get("base_form") for d in child["evolution_details"]]
        if bfs and all(b is not None for b in bfs):
            base_forms[child["species"]["name"]] = bfs[0]["name"]
        walk_chain(child, sp, edges, roots, base_forms)


def chain_species(node, out):
    """Collect every species name in an evolution chain (the whole family)."""
    out.add(node["species"]["name"])
    for child in node["evolves_to"]:
        chain_species(child, out)


# --------------------------------------------------------------------------- #
# main build
# --------------------------------------------------------------------------- #
def build(api, lo, hi, art=False, families=False):
    species = {}        # slug -> {dex, label, type, sprite, varieties}
    evo_parent = {}     # species slug -> pre-evolution species slug
    evo_base_form = {}  # species slug -> regional form it actually evolves from
    chain_roots = set()
    report = []         # rows for forms_report.csv

    # ---- discover scope ----
    # Seed with the dex range, collect each seed's evolution-chain URL.
    scope = set()       # species slugs to emit
    chain_urls = set()
    for dex in range(lo, hi + 1):
        sp = api.get(f"pokemon-species/{dex}")
        scope.add(sp["name"])
        chain_urls.add(sp["evolution_chain"]["url"])

    # With --families, widen the scope to every species in those chains — so
    # cross-generation relatives come along now (Onix's Steelix, Zubat's Crobat,
    # Eevee's later eeveelutions, baby pre-evolutions, ...) instead of later.
    if families:
        for url in chain_urls:
            chain_species(api.get(url)["chain"], scope)

    # ---- fetch species data + evolution edges for everything in scope ----
    walked = set()
    for slug in sorted(scope):
        sp = api.get(f"pokemon-species/{slug}")
        default = next(v["pokemon"]["name"] for v in sp["varieties"] if v["is_default"])
        ptype, sprite = pokemon_type_and_sprite(api, default)
        species[slug] = {
            "dex": sp["id"], "label": titleize(slug), "type": ptype,
            "sprite": sprite, "varieties": sp["varieties"],
        }
        url = sp["evolution_chain"]["url"]
        if url not in walked:
            walked.add(url)
            walk_chain(api.get(url)["chain"], None, evo_parent, chain_roots, evo_base_form)
        print(f"  [{sp['id']:>4}] {slug}", file=sys.stderr)

    in_scope = set(species)

    # ---- build the node rows ----
    nodes = []          # list of dicts keyed by COLS
    region_node = {}    # (species_slug, region) -> regional node id, for evo pairing

    def add(**row):
        nodes.append({c: row.get(c, "") for c in COLS})

    # ---- classify non-default varieties & plan the regional nodes ----
    # Done before the species nodes so a species can be parented to a regional node
    # (Galarian Meowth -> Perrserker).
    variety_jobs = []     # (base_slug, variety_name, kind, region)
    regional_groups = {}  # (base_slug, region) -> [variety_name, ...] (in order)
    for slug, s in species.items():
        for v in s["varieties"]:
            name = v["pokemon"]["name"]
            if v["is_default"]:
                continue
            kind, region = classify_variety(name, slug)
            variety_jobs.append((slug, name, kind, region))
            if kind == "regional":
                regional_groups.setdefault((slug, region), []).append(name)

    # One regional node per (species, region). A lone regional form keeps its own
    # id (vulpix-alola). Several coordinate breeds of a single *non-evolving* form
    # — Paldean Tauros's Combat/Blaze/Aqua — collapse into ONE node (id like
    # 'tauros-paldea') whose extra breed sprites ride along in `forms`, since they
    # share a parent and have no lineage of their own.
    form_to_region_node = {}   # variety name -> its regional node id
    for (slug, region), members in regional_groups.items():
        nid = members[0] if len(members) == 1 else f"{slug}-{region}"
        region_node[(slug, region)] = nid
        for m in members:
            form_to_region_node[m] = nid

    # ---- species nodes ----
    # parent priority: a regional source form (Galarian Meowth -> Perrserker) wins
    # over the species-level pre-evo; an out-of-scope pre-evo leaves a root.
    for slug, s in species.items():
        bf = evo_base_form.get(slug)
        if bf and bf in form_to_region_node:
            parent = form_to_region_node[bf]
        else:
            parent = evo_parent.get(slug, "")
            if parent not in in_scope:
                parent = ""  # base stage, or pre-evo in another generation
        add(id=slug, label=s["label"], type=s["type"], parent=parent,
            kind="pokemon", dex=str(s["dex"]))

    node_by_id = {n["id"]: n for n in nodes}

    for base_slug, name, kind, region in variety_jobs:
        base = species[base_slug]
        base_node = node_by_id[base_slug]

        if kind in ("mega", "gmax"):
            ptype, sprite = pokemon_type_and_sprite(api, name, art=art)
            add(id=name, label=form_label(kind, region, base["label"], name, base_slug),
                type=ptype, parent=base_slug, kind="pokemon", sprite=sprite)
            report.append([base_slug, name, kind, ptype, sprite, "separate child node"])

        elif kind == "ultra":
            # Ultra Burst form -> a separate child node off the base (like a Mega).
            ptype, sprite = pokemon_type_and_sprite(api, name, art=art)
            add(id=name, label=f"Ultra {base['label']}", type=ptype,
                parent=base_slug, kind="pokemon", sprite=sprite)
            report.append([base_slug, name, "ultra", ptype, sprite, "separate child node (Ultra Burst)"])

        elif kind == "primal":
            # Ancient form -> it becomes the ANCESTOR: it inherits the base's parent,
            # and the standard form is re-parented to descend from it (reverse of mega).
            ptype, sprite = pokemon_type_and_sprite(api, name, art=art)
            add(id=name, label=f"Primal {base['label']}", type=ptype,
                parent=base_node["parent"], kind="pokemon", sprite=sprite)
            base_node["parent"] = name
            report.append([base_slug, name, "primal", ptype, sprite,
                           f"ancestral node; {base_slug} now descends from it"])

        elif kind == "origin":
            # Origin Forme -> ancestral node; the standard/Altered form descends from it.
            ptype, sprite = pokemon_type_and_sprite(api, name, art=art)
            add(id=name, label=f"Origin {base['label']}", type=ptype,
                parent=base_node["parent"], kind="pokemon", sprite=sprite)
            base_node["parent"] = name
            report.append([base_slug, name, "origin", ptype, sprite,
                           f"ancestral node; {base_slug} now descends from it"])

        elif kind == "therian":
            # Therian Forme -> ancestral node (the genie's true form revealed by the
            # Reveal Glass); the Incarnate/standard form descends from it, like Origin.
            ptype, sprite = pokemon_type_and_sprite(api, name, art=art)
            add(id=name, label=f"Therian {base['label']}", type=ptype,
                parent=base_node["parent"], kind="pokemon", sprite=sprite)
            base_node["parent"] = name
            report.append([base_slug, name, "therian", ptype, sprite,
                           f"ancestral node; {base_slug} now descends from it"])

        elif kind == "skip":
            reason = "Totem size variant" if "totem" in name.split("-") else "cosmetic/promo form"
            report.append([base_slug, name, "skip", "", "", f"skipped ({reason})"])

        elif kind == "regional":
            continue  # regionals are built as grouped nodes after this loop

        elif kind == "fusion":
            ptype, sprite = pokemon_type_and_sprite(api, name, art=art)
            partner = FUSION_PARTNERS[name]
            add(id=name, label=FUSION_LABELS.get(name, titleize(name)), type=ptype, parent=base_slug,
                kind="pokemon", sprite=sprite,
                fusion_parent=(partner if partner in in_scope else ""))
            note = f"fusion node; second parent={partner}" + (
                "" if partner in in_scope else " (out of scope — dashed edge omitted)")
            report.append([base_slug, name, kind, ptype, sprite, note])

        else:  # 'other' -> fold the sprite into the base species node
            _, sprite = pokemon_type_and_sprite(api, name, art=art)
            if sprite:
                existing = [x for x in base_node["forms"].split("|") if x]
                existing.append(sprite)
                base_node["forms"] = "|".join(existing)
            report.append([base_slug, name, "other", "", sprite, "sprite folded into base node"])

    # ---- regional nodes (one per species+region, breeds merged) ----
    for (slug, region), members in regional_groups.items():
        base = species[slug]
        node_id = region_node[(slug, region)]
        ptype, sprite = pokemon_type_and_sprite(api, members[0], art=art)  # primary breed
        extra = []
        for m in members[1:]:                                            # extra breed sprites
            _, s2 = pokemon_type_and_sprite(api, m, art=art)
            if s2:
                extra.append(s2)
        # merged node drops the per-breed qualifier ("Paldean Tauros"); a lone form
        # keeps its full label ("Alolan Vulpix", "Galarian Darmanitan").
        label = (form_label("regional", region, base["label"], members[0], slug)
                 if len(members) == 1 else f"{REGIONS[region]} {base['label']}")
        # Parent priority:
        #   1. the pre-evolution's SAME-region node (Vulpix-Alola -> Ninetales-Alola)
        #   2. else the regular pre-evolution itself, when the line has no regional
        #      pre-evo (Cubone -> Alolan Marowak, Pikachu -> Alolan Raichu) — this is
        #      the actual in-game evolution and ties the form to the Kantonian line
        #   3. else a root to attach by hand (base-stage regional forms)
        pre = evo_parent.get(slug, "")
        reg_parent = region_node.get((pre, region), "")
        via = "regional pre-evo"
        if not reg_parent and pre in in_scope:
            reg_parent, via = pre, "regular pre-evo (no regional pre-evo)"
        where = f"parent={reg_parent} via {via}" if reg_parent else "ROOT — attach by hand"
        add(id=node_id, label=label, type=ptype, parent=reg_parent,
            kind="pokemon", sprite=sprite, forms="|".join(extra))
        note = (f"regional node ({where})" if len(members) == 1
                else f"merged {len(members)} breeds into one node '{node_id}' ({where})")
        report.append([slug, "|".join(members), "regional", ptype, sprite, note])

    return nodes, report


def write_csv(path, header, rows):
    os.makedirs(os.path.dirname(os.path.abspath(path)) or ".", exist_ok=True)
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(header)
        w.writerows(rows)


def parse_gen(spec):
    """'1' -> (1,1); '1-3' -> (1,3)."""
    if "-" in spec:
        a, b = spec.split("-", 1)
        return int(a), int(b)
    return int(spec), int(spec)


def main():
    ap = argparse.ArgumentParser(description="Generate a Poképhylo backbone CSV from PokéAPI.")
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--gen", default="1", help="generation or range, e.g. '1' or '1-3' (default: 1)")
    g.add_argument("--all", action="store_true", help="whole National Dex (1-1025)")
    ap.add_argument("--out", default="nodes.csv", help="output CSV (default: nodes.csv)")
    ap.add_argument("--report", default="forms_report.csv",
                    help="form-handling report CSV (default: forms_report.csv)")
    ap.add_argument("--cache-dir", default="data/api_cache",
                    help="where to cache PokéAPI responses (default: data/api_cache)")
    ap.add_argument("--delay", type=float, default=0.05,
                    help="seconds to pause after each *live* fetch (default: 0.05)")
    ap.add_argument("--art", action="store_true",
                    help="emit high-res official-artwork URLs for form sprites "
                         "(pair with the official-artwork --url-template + --max-sprite-px "
                         "when rendering). Default: pixel sprites.")
    ap.add_argument("--families", action="store_true",
                    help="widen scope to every species in the selected dex range's "
                         "evolution chains — pulls in cross-gen relatives (Onix's "
                         "Steelix, baby pre-evos, later eeveelutions, ...).")
    a = ap.parse_args()

    if a.all:
        lo, hi = 1, 1025
    else:
        if a.gen.isdigit() and int(a.gen) in GEN_RANGES and "-" not in a.gen:
            lo, hi = GEN_RANGES[int(a.gen)]
        else:
            g_lo, g_hi = parse_gen(a.gen)
            lo, hi = GEN_RANGES[g_lo][0], GEN_RANGES[g_hi][1]

    print(f"Building backbone for dex {lo}-{hi} (cache: {a.cache_dir}"
          f"{', official art' if a.art else ''}{', evo families' if a.families else ''})",
          file=sys.stderr)
    api = Api(a.cache_dir, delay=a.delay)
    nodes, report = build(api, lo, hi, art=a.art, families=a.families)

    write_csv(a.out, COLS, [[n[c] for c in COLS] for n in nodes])
    write_csv(a.report, ["base_species", "form", "classification", "type", "sprite", "handling"],
              report)

    roots = [n for n in nodes if not n["parent"]]
    conns = [n for n in nodes if n["kind"] == "connector"]
    print(f"\nWrote {a.out}: {len(nodes)} nodes "
          f"({len(roots)} roots to attach, {len(conns)} connectors).", file=sys.stderr)
    print(f"Wrote {a.report}: {len(report)} non-default forms handled.", file=sys.stderr)
    print("Next: open nodes.csv in tools/tree_editor.html, add clade connectors, "
          "and attach the roots.", file=sys.stderr)


if __name__ == "__main__":
    main()
