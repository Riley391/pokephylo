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

- [ ] `tools/build_backbone.py` — pull the species list, types, dex numbers, and canonical
      evolution chains from [PokéAPI](https://pokeapi.co) and emit a ready-to-edit CSV, so only
      the creative clade-nesting is left to do by hand.
- [ ] `tools/validate.py` — standalone CLI validator (the browser tool already validates live).
- [ ] optional `rank=same` constraints to align evolutionary "generations" by depth.

## Notes on sprites & IP

Sprites are fetched from the community [PokéAPI sprite repository](https://github.com/PokeAPI/sprites).
Pokémon and their sprites are © Nintendo / Game Freak / The Pokémon Company. This toolkit is an
unofficial, non-commercial fan project; use the generated images accordingly.

See `docs/PROJECT_GUIDE.md` for the full workflow, prior art, and methodology.
