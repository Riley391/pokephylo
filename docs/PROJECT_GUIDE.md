# Building the Full Pokémon Phylogenetic Tree — Project Guide

You already have the rendering pipeline done (`build_tree3.py`: parent-child CSV →
styled, bottom-up tree with web-fetched sprites). What's left is **filling the tree**.
That work splits into three tracks:

- **A. Decide the relationships** — the creative/research core, and the real bulk of the effort.
- **B. Get the data into the CSV** — mostly automatable.
- **C. Render, validate, and polish at scale** — iterative.

The single most useful mindset: **don't try to do all ~1025 Pokémon at once.** Build one
complete sub-tree (Gen 1 is the natural choice — 151 nodes), get the whole pipeline and
your methodology working end to end, then add a generation at a time. You'll have something
presentable at every step instead of a multi-month all-or-nothing slog.

---

## Phase 0 — Lock these decisions first

Write the answers down somewhere (a `METHODOLOGY.md`); you'll make thousands of small calls
later and they need to stay consistent.

- [ ] **Scope.** Start at Gen 1 (151). Final target: all gens, or stop at a generation you like?
- [ ] **What "related" means.** This is a *fan* phylogeny, so you choose the rule. Three common bases:
  - *Design/morphology* — group by what they look like / are based on (mammal, bird, reptile, plant, mineral…). Most defensible, most work.
  - *Lore/canon* — use in-game lore (e.g. Mew as the ancestor of most species, fossil Pokémon early, baby Pokémon as juveniles).
  - *Hybrid* — morphology for structure, lore for the basal/root decisions. Most fan trees do this.
- [ ] **How to treat evolution stages.** You want every stage as its own visible node (Bulbasaur *and* Ivysaur *and* Venusaur), so in-game evolution becomes literal parent→child edges. (Note: the academic paper below did the opposite — final stages only — so adapt, don't copy it wholesale.)
- [ ] **How to treat regional forms / megas / alternate forms.** Subspecies (same node), separate nodes, or excluded? Pick a rule now.
- [ ] **Sprite source.** Pixel (default, ~1 MB whole dex) or official art (`--max-sprite-px 160`, ~21 MB).
- [ ] **Layout.** For one huge tree, `--rankdir LR` (left-to-right) reads far better than bottom-up at scale. Decide your single root node (a "Proto-Mon", or Mew per lore).

---

## Phase 1 — Research & prior art

You don't have to invent the relationships from scratch. Stand on existing work, then diverge
where you disagree. Worth reading before you start grouping:

- **Shelomi, Richards, Li & Okido (2012), "A Phylogeny and Evolutionary History of the Pokémon"**
  (*Annals of Improbable Research*). The serious-but-tongue-in-cheek academic attempt: they
  scored morphological characters and ran an actual cladistic analysis on 646 Pokémon. Best
  reference for a *methodology* (how to define and score traits). URL in References.
- **Reddit "Tree of Life" (u/TheVomcher, building on u/anivasiq).** A complete fan tree up
  through Gen 8 DLC including legendaries and forms, with lore baked in (Mew as ur-ancestor).
  This is the closest thing to what you're making — use it as a sanity-check and a source of
  ideas, not a thing to copy.
- **The `poke-phylogeny` Tumblr project.** A good model for the *incremental* approach — build
  and share sub-trees, then graft them together.

**Output of this phase:** a short list of your top-level **clades** — these become your
connector nodes. Something like: mammalian, avian, reptilian/amphibian, aquatic/fish,
insectoid, plant/fungal, mineral/inanimate, draconic, and a basal "divine"/legendary group.
Decide what sits at the very root.

---

## Phase 2 — Get the canonical data (automate this)

Don't hand-type 1025 names, dex numbers, and types. Pull them from **PokéAPI** (same project
your sprites come from). The endpoints you need:

- `…/api/v2/pokemon-species?limit=100000` — every species, with its National Dex id.
- `…/api/v2/evolution-chain/{id}` — the canonical evolution lines, nested.
- `…/api/v2/pokemon/{id}` — types (for your `type` column / colors).

**The big win:** in-game evolution chains *are* parent-child edges. A script can walk every
evolution chain and emit CSV rows automatically — Charmander→Charmeleon→Charizard fills itself
in. That covers the large majority of your edges for free, leaving you to hand-author only:

1. the **base-stage → clade** links (which clade does the Charmander line belong to?), and
2. the **clade → clade** nesting (the actual creative phylogeny work).

Use the PokéAPI **species slug** (e.g. `charmander`) as your CSV `id` everywhere, so ids, dex
numbers, and sprites all line up automatically.

> Note: `pokeapi.co` is the live API; there's also a full JSON mirror on GitHub
> (`PokeAPI/api-data`) if you prefer pulling from there. Be polite to the API — cache results
> to a local file so you only fetch once (same principle as your sprite cache).

---

## Phase 3 — Build the CSV in layers

Build it in this order so the tree is always renderable:

1. **Backbone (auto).** Generate a node for every Pokémon with `parent` = its pre-evolution.
   Base-stage Pokémon have a blank parent for now. Fill `dex` from the species id; leave
   `kind` = `pokemon`.
2. **Connector nodes.** Add your clade nodes from Phase 1 (`kind=connector`, blank dex/sprite)
   plus one root node.
3. **Attach base stages.** Set each base-stage Pokémon's `parent` to its clade connector.
4. **Nest the clades.** Set each connector's `parent` to its parent clade, up to the root.
   This is the heart of the project — go clade by clade.

Work in chunks (one generation, or one clade, at a time) and **render after every chunk** so
mistakes surface immediately while they're easy to find.

---

## Phase 4 — Validate as you scale

At 1000+ rows, a few failure modes get common. Catch them with a quick validation pass before
each render:

- [ ] **Orphan parents** — a `parent` id that doesn't exist (usually a typo).
- [ ] **Cycles** — A is an ancestor of B which is an ancestor of A (Graphviz will still draw
      something, but it's wrong).
- [ ] **Stray roots** — more nodes than expected with a blank parent (a lineage you forgot to attach).
- [ ] **Missing sprites** — a `dex` that doesn't resolve (the script already warns and falls back).

A ~30-line `validate.py` can check all of these and print a clean report. Highly recommended
once you're past a couple hundred nodes.

---

## Phase 5 — Render, tune, and polish

Render command for the full tree:

```bash
python build_tree3.py nodes.csv full_tree --rankdir LR --max-sprite-px 160
```

Tuning levers as it gets big:

- **`--rankdir LR`** — sideways is the readable orientation for a wide tree.
- **`ranksep` / `nodesep`** (top of the script) — increase to reduce crowding; decrease to
  compact a sprawling tree.
- **Generations not lining up?** You can add Graphviz `rank=same` constraints to force all
  Pokémon of a given evolutionary depth onto the same level. (Ask if you want this added.)
- **Big-canvas gotcha** — at full size a PNG can exceed viewer limits. Prefer the **SVG**
  output (vector, no pixel ceiling); only rasterize to PNG for a specific poster size.
- **Final polish** — open the self-contained SVG in Inkscape for any by-hand nudges, then
  export your final image.

---

## Phase 6 — Define "done"

You're finished when: all target generations are in; the tree is a single connected component
with one root; `validate.py` reports zero errors; and the layout looks the way you want. Then
export the final SVG (and a high-res PNG if you want a print).

---

## Suggested order (so it stays motivating)

1. Write `METHODOLOGY.md` (Phase 0–1).
2. Build the **data-fetch + backbone-generator** script → auto-produce a Gen 1 CSV.
3. Hand-author Gen 1 clades + root; render; iterate until you love it.
4. Add `validate.py`.
5. Add one generation at a time, rendering and validating each round.
6. Final full render + polish.

---

## References

- Shelomi et al., *A Phylogeny and Evolutionary History of the Pokémon* (2012): https://improbable.com/airchives/paperair/volume18/v18i4/Phylogeny-Pokemon.pdf
- Nintendo World Report feature on the above: http://www.nintendoworldreport.com/feature/52751/the-pokemon-phylogeny
- Fan "Tree of Life" coverage (u/TheVomcher): https://nintendosoup.com/random-heres-a-fan-made-evolutionary-tree-of-life-for-all-pokemon-up-to-generation-8s-dlc/
- poke-phylogeny project: https://poke-phylogeny.tumblr.com/
- PokéAPI docs: https://pokeapi.co/docs/v2
