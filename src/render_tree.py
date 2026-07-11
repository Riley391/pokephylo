#!/usr/bin/env python3
"""
Build an aesthetically styled Pokemon phylogenetic tree from a parent-child CSV.

CSV columns:  id, label, type, parent, kind, dex, sprite, forms, fusion_parent
  - id:            unique key for the node
  - label:         display name
  - type:          drives node color (see TYPE_COLORS); ignored for connectors
  - parent:        id of the single parent node (blank for the root)
  - kind:          'pokemon' (default) or 'connector' (structural junction)
  - dex:           National Dex number -> sprite auto-fetched from the web and cached
  - sprite:        a local filename OR a full http(s) URL (overrides dex if both given)
  - forms:         (optional) extra sprite URLs/filenames, pipe-separated; shown as
                   additional sprites in the SAME node, after the primary one. Used
                   for multi-form species (e.g. Rotom's appliances all in one node).
  - fusion_parent: (optional) id of a SECOND parent; drawn as a dashed "fusion" edge
                   in addition to the normal parent edge (e.g. Kyurem-Black <- Zekrom).
  - sci:           (optional) scientific name; the matching prefix of `label` is
                   italicized in the render (taxonomic convention), e.g. label
                   "Felidae (Cats)" + sci "Felidae" -> *Felidae* (Cats).

Sprite resolution for a pokemon node, in order:
  1. sprite is a URL          -> fetch + cache
  2. sprite is a filename     -> sprites/<filename>
  3. dex is set               -> fetch + cache from SPRITE_URL_TEMPLATE
  4. none of the above        -> name-only box (graceful)
A requested-but-unavailable sprite warns and falls back to a name-only box.

Usage:
  python build_tree3.py [nodes.csv] [out_basename]
      [--rankdir BT|TB|LR|RL] [--sprites-dir sprites] [--cache-dir sprite_cache]
      [--url-template URL] [--no-embed]

Outputs: <out>.svg (self-contained by default) and <out>.png
"""

import argparse
import base64
import csv
import hashlib
import os
import re
import sys
import urllib.request
from graphviz import Digraph

TYPE_COLORS = {
    "normal": "#A8A77A", "fire": "#EE8130", "water": "#6390F0", "electric": "#F7D02C",
    "grass": "#7AC74C", "ice": "#96D9D6", "fighting": "#C22E28", "poison": "#A33EA1",
    "ground": "#E2BF65", "flying": "#A98FF3", "psychic": "#F95587", "bug": "#A6B91A",
    "rock": "#B6A136", "ghost": "#735797", "dragon": "#6F35FC", "dark": "#705746",
    "steel": "#B7B7CE", "fairy": "#D685AD",
}
DEFAULT_COLOR = "#9DA0A8"
CONN_FILL, CONN_BORDER, CONN_TEXT = "#F0F1F4", "#B6BCC8", "#5A6472"
FUSION_EDGE_COLOR = "#C58BD0"   # dashed second-parent (fusion) edges
SPRITE_BOX = 60

# Pixel sprites by dex number. For high-res official art, swap to:
# .../sprites/pokemon/other/official-artwork/{id}.png
SPRITE_URL_TEMPLATE = (
    "https://raw.githubusercontent.com/PokeAPI/sprites/master/sprites/pokemon/{id}.png"
)


def text_color_for(hex_color: str) -> str:
    h = hex_color.lstrip("#")
    r, g, b = (int(h[i:i + 2], 16) for i in (0, 2, 4))
    return "#1a1a1a" if (0.299 * r + 0.587 * g + 0.114 * b) / 255 > 0.6 else "#ffffff"


def esc(s: str) -> str:
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def label_markup(n) -> str:
    """HTML-label fragment for a node's caption, italicizing the scientific-name
    prefix (taxonomic convention). 'Felidae (Cats)' with sci 'Felidae' becomes
    <I>Felidae</I> (Cats); 'Homo sapiens' becomes fully italic; plain common
    names stay roman."""
    label = n["label"]
    sci = n.get("sci", "")
    if sci and label.startswith(sci):
        return f"<I>{esc(sci)}</I>{esc(label[len(sci):])}"
    return esc(label)


def sprite_html(paths, label_html: str, fontcolor: str) -> str:
    """One node label: a row of one-or-more sprites above the caption. Passing a
    single path renders exactly as before; multiple paths (a multi-form species)
    sit side by side. `label_html` is a pre-built HTML fragment (see label_markup)."""
    cells = "".join(
        f'<TD FIXEDSIZE="TRUE" WIDTH="{SPRITE_BOX}" HEIGHT="{SPRITE_BOX}">'
        f'<IMG SCALE="TRUE" SRC="{p}"/></TD>'
        for p in paths
    )
    span = len(paths)
    return (
        "<"
        '<TABLE BORDER="0" CELLBORDER="0" CELLSPACING="0" CELLPADDING="3">'
        f"<TR>{cells}</TR>"
        f'<TR><TD COLSPAN="{span}"><FONT COLOR="{fontcolor}" POINT-SIZE="13">'
        f"{label_html}</FONT></TD></TR>"
        "</TABLE>>"
    )


def fetch_to_cache(url: str, cache_dir: str, cache_name: str = None, max_px: int = 0):
    """Download `url` once into `cache_dir`. If max_px > 0 and the image is larger
    than that on its longest side, downscale + optimize before caching (cuts disk
    use ~10x for high-res art; never enlarges, so small pixel sprites are untouched)."""
    os.makedirs(cache_dir, exist_ok=True)
    if not cache_name:
        cache_name = hashlib.md5(url.encode()).hexdigest()[:16] + ".png"
    dest = os.path.join(cache_dir, cache_name)
    if os.path.isfile(dest):          # already cached -> no re-download
        return dest
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "pokephylo/1.0"})
        with urllib.request.urlopen(req, timeout=30) as r:
            data = r.read()
        if max_px:
            import io
            from PIL import Image
            im = Image.open(io.BytesIO(data))
            if max(im.size) > max_px:
                im = im.convert("RGBA")
                im.thumbnail((max_px, max_px))
                im.save(dest, format="PNG", optimize=True)
                print(f"  fetched + shrank {url} -> {dest} ({im.size[0]}px)")
                return dest
        with open(dest, "wb") as f:   # store raw (small enough, or no cap set)
            f.write(data)
        print(f"  fetched {url} -> {dest}")
        return dest
    except Exception as e:
        print(f"  ! failed to fetch {url}: {e}", file=sys.stderr)
        return None


def resolve_sprite(n, sprites_dir, cache_dir, url_template, max_px):
    """Return (local_path_or_None, was_requested).

    Paths are returned ABSOLUTE: Graphviz runs `dot` from the output file's
    directory, so a relative sprite path would break whenever the output and
    the sprite cache live in different folders. Absolute paths are robust.
    """
    s = n["sprite"]
    if s.startswith("http://") or s.startswith("https://"):
        p = fetch_to_cache(s, cache_dir, max_px=max_px)
        return (os.path.abspath(p) if p else None), True
    if s:
        p = os.path.join(sprites_dir, s)
        return (os.path.abspath(p) if os.path.isfile(p) else None), True
    if n["dex"]:
        url = url_template.format(id=n["dex"])
        p = fetch_to_cache(url, cache_dir, f"dex-{n['dex']}.png", max_px=max_px)
        return (os.path.abspath(p) if p else None), True
    return None, False


def resolve_sprites(n, sprites_dir, cache_dir, url_template, max_px):
    """Resolve the primary sprite plus any `forms` extras into an ordered list of
    absolute paths. Returns (paths, was_requested). `was_requested` reflects the
    primary sprite (so a node that asked for one but got none still warns)."""
    paths = []
    primary, requested = resolve_sprite(n, sprites_dir, cache_dir, url_template, max_px)
    if primary:
        paths.append(primary)
    for ref in (n.get("forms") or "").split("|"):
        ref = ref.strip()
        if not ref:
            continue
        if ref.startswith("http://") or ref.startswith("https://"):
            p = fetch_to_cache(ref, cache_dir, max_px=max_px)
        else:
            cand = os.path.join(sprites_dir, ref)
            p = cand if os.path.isfile(cand) else None
        if p:
            paths.append(os.path.abspath(p))
        else:
            print(f"  ! form sprite unavailable for '{n['id']}': {ref}", file=sys.stderr)
    return paths, requested


def load_nodes(path):
    out = []
    with open(path, newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            out.append({
                "id": row["id"].strip(),
                "label": row["label"].strip(),
                "type": row.get("type", "").strip().lower(),
                "parent": row.get("parent", "").strip(),
                "kind": (row.get("kind", "") or "pokemon").strip().lower(),
                "dex": row.get("dex", "").strip(),
                "sprite": row.get("sprite", "").strip(),
                "forms": row.get("forms", "").strip(),
                "fusion_parent": row.get("fusion_parent", "").strip(),
                "sci": row.get("sci", "").strip(),
                "ord": row.get("ord", "").strip(),
            })
    # honour explicit sibling ordering: a stable sort by "ord" (default 0) reorders
    # each parent's child edges (dot lays siblings out in edge-declaration order).
    out.sort(key=lambda n: int(n["ord"] or 0))
    return out


def build(nodes, out_base, rankdir, sprites_dir, cache_dir, url_template, embed, max_px):
    g = Digraph("pokephylo", format="svg")
    g.attr(rankdir=rankdir, bgcolor="transparent", splines="spline",
           nodesep="0.35", ranksep="0.9", pad="0.4", fontname="Helvetica")
    g.attr("node", fontname="Helvetica", fontsize="14", penwidth="1.6",
           margin="0.16,0.10", height="0.45")
    g.attr("edge", color="#B9BEC8", penwidth="1.8", arrowhead="none")

    for n in nodes:
        if n["kind"] == "connector":
            # HTML label so the scientific name italicizes; common name stays roman.
            clabel = f'<<FONT COLOR="{CONN_TEXT}" POINT-SIZE="12">{label_markup(n)}</FONT>>'
            g.node(n["id"], label=clabel, shape="ellipse", style="filled,dashed",
                   fillcolor=CONN_FILL, color=CONN_BORDER,
                   fontname="Helvetica", penwidth="1.3")
            continue

        fill = TYPE_COLORS.get(n["type"], DEFAULT_COLOR)
        fontcolor = text_color_for(fill)
        paths, requested = resolve_sprites(n, sprites_dir, cache_dir, url_template, max_px)

        if paths:
            g.node(n["id"], label=sprite_html(paths, label_markup(n), fontcolor),
                   shape="box", style="rounded,filled", fillcolor=fill, color=fill)
        else:
            if requested:
                print(f"  ! sprite unavailable for '{n['id']}' (name-only)",
                      file=sys.stderr)
            box = f'<<FONT COLOR="{fontcolor}">{label_markup(n)}</FONT>>'
            g.node(n["id"], label=box, shape="box", style="rounded,filled",
                   fillcolor=fill, color=fill)

    ids = {n["id"] for n in nodes}
    for n in nodes:
        if n["parent"]:
            if n["parent"] not in ids:
                print(f"  ! '{n['id']}' has unknown parent '{n['parent']}'", file=sys.stderr)
                continue
            g.edge(n["parent"], n["id"])

    # Fusion edges: a dashed second-parent link (e.g. Kyurem-Black <- Zekrom),
    # drawn on top of the normal evolution edge. constraint=false keeps it from
    # distorting the main tree's rank layout.
    for n in nodes:
        fp = n.get("fusion_parent")
        if fp:
            if fp not in ids:
                print(f"  ! '{n['id']}' has unknown fusion_parent '{fp}'", file=sys.stderr)
                continue
            g.edge(fp, n["id"], style="dashed", color=FUSION_EDGE_COLOR,
                   penwidth="1.6", constraint="false")

    g.render(out_base, cleanup=True)
    g.format = "png"
    g.render(out_base, cleanup=True)
    if embed:
        embed_svg_images(out_base + ".svg")
    print(f"  wrote {out_base}.svg and {out_base}.png")


def embed_svg_images(svg_path):
    with open(svg_path, encoding="utf-8") as f:
        svg = f.read()
    base = os.path.dirname(os.path.abspath(svg_path))

    def repl(m):
        attr, path = m.group(1), m.group(2)
        if path.startswith("data:"):
            return m.group(0)
        full = path if os.path.isabs(path) else os.path.join(base, path)
        if not os.path.isfile(full):
            return m.group(0)
        with open(full, "rb") as fh:
            b64 = base64.b64encode(fh.read()).decode("ascii")
        return f'{attr}="data:image/png;base64,{b64}"'

    svg = re.sub(r'(xlink:href|href)="([^"]+\.png)"', repl, svg)
    with open(svg_path, "w", encoding="utf-8") as f:
        f.write(svg)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("csv", nargs="?", default="nodes.csv")
    ap.add_argument("out", nargs="?", default="pokemon_tree")
    ap.add_argument("--rankdir", default="BT", choices=["BT", "TB", "LR", "RL"],
                    help="BT = bottom-up (default), TB = top-down, LR/RL = sideways")
    ap.add_argument("--sprites-dir", default="sprites")
    ap.add_argument("--cache-dir", default="sprite_cache")
    ap.add_argument("--url-template", default=SPRITE_URL_TEMPLATE)
    ap.add_argument("--max-sprite-px", type=int, default=0,
                    help="cap cached sprite size on its longest side (e.g. 160). "
                         "0 = store as downloaded. Recommended ~160 for official art.")
    ap.add_argument("--no-embed", action="store_true")
    a = ap.parse_args()
    build(load_nodes(a.csv), a.out, a.rankdir, a.sprites_dir, a.cache_dir,
          a.url_template, embed=not a.no_embed, max_px=a.max_sprite_px)
