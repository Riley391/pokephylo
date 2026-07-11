# Poképhylo

A toolkit for building an aesthetically pleasing **phylogenetic tree of Pokémon** — a
fan-constructed "tree of life" where each Pokémon descends from a single parent (a
pre-evolution or a hypothesized common-ancestor *clade*), and parents can have many children.

It has two parts that share one file:

- **`src/render_tree.py`** — turns a parent-child CSV into a styled tree image (SVG + PNG),
  with type-colored nodes, sprites fetched automatically from the web by National Dex number,
  and dashed "clade" connector nodes for structural junctions.
- **`tools/tree_editor.html`** — a zero-dependency visual editor for that same CSV: form fields
  for every column, a live tree preview, and structural validation (duplicate ids, orphaned
  parents, cycles, stray roots). Open it in any browser.

The CSV is the single source of truth and the hand-off between the two: **edit in the browser
tool → export `nodes.csv` → render with the Python script.**

![sample tree](examples/sample_tree.png)

## Quick start

```bash
pip install -r requirements.txt          # needs the Graphviz system binary too (see below)

# render the bundled example
python src/render_tree.py examples/sample_nodes.csv out/my_tree

# open the editor
#   just open tools/tree_editor.html in a browser, or:
python -m http.server 8000   # then visit http://localhost:8000/tools/tree_editor.html
```

## Generating the backbone (PokéAPI → CSV)

Don't hand-type the canonical data. `tools/build_backbone.py` pulls every species,
its type, dex number, and the in-game evolution chains from [PokéAPI](https://pokeapi.co)
and emits a ready-to-edit CSV — so only the creative clade-nesting is left to do by hand.

```bash
python tools/build_backbone.py                         # Gen 1 (1–151), the default
python tools/build_backbone.py --gen 1-3 --out data/nodes.csv
python tools/build_backbone.py --all                   # whole National Dex
python tools/build_backbone.py --families              # + cross-gen relatives (see below)
python tools/build_backbone.py --art                   # use official artwork (see below)
```

### `--families`: include cross-generation relatives

A Gen-1 Pokémon's evolution family can spill into later generations — Onix evolves
into Steelix (Gen 2), Eevee gained new eeveelutions, and many Gen-1 species got
baby pre-evolutions (Pichu, Cleffa, …). `--families` widens the scope to **every
species in the selected range's evolution chains**, so those relatives come in now
instead of forcing a redo later. The baby pre-evos correctly become the new roots
of their lines (Pikachu descends from Pichu). The checked-in `data/gen1_backbone.csv`
is built with `--gen 1 --families --art`.

It emits two files: the backbone CSV, and a `forms_report.csv` logging how every
non-default form was handled. Form rules (configurable by editing the script):

- **Evolution chains** become literal `parent→child` edges (Charmander→Charmeleon→Charizard).
- **Base stages** are emitted with a blank `parent` (they show up as roots until you
  attach each lineage to a clade connector — that's the creative work left for you).
- **Regional forms** (Alolan/Galarian/…) → separate nodes with their own reconstructed
  evolution lines. Multiple coordinate breeds of a single non-evolving regional form
  (Paldean Tauros's Combat/Blaze/Aqua) merge into one multi-sprite node.
- **Mega / Gigantamax** → separate child nodes of their base species.
- **Other alternate forms** (cosmetic, type/stat variants) → folded into the base node
  as extra sprites (the `forms` column).
- **Fusion forms** (Kyurem-Black, …) → a node carrying `fusion_parent` (dashed edge).

PokéAPI responses are cached under `data/api_cache/`, so re-runs are instant and polite.
A ready-made Gen 1 backbone is checked in at `data/gen1_backbone.csv`.

### Official artwork instead of pixel sprites

Pixel sprites are tiny and a few are missing/inconsistent. To use the high-res
official artwork everywhere — without the full-size files eating disk — generate
with `--art` and render with the official-artwork template + a size cap. The
renderer **downscales and re-compresses each image as it caches it** (`--max-sprite-px`),
so the whole Gen 1 cache is only ~6 MB instead of ~70 MB:

```bash
# 1. backbone with official-art URLs for the form nodes
python tools/build_backbone.py --gen 1 --art --out data/gen1_backbone.csv

# 2. render — note the official-artwork --url-template and --max-sprite-px,
#    and a FRESH --cache-dir (dex sprites are cached by number, so reusing the
#    pixel cache would silently serve the old pixel images)
python src/render_tree.py data/gen1_backbone.csv out/gen1 \
    --rankdir LR --max-sprite-px 160 --cache-dir data/art_cache \
    --url-template "https://raw.githubusercontent.com/PokeAPI/sprites/master/sprites/pokemon/other/official-artwork/{id}.png"
```

Lower `--max-sprite-px` (e.g. 120) or pass `--no-embed` if you want a smaller SVG.
The checked-in `data/gen1_backbone.csv` already uses official-art URLs for its forms.

Graphviz needs its **system binary** in addition to the Python package:

- macOS: `brew install graphviz`
- Debian/Ubuntu: `sudo apt-get install graphviz`
- Windows: download from graphviz.org and add it to PATH

## The CSV format

| column   | meaning |
|----------|---------|
| `id`     | unique key (PokéAPI slug recommended, e.g. `charmander`) |
| `label`  | display name |
| `type`   | one of the 18 Pokémon types → node color (blank/ignored for connectors) |
| `parent` | `id` of the single parent (blank = root) |
| `kind`   | `pokemon` (default) or `connector` (a clade junction, not a species) |
| `dex`    | National Dex number → sprite auto-fetched and cached |
| `sprite` | optional override: a full URL or a local filename (takes priority over `dex`) |
| `forms`  | optional: extra sprite URLs/filenames, `\|`-separated → shown as additional sprites in the *same* node (multi-form species, e.g. Rotom's appliances) |
| `fusion_parent` | optional: id of a *second* parent → drawn as a dashed "fusion" edge on top of the normal edge (e.g. `kyurem-black` ← `zekrom`) |

The last two columns are optional; CSVs without them load exactly as before.

## Rendering options

```bash
python src/render_tree.py nodes.csv out/tree \
    --rankdir LR \              # BT (default, bottom-up) | TB | LR | RL
    --max-sprite-px 160 \       # cap cached sprite size (recommended for official art)
    --url-template "https://raw.githubusercontent.com/PokeAPI/sprites/master/sprites/pokemon/other/official-artwork/{id}.png" \
    --cache-dir data/sprite_cache \
    --no-embed                  # leave SVG referencing external sprites instead of inlining
```

Sprites are cached under `data/sprite_cache/` and downloaded only once each; the whole National
Dex is well under ~1 MB as pixel sprites (or ~15–20 MB as size-capped official art).

## Project layout

```
src/render_tree.py        the renderer (CSV -> SVG/PNG)
tools/tree_editor.html    the visual CSV editor (open in a browser)
docs/PROJECT_GUIDE.md     step-by-step guide to filling out the full tree
examples/                 sample CSV + rendered output
data/                     sprite cache (gitignored except a .gitkeep)
```

## Roadmap

- [x] `tools/build_backbone.py` — pull the species list, types, dex numbers, and canonical
      evolution chains from [PokéAPI](https://pokeapi.co) and emit a ready-to-edit CSV, so only
      the creative clade-nesting is left to do by hand.
- [ ] `tools/validate.py` — standalone CLI validator (the browser tool already validates live).
- [ ] optional `rank=same` constraints to align evolutionary "generations" by depth.

## Notes on sprites & IP

Sprites are fetched from the community [PokéAPI sprite repository](https://github.com/PokeAPI/sprites).
Pokémon and their sprites are © Nintendo / Game Freak / The Pokémon Company. This toolkit is an
unofficial, non-commercial fan project; use the generated images accordingly.

See `docs/PROJECT_GUIDE.md` for the full workflow, prior art, and methodology.
