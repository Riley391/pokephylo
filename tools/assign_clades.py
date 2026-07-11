#!/usr/bin/env python3
"""
First-pass clade assignment: sort each non-legendary lineage into its closest
real-world biological family, arranged as a NESTED tree of life, plus separate
non-biological clades for the inanimate/artificial Pokemon.

This is a *starting point* to refine by hand in tools/tree_editor.html — the
assignments below are one defensible reading; many Pokemon are chimeras, so the
ones marked in FLAGGED are genuine judgment calls worth a second look.

Input:  data/gen1_backbone.csv   (the generated backbone)
Output: data/gen1_tree.csv       (backbone + connectors + attachments)

Legendaries are intentionally left unattached (blank parent) for a separate plan.
"""

import csv
import os
import sys

COLS = ["id", "label", "type", "parent", "kind", "dex", "sprite", "forms", "fusion_parent", "sci", "ord"]

# Explicit sibling ordering: node id -> sort key (lower renders earlier among its
# siblings). Nodes without an entry default to 0 and keep their natural (CSV) order.
# Lets a bare Pokémon or connector be placed anywhere among its siblings, overriding
# the default "Pokémon-rows-before-connectors" behaviour. Both renderers honour it.
ORDER = {
    "kalos-trio": -1,   # Aequilibrium sits at the top of Genera Quarta (above Mew)
    "luminaria": -1,    # the Luminaries (sun & moon) lead Genera Secunda
    "superancients": -2,    # Genera Tertia order: Praeveteres (Superancients), then...
    "forces-of-nature": -1, # ...Vires Naturae (Forces of Nature), then Mineralia, then the cascade
    "genera-quinta": 1,     # Genera Septima (Guardian Deities) sorts LAST among Genera Sexta's children
    "agnatha": -2, "chondrichthyes": -1,   # basal vertebrates read Agnatha → Chondrichthyes → Osteichthyes
    "native-elements": -1,                 # Mineralia: native elements before compounds
    "non-silicata": -1,                    # within Composita: non-silicates (Strunz 2-4) before Silicata (9)
    "sulfides": -2, "halides": -1,         # within Non-silicata: Sulfides(2) → Halides(3) → Oxides(4)
    "mephitidae": -1,                      # Mephitidae is the basal family of Musteloidea — read first
}

# Override a node's display label (id -> label). For odd PokéAPI-derived labels.
RELABEL = {
    # PokéAPI splits Mega Tatsugiri into its three cosmetic form-flavors (curly/droopy/
    # stretchy); only the stretchy one has artwork, so the others auto-drop and it shows
    # alone as "Mega Tatsugiri STRETCHY". The flavor is cosmetic — collapse to plain name.
    "tatsugiri-stretchy-mega": "Mega Tatsugiri",
}

# --------------------------------------------------------------------------- #
# DESIGN DOCTRINE (load-bearing rules; don't re-litigate without reason)
# --------------------------------------------------------------------------- #
# * Place by DESIGN BASIS (the real animal/plant/etc. a Pokémon is drawn from),
#   never by battle TYPE.
# * CONVERGENT MOTIFS ARE NOT CLADES. A recurring design archetype that spans
#   different real families does NOT get its own family — each member goes to its
#   real animal. The clearest case: the "Pikaclones" / electric pouch mice. They
#   look alike but are different animals, so they scatter:
#       Pikachu/Plusle/Minun/Dedenne/Pawmi -> mice (Murini)
#       Pachirisu/Emolga                    -> squirrels (Sciuridae)
#       Togedemaru                          -> hedgehog (Erinaceidae)
#       Morpeko                             -> hamster (Cricetidae)
#   (We considered an "Electropursa" electric-mouse family and SKIPPED it — it
#   would only catch the mouse subset and fragment the motif.) Same logic kills
#   any "Electric"/"Fighting"/etc. type-based clade.
# * Judge by ESSENCE, not title: Manaphy BREEDS, so it's a clione in the bio tree,
#   not a sea-god; the lake trio are "Beings of Spirit," not "guardians."
# * Related lineages branch off the ANCESTRAL super-form (Primal/Origin), not the
#   standard form (e.g. Celebi <- Origin Dialga; Heatran/Regis <- Primal Groudon).
# --------------------------------------------------------------------------- #

# --------------------------------------------------------------------------- #
# The nested connector hierarchy: (id, scientific_name, common_name, parent).
# Either name may be "" — the display label is composed by label_for():
#   both -> "Felidae (Cats)" | sci only -> "Primates" | common only -> "Proto-Mon"
# One single root: 'luca'.
# --------------------------------------------------------------------------- #
CONNECTORS = [
    # MEW is the root of the tree — a Pokémon node from the backbone, not a connector.
    # Canon: "Mew is thought to be the ancestor of all Pokémon" / "its DNA contains the
    # genetic codes of all Pokémon." So all biological life hangs off Mew, and Mewtwo +
    # Ditto attach as direct clone-children (see LORE_PARENTS).
    # the four real (eukaryotic) kingdoms — actual related life, vs the conceptual
    # kingdoms (Mineralia/Numina/Exobiota) that stay as separate branches off Mew.
    ("biota", "Biota", "Living Things", "mew"),   # eukaryote supergroups (descended life)
    ("amorphea", "Amorphea", "Unikonts", "biota"),                 # Amoebozoa + Opisthokonta (vs the plant outgroup)
    ("opisthokonta", "Opisthokonta", "Animals & Fungi", "amorphea"),  # Animalia + Fungi are sisters (robust)
    ("animalia", "Animalia", "Animals", "opisthokonta"),
    ("plantae", "Plantae", "Plants", "biota"),
    # All Gen-1 plants are flowering plants. Higher ranks (mosses, ferns, conifers)
    # get inserted when a non-flowering plant Pokémon appears.
    ("angiospermae", "Angiospermae", "Flowering Plants", "plantae"),
    ("monocots", "Monocotyledonae", "Monocots", "angiospermae"),
    ("liliaceae", "Liliaceae", "Lilies", "monocots"),   # Petilil → Lilligant (petit-lily / lily-elegant)
    ("arecaceae", "Arecaceae", "Palms", "monocots"),
    ("eudicots", "Eudicotyledonae", "Eudicots", "angiospermae"),
    ("zygophyllaceae", "Zygophyllaceae", "Caltrops", "fabids"),   # Ferroseed/Ferrothorn (puncturevine — spiked caltrop seeds)
    # core-eudicot backbone: the Rosid vs Superasterid divide
    ("rosids", "Rosids", "Rose Group", "eudicots"),
    ("fabids", "Fabids", "Bean & Rose Group", "rosids"),               # Fabidae: Zygophyllaceae + Nodulifera + Malpighiales (vs the lone malvid Malvaceae)
    ("malvaceae", "Malvaceae", "Cotton & Mallows", "rosids"),   # Cottonee/Whimsicott (Gossypium = cotton) — the lone malvid
    # the nitrogen-fixing clade (Fabales+Rosales+Fagales) — real but formally unnamed,
    # so coined "Nodulifera" (nodule-bearers).
    ("nodulifera", "Nodulifera", "Nitrogen-fixing Clade", "fabids"),
    ("rosaceae", "Rosaceae", "Rose Family", "nodulifera"),
    ("rosoideae", "Rosoideae", "True Roses", "rosaceae"),              # Budew/Roserade (Rosa)
    ("amygdaloideae", "Amygdaloideae", "Cherries & Pomes", "rosaceae"),  # Cherubi/Cherrim (Prunus)
    ("fagaceae", "Fagaceae", "Oaks & Beeches", "nodulifera"),
    ("fabaceae", "Fabaceae", "Legumes & Kudzu", "nodulifera"),
    # Malpighiales — Rafflesiaceae (Oddish) + Clusiaceae (mangosteen, Bounsweet) both belong here.
    ("malpighiales", "Malpighiales", "Mangosteens & Corpse Flowers", "fabids"),
    ("rafflesiaceae", "Rafflesiaceae", "Corpse Flowers", "malpighiales"),
    ("clusiaceae", "Clusiaceae", "Mangosteens", "malpighiales"),   # Bounsweet/Steenee/Tsareena (Garcinia mangostana)
    ("superasterids", "Superasterids", "Aster Group & Allies", "eudicots"),
    ("caryophyllales", "Caryophyllales", "Pinks & Cacti", "superasterids"),
    ("cactaceae", "Cactaceae", "Cacti", "caryophyllales"),
    ("sarcophyta", "Sarcophyta", "Carnivorous Plants", "caryophyllales"),  # coined: non-core carnivorous clade — Nepenthaceae + Droseraceae (carnivory arose once)
    ("nepenthaceae", "Nepenthaceae", "Pitcher Plants", "sarcophyta"),
    ("asterids", "Asterids", "Daisy & Mint Group", "superasterids"),
    ("lamiids", "Lamiids", "Mint & Nightshade Group", "asterids"),   # Oleaceae + Solanaceae (vs the lone campanulid Asteraceae)
    # Mineralia = a kingdom of mineral-based LIFE (Geodude, Onix), sibling to Animalia
    # & Plantae — echoing Linnaeus's original three kingdoms (Animal/Vegetable/Mineral).
    # Descends from Mew but has no real-world analog (rock/silicon life, not objects).
    ("mineralia", "Mineralia", "Minerals", "groudon-primal"),   # mineral matter descends from the earth-shaper (beside Vulcania/Regigigas)
    # Mineralia is organized by the real mineral classes (Nickel–Strunz/Dana): the
    # classes are the "families." Open for Sulfides/Carbonates/Halides/Phosphates as
    # future mineral Pokémon arrive (Carbink/diamond, Gigalith, etc.).
    ("native-elements", "Elementa Nativa", "Native Elements", "mineralia"),  # Strunz 1 — uncombined
    ("composita", "Composita", "Compound Minerals", "mineralia"),     # element + anion
    ("non-silicata", "Binaria", "Binary Minerals", "composita"),  # Strunz 2-4: metal + a single simple anion (oxide/sulfide/halide)
    ("native-metals", "Metalla", "Native Metals", "native-elements"),
    ("ferrum", "Ferrum", "Iron", "native-metals"),          # Aron + Beldum (ferromagnetic iron)
    ("hydrargyrum", "Hydrargyrum", "Mercury", "native-metals"),  # Meltan/Melmetal (liquid metal that amalgamates)
    ("native-carbon", "Carbo", "Native Carbon", "native-elements"),     # carbon allotropes
    ("adamas", "Adamas", "Diamond", "native-carbon"),                   # Carbink/Diancie (crystalline carbon)
    ("anthracitum", "Anthracitum", "Coal", "native-carbon"),            # Rolycoly/Carkol/Coalossal (amorphous carbon)
    ("oxides", "Oxida", "Oxides", "non-silicata"),
    # simple oxides (one cation, e.g. ice H2O) vs multiple/complex oxides (two cations,
    # e.g. magnetite Fe3O4 — a spinel; Nosepass/lodestone)
    ("oxida-simplicia", "Oxida Simplicia", "Simple Oxides", "oxides"),
    ("oxida-multiplicia", "Oxida Multiplicia", "Multiple Oxides", "oxides"),
    ("nivalia", "Nivalia", "Snow Ice", "oxida-simplicia"),                 # frozen vapor (snow) — Cryogonal + glacial Avalugg
    ("nix", "Nix", "Snowflakes", "nivalia"),                       # Cryogonal (loose snow crystals)
    ("glacies-perennis", "Glacies Perennis", "Glacial Ice", "nivalia"),  # Bergmite/Avalugg (compacted snow → glacier)
    ("stiria", "Stiria", "Icicles", "oxida-simplicia"),                    # Vanillite (frozen LIQUID water — icicles)
    ("silicates", "Silicata", "Silicates", "composita"),
    # our silicate Pokémon are all silica (SiO2); split by atomic order:
    # crystalline (Tectosilicates = quartz) vs amorphous (Mineraloida = obsidian glass, opal)
    ("tectosilicates", "Tectosilicates", "Quartz & Feldspar", "silicates"),     # crystalline silica
    ("quartzum", "Quartzum", "Quartz", "tectosilicates"),         # Roggenrola line (hexagonal crystalline silica)
    ("feldspatha", "Feldspatha", "Feldspar", "tectosilicates"),   # Onix + Geodude (granite/boulder rock)
    ("amorphous-silica", "Mineraloida", "Amorphous Silica", "silicates"),       # mineraloids (no lattice)
    ("petrified-wood", "Xylolitha", "Petrified Wood", "amorphous-silica"),      # opal/chalcedony
    ("volcanic-glass", "Obsidiana", "Obsidian", "amorphous-silica"),            # volcanic glass
    # Lore clade for Pokémon canonically of off-world origin and with NO real-world
    # animal basis (Clefairy = from the moon). Subdivides later into Lunar / Solar /
    # Meteoric as those members arrive (Lunatone, Solrock, Deoxys, Minior, ...).
    ("extraterrestrial", "Exobiota", "Extraterrestrial", "genera-secunda"),  # cosmic beings → The Heavens
    # off-Earth (this-universe) life, grouped by what they ARE: lunar beings,
    # animate meteorite rocks, and alien viral organisms.
    ("astralia", "Astralia", "Celestial Kin", "extraterrestrial"),   # extraterrestrials tied to celestial bodies (dwellers + meteorites)
    ("astricolae", "Astricolae", "Celestial Dwellers", "astralia"),   # dwellers on other worlds (Moon, Mars, ...)
    ("exopathogena", "Exopathogena", "Alien Pathogens", "extraterrestrial"),  # space-borne virus + parasite
    ("selenia", "Selenia", "Moon-dwellers", "astricolae"),             # Clefairy
    ("meteora", "Meteora", "Meteorites", "astralia"),                 # Minior + the Heliselene pair
    ("heliselene", "Heliselene", "Sun & Moon Meteorites", "meteora"),  # Lunatone (moon) + Solrock (sun)
    ("astroviria", "Astroviria", "Space Viruses", "exopathogena"), # Deoxys
    ("exoparasita", "Exoparasita", "Alien Parasites", "exopathogena"), # Eternatus — planet-scale parasite that arrived on a meteorite
    # Numina = a kingdom of beings with NO real-world biological basis but a clear
    # folklore basis (ghosts, spirits, true fairies), organized by mythology rather
    # than morphology. Only Spectral has members in Gen 1; a Fae sub-family returns
    # once a genuine folklore-fairy appears (Gen 6+) — Jigglypuff/Clefairy don't count
    # (retroactive Fairy type; their real bases are rabbit-mammal and lunar/alien).
    ("numina", "Numina", "Mythological Beings", "genera-quarta"),  # the spirit world — Biota's counterpart under Life & Death
    # split by substance: immaterial Spirits (ghosts + object-souls) vs corporeal Creatures
    # (fae, yōkai, oni). A conceptual axis (a few straddlers, e.g. Spiritomb), not phylogeny.
    ("spiritus", "Spiritus", "Spirits", "numina"),
    ("creaturae", "Creaturae", "Mythic Creatures", "numina"),
    # temperament split: gentle nature/guardian spirits vs monstrous beings
    ("genii", "Genii", "Nature & Guardian Spirits", "creaturae"),   # Fatae (fae) + Tutelae (genius loci)
    ("monstra", "Monstra", "Monstrous Beings", "creaturae"),        # Prodigia (yōkai) + Daemones (oni); oni are a yōkai subtype
    ("tutelae", "Tutelae", "Tutelary Spirits", "genii"),   # Sigilyph — genius loci / Nazca-geoglyph guardian of ancient ruins
    ("spectral", "Spectralia", "Spectral", "spiritus"),   # all ghost-likes, organized by ORIGIN: apparition / the dead / wraith
    # 1) Apparitions — formless ghosts (shadow, gas), not the soul of a specific dead being
    ("phantasmata", "Phantasmata", "Apparitions", "spectral"),
    ("umbra", "Umbra", "Shadow Spirits", "phantasmata"),  # Marshadow — a living shadow that mimics from within others' shadows
    ("nebulae", "Nebulae", "Gaseous Spirits", "phantasmata"),  # Gastly/Gengar — gaseous/shadow bogeyman (onibi soul-fire)
    # 2) Lemures — souls of specific deceased beings (animal / human / bound dead)
    ("yurei", "Lemures", "The Dead", "spectral"),
    ("theriospectra", "Theriospectra", "Beast Ghosts", "yurei"),  # Dreepy (dead sea-reptile) + Greavard (dead dog)
    ("defuncti", "Defuncti", "Human Dead", "yurei"),              # Yamask/Cofagrigus — ghost of a dead human (carries its lost face)
    ("legiones", "Legiones", "Bound Hosts", "defuncti"),          # Spiritomb — 108 bound HUMAN souls (a legion in one vessel); nests under Human Dead beside Yamask
    # 3) Manes — active/functional wraiths
    ("wraiths", "Manes", "Wraiths", "spectral"),     # Western ghosts & undead
    ("strepitores", "Strepitores", "Poltergeists", "wraiths"),   # Rotom — a spirit that POSSESSES objects (not an object that gained a soul → not Animata)
    ("banshees", "Ululatrices", "Banshees", "wraiths"),     # heralds of death (wailing spirits)
    ("reapers", "Psychopompa", "Reapers", "wraiths"),       # psychopomps / grim reapers
    ("larvae", "Larvae", "Disguised Spirits", "phantasmata"),  # Mimikyu — unknown-origin apparition hiding under a disguise (larva = mask/spectre)
    ("fae", "Fatae", "Fae", "genii"),
    # the Seelie/Unseelie Court dichotomy — benevolent vs malevolent fae
    ("faustae", "Faustae", "Seelie Court", "fae"),      # Deliciae + Nymphae + Fortunae (kind, beautiful, blessing-giving)
    ("infausti", "Infausti", "Unseelie Court", "fae"),  # Strigae + Cobali (wicked, ugly, mischievous)
    # the sweet/charming sensory fae — flowers, fragrance, sweets
    ("deliciae", "Deliciae", "Delight Fae", "faustae"),
    ("florales", "Florales", "Flower Fae", "deliciae"),    # Flabébé → Florges
    ("odoratae", "Odoratae", "Scent Fae", "deliciae"),     # Spritzee → Aromatisse
    ("dulces", "Dulces", "Sweet Fae", "deliciae"),         # Swirlix → Slurpuff
    ("nymphae", "Nymphae", "Nymphs", "faustae"),   # graceful humanoid fae maidens (Gardevoir + Gothitelle)
    ("vates", "Vates", "Seer Fae", "nymphae"),   # Gothita — reads destiny from the stars (counterpart to Ralts)
    ("guardian-fae", "Custodiae", "Guardian Fae", "nymphae"),   # noble protector spirits (Gardevoir)
    ("blessing-fae", "Fortunae", "Blessing Fae", "faustae"),   # luck & happiness bringers (Togekiss)
    ("strigae", "Strigae", "Witches", "infausti"),          # Hatenna → Hatterene (witch/hag; hair-hat)
    ("cobali", "Cobali", "Goblins & Imps", "infausti"),     # Impidimp → Grimmsnarl (imp/goblin/troll; Grimm fairy tales)
    ("yokai", "Prodigia", "Yōkai", "monstra"),   # Japanese folklore monsters (kappa, yuki-onna, ...)
    # split: embodied character-beings vs nature/phenomenon spirits
    ("corporea", "Corporea", "Monster-beings", "yokai"),       # personified yōkai (an omen-beast, a mastermind, spirits)
    ("naturalia", "Naturalia", "Nature Yōkai", "yokai"),       # yōkai of a place/element (water, echo)
    ("praesagia", "Praesagia", "Omen Beasts", "corporea"),     # Absol — hakutaku/kirin, a portent-beast
    ("comitatus", "Comitatus", "Retinue", "corporea"),        # Pecharunt (lord) + the Loyal Three (enthralled retinue)
    ("onna", "Lamiae", "Female Spirits", "corporea"),    # yuki-onna, yama-uba, futakuchi-onna
    ("mizu", "Undinae", "Water Yōkai", "naturalia"),          # kappa
    ("gensho", "Phaenomena", "Phenomenon Spirits", "naturalia"),  # yamabiko (echo)
    # Animata = ensouled vessels (a pre-existing thing that gained a soul); split by vessel:
    # man-made objects (Tsukumogami) vs plants (Phytogami).
    ("animata", "Animata", "Ensouled Vessels", "spiritus"),
    ("tsukumogami", "Tsukumogami", "Object-spirits", "animata"),  # man-made objects come alive
    ("instrumenta", "Instrumenta", "Implements", "tsukumogami"),   # everyday wielded/used objects: Chingling (bell), Honedge (sword), Klefki (keys), Litwick (lamp)
    ("arma", "Arma", "Arms", "instrumenta"),               # Honedge → Doublade → Aegislash (sword & shield)
    ("thesauri", "Thesauri", "Haunted Treasures", "tsukumogami"),  # treasure-ghosts: Gimmighoul (coin chest) + the Treasures of Ruin
    ("phytogami", "Phytogami", "Plant-spirits", "animata"),       # Phantump (tree), Pumpkaboo (gourd)
    ("geogami", "Geogami", "Earth-spirits", "animata"),           # ensouled natural-inorganic vessels (neither man-made nor organic): sand, stone, etc. — Sandygast/Palossand
    ("ningyo", "Ningyō", "Doll-spirits", "tsukumogami"),    # Banette (cursed doll) + Wobbuffet (Daruma)
    ("chadogu", "Chadōgu", "Tea-ware Spirits", "tsukumogami"),  # Sinistea/Polteageist (teacup) + Poltchageist/Sinistcha (matcha)
    ("oni", "Daemones", "Oni", "monstra"),               # demons & ogres

    # ---- animals: split by the real bilaterian divide, not the paraphyletic
    #      "Invertebrata" (echinoderms are deuterostomes — our cousins, not bugs').
    ("cnidaria", "Cnidaria", "Cnidarians", "animalia"),
    ("medusozoa", "Medusozoa", "Jellyfish", "cnidaria"),
    ("scyphozoa", "Scyphozoa", "True Jellyfish", "medusozoa"),    # Frillish/Jellicent (bell jellyfish)
    ("hydrozoa", "Hydrozoa", "Siphonophores", "medusozoa"),       # Tentacool/Tentacruel (Portuguese man o' war)
    ("anthozoa", "Anthozoa", "Corals & Anemones", "cnidaria"),
    ("bilateria", "Bilateria", "Bilaterians", "animalia"),   # bilateral symmetry — Cnidaria branches off before this
    ("protostomia", "Protostomia", "Protostomes", "bilateria"),
    ("deuterostomia", "Deuterostomia", "Deuterostomes", "bilateria"),

    # protostomes
    ("lophotrochozoa", "Lophotrochozoa", "Mollusks, Annelids & Kin", "protostomia"),  # spiral-cleavers
    ("mollusca", "Mollusca", "Mollusks", "lophotrochozoa"),
    ("arthropoda", "Arthropoda", "Arthropods", "protostomia"),
    ("radiodonta", "Radiodonta", "Radiodonts", "arthropoda"),   # stem-group (basal)
    # crown arthropods split Chelicerata vs Pancrustacea (insects arose within crustaceans).
    # Mandibulata/Myriapoda node gets inserted when a centipede/millipede arrives (Gen 5+).
    ("euarthropoda", "Euarthropoda", "Crown Arthropods", "arthropoda"),
    ("chelicerata", "Chelicerata", "Chelicerates", "euarthropoda"),
    ("xiphosura", "Xiphosura", "Horseshoe Crabs", "chelicerata"),   # Kabuto/Kabutops
    ("pancrustacea", "Pancrustacea", "Crustaceans & Insects", "mandibulata"),
    ("crustacea", "Crustacea", "Crustaceans", "pancrustacea"),
    # barnacles (Cirripedia) are NOT decapods (different class); the rest are Decapoda.
    ("malacostraca", "Malacostraca", "Higher Crustaceans", "crustacea"),   # decapods + isopods (true malacostracans)
    ("decapoda", "Decapoda", "Ten-footed Crustaceans", "malacostraca"),
    ("reptantia", "Reptantia", "Crawling Decapods", "decapoda"),      # lobsters/crayfish + crabs (vs swimming shrimp)
    ("meiura", "Meiura", "Crabs & Hermit Crabs", "reptantia"),        # Anomura + Brachyura are sisters (carcinization)
    ("brachyura", "Brachyura", "Crabs", "meiura"),
    ("astacidea", "Astacidea", "Crayfish & Lobsters", "reptantia"),
    ("insecta", "Insecta", "Insects", "pancrustacea"),
    # insects nest by wing-folding + metamorphosis (Holometabola = complete metamorphosis)
    ("neoptera", "Neoptera", "Folding-wing Insects", "insecta"),
    ("polyneoptera", "Polyneoptera", "Mantises, Roaches & Kin", "neoptera"),
    ("eumetabola", "Eumetabola", "Bugs & Metabolous Insects", "neoptera"),
    ("holometabola", "Holometabola", "Complete-metamorphosis Insects", "eumetabola"),
    # Hymenoptera is basal; the rest are Aparaglossata. Within it, beetles + lacewings
    # form Neuropteroidea; Lepidoptera sits on the Mecopterida side (Diptera joins Gen 5+).
    ("aparaglossata", "Aparaglossata", "Beetles, Moths & Flies", "holometabola"),
    ("neuropteroidea", "Neuropteroidea", "Beetles & Lacewings", "aparaglossata"),
    ("mecopterida", "Mecopterida", "Moths & Flies", "aparaglossata"),
    ("lepidoptera", "Lepidoptera", "Butterflies & Moths", "mecopterida"),
    ("psychidae", "Psychidae", "Bagworm Moths", "lepidoptera"),   # basal micro-moths
    # split by adult biology: case-bound (female stays in the bag) vs free-living adult
    ("oiketicinae", "Oiketicinae", "Giant Bagworms", "psychidae"),     # Burmy/Wormadam, Pineco — case-bound
    ("naryciinae", "Naryciinae", "Leaf-case Bagworms", "psychidae"),   # Sewaddle — adult breaks free (Leavanny)
    ("macrolepidoptera", "Macrolepidoptera", "Butterflies & Macro-moths", "lepidoptera"),
    ("lepidodimorphae", "Lepidodimorphae", "Two-formed Leps", "macrolepidoptera"),  # Wurmple — line forks into butterfly (Beautifly) OR moth (Dustox)
    ("papilionoidea", "Papilionoidea", "Butterflies", "macrolepidoptera"),
    ("macroheterocera", "Macroheterocera", "Macro-moths", "macrolepidoptera"),
    ("lasiocampidae", "Lasiocampidae", "Lappet Moths", "macroheterocera"),   # Snom/Frosmoth — the fluffy white "Venezuelan poodle moth" (Artace)
    ("saturniidae", "Saturniidae", "Silk Moths", "macroheterocera"),
    ("hymenoptera", "Hymenoptera", "Bees & Wasps", "holometabola"),
    ("apidae", "Apidae", "Bees", "hymenoptera"),
    ("vespidae", "Vespidae", "Wasps & Hornets", "hymenoptera"),
    ("coleoptera", "Coleoptera", "Beetles", "neuropteroidea"),
    # the fundamental beetle dichotomy: Adephaga (predatory) vs Polyphaga (the crown)
    ("adephaga", "Adephaga", "Ground & Predatory Beetles", "coleoptera"),  # Karrablast (Carabidae-type)
    ("polyphaga", "Polyphaga", "Polyphagan Beetles", "coleoptera"),
    ("scarabaeoidea", "Scarabaeoidea", "Horned Beetles", "polyphaga"),  # stag + scarab
    ("lucanidae", "Lucanidae", "Stag Beetles", "scarabaeoidea"),
    ("scarabaeidae", "Scarabaeidae", "Scarabs & Rhino Beetles", "scarabaeoidea"),
    ("dynastinae", "Dynastinae", "Rhinoceros Beetles", "scarabaeidae"),   # Heracross (Hercules beetle horn)
    ("scarabaeinae", "Scarabaeinae", "Dung Beetles", "scarabaeidae"),     # Rellor/Rabsca (rolls a sphere)
    ("coccinellidae", "Coccinellidae", "Ladybugs", "polyphaga"),
    ("mantodea", "Mantodea", "Mantises", "polyneoptera"),
    ("mantidae", "Mantidae", "Mantises", "mantodea"),                 # Scyther (typical praying mantis)
    ("hymenopodidae", "Hymenopodidae", "Flower Mantises", "mantodea"),  # Fomantis/Lurantis (orchid mantis)
    ("hemiptera", "Hemiptera", "True Bugs", "eumetabola"),
    ("cicadidae", "Cicadidae", "Cicadas", "hemiptera"),
    ("gerridae", "Gerridae", "Water Striders", "hemiptera"),

    # deuterostomes
    ("echinodermata", "Echinodermata", "Echinoderms", "deuterostomia"),
    ("vertebrata", "Vertebrata", "Vertebrates", "deuterostomia"),

    # vertebrates: Chondrichthyes (cartilaginous) is basal; the bony vertebrates
    # (Osteichthyes) split into ray-finned + lobe-finned, and TETRAPODS NEST INSIDE
    # the lobe-finned Sarcopterygii (land vertebrates are lobe-finned-fish descendants).
    ("gnathostomata", "Gnathostomata", "Jawed Vertebrates", "vertebrata"),
    ("osteichthyes", "Osteichthyes", "Bony Vertebrates", "gnathostomata"),
    ("actinopterygii", "Actinopterygii", "Ray-finned Fishes", "osteichthyes"),
    # nearly all fish Pokémon are teleosts; nest by the major teleost divisions
    ("clupeocephala", "Clupeocephala", "Crown Teleosts", "actinopterygii"),
    ("otomorpha", "Otomorpha", "Herrings & Carp-kin", "clupeocephala"),
    ("ostariophysi", "Ostariophysi", "Carps, Loaches & Catfish", "otomorpha"),
    ("cypriniformes", "Cypriniformes", "Carps, Minnows & Loaches", "ostariophysi"),
    ("cyprinidae", "Cyprinidae", "Carps & Minnows", "cypriniformes"),
    ("cobitidae", "Cobitidae", "Loaches", "cypriniformes"),
    ("acanthomorpha", "Acanthomorpha", "Spiny-rayed Fishes", "clupeocephala"),
    ("lampriformes", "Lampriformes", "Oarfish & Ribbonfish", "acanthomorpha"),  # basal
    # the rest of our spiny-rayed fish are crown percomorphs
    ("percomorpha", "Percomorpha", "Perch-like Fishes", "acanthomorpha"),
    ("eupercaria", "Eupercaria", "Percs & Allies", "percomorpha"),
    # Eupercaria is a poorly-resolved radiation; the one robust nesting is the
    # anglerfish + pufferfish sister-clade (coined "Tetraodontolophii").
    ("chaetodontidae", "Chaetodontidae", "Butterflyfishes", "eupercaria"),  # Finneon/Lumineon
    ("cichlidae", "Cichlidae", "Cichlids", "percomorpha"),
    ("syngnathidae", "Syngnathidae", "Seahorses & Pipefishes", "percomorpha"),
    ("tetrapoda", "Tetrapoda", "Tetrapods", "sarcopterygii"),
    ("amphibia", "Amphibia", "Amphibians", "tetrapoda"),
    ("anura", "Anura", "Frogs & Toads", "amphibia"),
    ("ranidae", "Ranidae", "True Frogs", "anura"),               # Ranoidea
    ("hyloidea", "Hyloidea", "New-World Frogs & Toads", "anura"),
    ("bufonidae", "Bufonidae", "True Toads", "hyloidea"),
    ("caudata", "Caudata", "Salamanders & Newts", "amphibia"),
    ("cryptobranchidae", "Cryptobranchidae", "Giant Salamanders", "caudata"),  # basal (Cryptobranchoidea)
    ("salamandroidea", "Salamandroidea", "Internally-fertilizing Salamanders", "caudata"),
    ("salamandridae", "Salamandridae", "True Salamanders & Newts", "salamandroidea"),
    ("salamandrinae", "Salamandrinae", "Fire Salamanders", "salamandridae"),  # Magby, Salandit (Salamandra)
    ("pleurodelinae", "Pleurodelinae", "Newts", "salamandridae"),             # Toxel/Toxtricity (toxic newt)
    ("plethodontidae", "Plethodontidae", "Lungless Salamanders", "salamandroidea"),
    ("amniota", "Amniota", "Amniotes", "tetrapoda"),
    ("mammalia", "Mammalia", "Mammals", "amniota"),
    ("reptilia", "Reptilia", "Reptiles", "amniota"),
    ("squamata", "Squamata", "Scaled Reptiles", "reptilia"),   # Lepidosauria lineage — branches first
    ("archelosauria", "Archelosauria", "Turtles & Archosaurs", "reptilia"),  # turtles are sister to archosaurs (molecular consensus)
    ("pantestudines", "Pantestudines", "Turtles & Plesiosaurs", "archelosauria"),  # Testudines + Sauropterygia (plesiosaurs as stem-turtle relatives)
    ("sauropterygia", "Sauropterygia", "Plesiosaurs", "pantestudines"),  # Lapras — long neck + 4 flippers (Nessie/elasmosaur); shell is a flourish
    ("serpentes", "Serpentes", "Snakes", "squamata"),
    ("tsuchinokidae", "Tsuchinokidae", "Tsuchinoko Snakes", "serpentes"),  # Dunsparce (basal cryptid-snake)
    # the advanced snakes (Dunsparce, a basal snake, stays outside)
    ("caenophidia", "Caenophidia", "Advanced Snakes", "serpentes"),
    ("viperidae", "Viperidae", "Vipers", "caenophidia"),           # branches off first
    ("colubroidea", "Colubroidea", "Colubrids & Elapids", "caenophidia"),
    ("colubridae", "Colubridae", "Typical Snakes", "colubroidea"),   # Snivy (grass snake) → Serperior
    ("elapidae", "Elapidae", "Cobras", "colubroidea"),
    ("lacertilia", "Lacertilia", "Lizards", "squamata"),
    ("acrodonta", "Acrodonta", "Agamas & Chameleons", "lacertilia"),  # sister families (acrodont iguanians)
    ("agamidae", "Agamidae", "Dragon Lizards", "acrodonta"),   # Scraggy/Scrafty (frilled-lizard crest)
    ("gekkonidae", "Gekkonidae", "Geckos", "lacertilia"),
    ("chamaeleonidae", "Chamaeleonidae", "Chameleons", "acrodonta"),
    ("testudines", "Testudines", "Turtles", "pantestudines"),
    ("testudinoidea", "Testudinoidea", "Pond Turtles & Tortoises", "testudines"),  # Emydidae + Testudinidae
    ("americhelydia", "Americhelydia", "Sea & Snapping Turtles", "testudines"),     # Cheloniidae + Chelydridae (sea + snapping are sisters)
    ("cheloniidae", "Cheloniidae", "Sea Turtles", "americhelydia"),
    ("emydidae", "Emydidae", "Pond Turtles", "testudinoidea"),
    ("chelydridae", "Chelydridae", "Snapping Turtles", "americhelydia"),
    ("chelydra", "Chelydra", "Common Snapping Turtles", "chelydridae"),       # Chewtle/Drednaw
    ("macrochelys", "Macrochelys", "Alligator Snapping Turtles", "chelydridae"),  # Turtonator — spiky ridged shell + keeled carapace
    # Archosauria = the real "ruling reptiles" clade (crocs + dinosaurs + pterosaurs
    # + birds). Birds are nested here (strict cladistics). Per the dragon plan
    # (Option A), winged/dino dragons live here too, sorted by body plan; Dinosauria
    # + Wyverns get added under here once they have members.
    ("archosauria", "Archosauria", "Ruling Reptiles", "archelosauria"),
    # deep split: croc-line (Pseudosuchia) vs bird-line (Ornithodira = pterosaurs + dinos).
    ("ornithodira", "Ornithodira", "Bird-line Archosaurs", "archosauria"),
    ("pterodraconia", "Pterodraconia", "Pterosaurs & Dragons", "ornithodira"),  # coined: Pterosauria + Draconia (non-dinosaurian bird-line); Dinosauria is the sister branch
    ("pterosauria", "Pterosauria", "Pterosaurs", "pterodraconia"),
    # DRAGON DOCTRINE: Western wyvern/dragon designs are the "fantasy winged-reptile"
    # twin of the real pterosaurs — biological organisms (they hatch & evolve from
    # lizards/dinos), so they sit among the archosaurs rather than in Numina. Future
    # home for Dragonite, Garchomp, Hydreigon, Druddigon, Salamence, etc.
    ("draconia", "Draconia", "Dragons", "pterodraconia"),
    # dragon archetypes (coined, like the clade itself). Key split = LIMB COUNT:
    # Pterodracones are 6-limbed (4 legs + 2 wings); Chersodracones have only 4 limbs.
    # higher tier (coined): body plan — limbed/saurian vs serpentine/elongate.
    ("sauridraconia", "Sauridraconia", "Saurian Dragons", "draconia"),       # robust four-limbed lizard-bodied dragons
    ("serpentidraconia", "Serpentidraconia", "Serpent Dragons", "draconia"), # elongate / limb-reduced dragons
    ("volantia", "Volantia", "Flying Dragons", "sauridraconia"),             # winged saurian dragons: Pterodracones + Hydrae (vs wingless drakes)
    ("pterodracones", "Pterodracones", "Winged Dragons", "volantia"),        # 6-limbed: Salamence, Druddigon
    ("quadrupedia", "Quadrupedia", "Four-legged Dragons", "pterodracones"),  # quadruped true dragons: Salamence, Druddigon
    ("bipedia", "Bipedia", "Two-legged Dragons", "pterodracones"),           # bipedal winged dragons (legs + arms + wings): Charizard, Dragonite
    ("hydrae", "Hydrae", "Hydras", "volantia"),                              # Hydreigon (many-headed)
    ("chersodracones", "Chersodracones", "Drakes", "sauridraconia"),         # 4-limbed, wingless: Haxorus, Garchomp (glides on fin-wings but has no extra limb-pair)
    ("vehidracones", "Vehidracones", "Ride Dragons", "chersodracones"),      # lore-clade: Cyclizar + the Paradox legendaries (Koraidon/Miraidon) based on it; horizontal mounts
    # armor gradient (coined): Scaled ⊃ Plated ⊃ Armored — each inner level = heavier dermal armor
    ("squamidracones", "Squamidracones", "Scaled Dragons", "chersodracones"),  # Garchomp (sleek-scaled) + plated/armored drakes
    ("lamellidracones", "Lamellidracones", "Plated Dragons", "squamidracones"), # Baxcalibur (ice plates) + armored drakes
    ("loricidracones", "Loricidracones", "Armored Dragons", "lamellidracones"), # Haxorus + Kommo-o (heaviest armor)
    ("ophiodracones", "Ophiodracones", "Eastern Dragons", "serpentidraconia"),  # serpentine, maned, limb-reduced lung dragon: Drampa
    ("vermidracones", "Vermidracones", "Wyrms", "serpentidraconia"),            # worm-dragons: Applin/Flapple/Appletun/Hydrapple (apple wyrms)
    # Aves (birds) ARE theropod dinosaurs — nested under Theropoda below, not here.
    # Avialae (stem-birds): Archaeopteryx branches off just OUTSIDE crown Aves
    ("avialae", "Avialae", "Stem-birds", "theropoda"),
    ("archaeopterygidae", "Archaeopterygidae", "First Birds", "avialae"),  # Archen/Archeops (the dino→bird transitional)
    ("aves", "Aves", "Birds", "avialae"),
    ("palaeognathae", "Palaeognathae", "Ratites", "aves"),
    ("neognathae", "Neognathae", "Modern Birds", "aves"),
    ("galloanserae", "Galloanserae", "Fowl & Waterfowl", "neognathae"),
    ("anatidae", "Anatidae", "Ducks & Geese", "galloanserae"),
    ("anserinae", "Anserinae", "Swans & Geese", "anatidae"),   # Ducklett/Swanna (swan)
    ("anatinae", "Anatinae", "Ducks", "anatidae"),             # Quaxly + Farfetch'd (true ducks)
    ("neoaves", "Neoaves", "Higher Birds", "neognathae"),
    # Neoaves nests: Aequornithes (waterbirds) vs Telluraves (landbirds); within
    # Telluraves, Afroaves (hawks/owls/trogons) vs Australaves (falcons + parrots +
    # perching birds) — which is why falcons group with passerines, NOT with hawks.
    ("aequornithes", "Aequornithes", "Waterbirds", "neoaves"),
    ("austrodyptornithes", "Austrodyptornithes", "Penguins & Tubenoses", "aequornithes"),  # Spheniscidae + Procellariiformes are sisters (robust)
    ("telluraves", "Telluraves", "Landbirds", "neoaves"),
    ("afroaves", "Afroaves", "Hawks, Owls & Kin", "telluraves"),
    ("australaves", "Australaves", "Falcons, Parrots & Perching Birds", "telluraves"),
    ("psittacopasserae", "Psittacopasserae", "Parrots & Songbirds", "australaves"),  # Psittaciformes + Passeriformes are sisters; Falconidae branches first
    ("passeriformes", "Passeriformes", "Perching Birds", "psittacopasserae"),
    # Corvidae (Corvoidea) is a basal oscine; the rest are Passerida. Within Passerida,
    # thrushes + starlings are sisters (Muscicapoidea).
    ("passerida", "Passerida", "Advanced Songbirds", "passeriformes"),
    ("muscicapoidea", "Muscicapoidea", "Thrushes & Starlings", "passerida"),
    ("passeroidea", "Passeroidea", "Sparrows & Finches", "passerida"),   # seed-eater superfamily: Passeridae + Fringillidae
    ("accipitridae", "Accipitridae", "Hawks & Eagles", "afroaves"),
    ("accipitrinae", "Accipitrinae", "True Hawks", "accipitridae"),       # Pidgey/Pidgeot
    ("haliaeetinae", "Haliaeetinae", "Sea Eagles", "accipitridae"),       # Rufflet/Braviary (bald eagle)
    ("gypaetinae", "Gypaetinae", "Bearded Vultures", "accipitridae"),     # Vullaby/Mandibuzz (bone-dropping lammergeier)
    ("falconidae", "Falconidae", "Falcons", "australaves"),
    ("passeridae", "Passeridae", "Sparrows", "passeroidea"),
    ("turdidae", "Turdidae", "Thrushes & Bluebirds", "muscicapoidea"),

    # mammals — properly nested: Monotremata is basal; Theria = Marsupialia +
    # Placentalia; Placentalia splits into Euarchontoglires (primates + rodents +
    # rabbits) and Laurasiatheria (bats, insectivores, carnivorans+pangolins, ungulates).
    ("monotremata", "Monotremata", "Monotremes", "mammalia"),
    ("tachyglossidae", "Tachyglossidae", "Echidnas", "monotremata"),
    ("ornithorhynchidae", "Ornithorhynchidae", "Platypuses", "monotremata"),
    ("theria", "Theria", "Live-bearing Mammals", "mammalia"),
    ("marsupialia", "Marsupialia", "Marsupials", "theria"),
    ("macropodidae", "Macropodidae", "Kangaroos", "marsupialia"),       # Kangaskhan
    ("phascolarctidae", "Phascolarctidae", "Koalas", "marsupialia"),    # Komala
    ("placentalia", "Placentalia", "Placental Mammals", "theria"),
    ("atlantogenata", "Atlantogenata", "Southern Placentals", "placentalia"),
    ("boreoeutheria", "Boreoeutheria", "Northern Placentals", "placentalia"),

    # --- Euarchontoglires (primates + rodents + rabbits) ---
    ("euarchontoglires", "Euarchontoglires", "Primates, Rodents & Kin", "boreoeutheria"),
    ("glires", "Glires", "Rodents & Rabbits", "euarchontoglires"),
    ("rodentia", "Rodentia", "Rodents", "glires"),
    ("hystricomorpha", "Hystricomorpha", "Porcupines & Kin", "rodentia"),  # quilled (Nidoran)
    ("hystricidae", "Hystricidae", "Old World Porcupines", "hystricomorpha"),  # Nidoran ♀/♂ — ground-dwelling quilled
    # mouse-related clade: beavers (Castoridae) group with mice/rats, NOT squirrels
    ("supramyomorpha", "Supramyomorpha", "Mouse-related Rodents", "rodentia"),
    ("myomorpha", "Myomorpha", "Mouse-like Rodents", "supramyomorpha"),  # Muridae + Cricetidae (Muroidea)
    ("muridae", "Muridae", "Rats & Mice", "myomorpha"),
    ("rattini", "Rattini", "Rats", "muridae"),
    ("murini", "Murini", "Mice", "muridae"),
    ("lagomorpha", "Lagomorpha", "Rabbits & Pikas", "glires"),
    ("leporidae", "Leporidae", "Rabbits & Hares", "lagomorpha"),
    ("ochotonidae", "Ochotonidae", "Pikas", "lagomorpha"),
    ("primates", "Primates", "Primates", "euarchontoglires"),
    # deepest monkey split: New World (prehensile-tailed) vs Old World anthropoids
    ("simiiformes", "Simiiformes", "Monkeys & Apes", "primates"),
    ("platyrrhini", "Platyrrhini", "New World Monkeys", "simiiformes"),
    ("catarrhini", "Catarrhini", "Old World Anthropoids", "simiiformes"),
    ("cercopithecidae", "Cercopithecidae", "Old World Monkeys", "catarrhini"),
    ("macaca", "Macaca", "Macaques", "cercopithecidae"),
    ("three-wise-monkeys", "Macaca fuscata", "Three Wise Monkeys", "macaca"),  # elemental monkey trio (Japanese macaques)
    ("papionina", "Papionina", "Baboons & Mandrills", "cercopithecidae"),  # Darmanitan (fire baboon)
    # Hominidae = the humanoid clade (apes): real Humans (the 'humans' node, added via
    # EXTRA_NODES) plus the human-shaped Pokémon as sibling branches. Apes are Catarrhines.
    ("hominidae", "Hominidae", "Apes & Humanoids", "catarrhini"),
    # Humanoid Pokémon designed as practitioners of a specific human discipline.
    # Cultural grouping (like Mechanical/Digital under Humans), NOT a Fighting-type
    # clade — animal-based fighters (Blaziken=chicken, Breloom=fungus) stay in biology.
    ("artes", "Artes", "Human Disciplines", "humans"),  # emanation of humanity, beside Anthropogenia
    ("artes-operis", "Artes Operis", "Vocations", "artes"),          # human professions/trades
    ("fabrica", "Fabrica", "Construction", "artes-operis"),          # Timburr (builder/laborer)
    ("militia", "Militia", "Soldiery", "artes-operis"),              # Pawniard (warrior/general)
    ("martial-arts", "Artes Corporis", "Arts of the Body", "artes"),   # martial/physical disciplines
    ("pugilatoria", "Pugilatoria", "Striking Arts", "martial-arts"),  # Tyrogue → Hitmon trio (boxing/kicking/capoeira — pure striking)
    ("sumo", "Sumotica", "Sumo", "martial-arts"),
    ("wrestling", "Luctatoria", "Wrestling", "martial-arts"),
    ("pancratium", "Pancratica", "Mixed Martial Arts", "martial-arts"),  # pankration = striking + grappling; Sawk (karate striker) + Throh (judo grappler)
    # mind disciplines: mentalism (Abra), mime, and meditation (Meditite = Fighting/Psychic,
    # placed on the mind side for its Psychic/meditation essence)
    ("performing-arts", "Artes Mentis", "Arts of the Mind", "artes"),
    ("meditation", "Meditatio", "Meditation", "performing-arts"),
    ("mentalism", "Praestigia", "Stage Magic", "performing-arts"),  # Abra (Uri Geller)
    ("mime", "Pantomimus", "Mime", "performing-arts"),              # Mime Jr
    ("ponginae", "Ponginae", "Orangutans", "hominidae"),   # Oranguru — the basal great ape (Pongo)
    ("homininae", "Homininae", "African Apes & Humans", "hominidae"),   # gorillas + (chimps + humans)
    ("hominini", "Hominini", "Chimps & Humans", "homininae"),           # Panina + Homo sapiens are sisters
    ("gorillini", "Gorillini", "Gorillas", "homininae"),
    ("panina", "Panina", "Chimpanzees", "hominini"),   # Zarude — feral, territorial-troop jungle ape (chimp), not a monkey

    # --- Laurasiatheria (insectivores, bats, carnivorans+pangolins, ungulates) ---
    ("laurasiatheria", "Laurasiatheria", "Laurasian Mammals", "boreoeutheria"),
    ("scrotifera", "Scrotifera", "Bats, Ungulates & Carnivorans", "laurasiatheria"),
    ("eulipotyphla", "Eulipotyphla", "Shrews, Moles & Hedgehogs", "laurasiatheria"),
    ("soricotalpa", "Soricotalpa", "Shrews & Moles", "eulipotyphla"),  # coined: Sorex + Talpa — shrew+mole clade (Erinaceidae is outside); avoids broader 'Soricomorpha'
    ("talpidae", "Talpidae", "Moles", "soricotalpa"),
    ("soricidae", "Soricidae", "Shrews", "soricotalpa"),   # Cyndaquil (Fire Mouse)
    ("chiroptera", "Chiroptera", "Bats", "scrotifera"),   # branches first within Scrotifera
    ("fereuungulata", "Fereuungulata", "Carnivorans & Ungulates", "scrotifera"),  # Ferae + Euungulata (sister to bats)
    ("ferae", "Ferae", "Carnivorans & Pangolins", "fereuungulata"),
    ("carnivora", "Carnivora", "Carnivorans", "ferae"),
    # deepest carnivoran split: dog-like vs cat-like (hyenas are cat-branch!)
    ("caniformia", "Caniformia", "Dog-like Carnivorans", "carnivora"),
    ("arctoidea", "Arctoidea", "Bears, Seals & Kin", "caniformia"),
    ("musteloidea", "Musteloidea", "Weasel Superfamily", "arctoidea"),
    ("mustelaprocyonia", "Mustelaprocyonia", "Weasels & Raccoons", "musteloidea"),  # coined: Procyonidae + Mustelidae sister-clade (Mephitidae is basal); no standard name exists
    ("feliformia", "Feliformia", "Cat-like Carnivorans", "carnivora"),
    ("herpestoidea", "Herpestoidea", "Mongooses & Hyenas", "feliformia"),
    ("felidae", "Felidae", "Cats", "feliformia"),
    ("felinae", "Felinae", "Small Cats", "felidae"),   # purring cats (vs Pantherinae big/roaring cats)
    ("felis", "Felis", "Domestic Cats", "felinae"),    # Felis lineage — housecats
    ("lynx-genus", "Lynx", "Lynxes", "felinae"),       # Lynx lineage — Shinx/Luxray
    ("acinonyx", "Acinonyx", "Cheetahs", "felinae"),   # cheetah (puma lineage) — Zeraora
    ("canidae", "Canidae", "Dogs & Foxes", "caniformia"),
    ("vulpini", "Vulpini", "Foxes", "canidae"),
    ("canini", "Canini", "Dogs & Wolves", "canidae"),
    ("ursidae", "Ursidae", "Bears", "arctoidea"),
    ("ailuropodinae", "Ailuropodinae", "Giant Panda", "ursidae"),
    ("ursinae", "Ursinae", "True Bears", "ursidae"),
    ("sun-bear", "Helarctos malayanus", "Sun Bear", "ursinae"),     # Stufful/Bewear — basal: genus Helarctos, outside Ursus
    ("ursus-genus", "Ursus", "Typical Bears", "ursinae"),           # genus Ursus: moon + (brown + polar)
    ("moon-bear", "Ursus thibetanus", "Moon Bear", "ursus-genus"),  # Teddiursa/Ursaluna (crescent mark)
    ("arctos-complex", "Ursus arctos complex", "Brown & Polar Bears", "ursus-genus"),  # polar nests within brown-bear diversity
    ("brown-bear", "Ursus arctos", "Brown Bear", "arctos-complex"),        # Munchlax/Snorlax
    ("polar-bear", "Ursus maritimus", "Polar Bear", "arctos-complex"),     # Cubchoo/Beartic
    ("pinnipedia", "Pinnipedia", "Seals", "arctoidea"),
    ("phocidae", "Phocidae", "True Seals", "pinnipedia"),   # branches first
    ("otarioidea", "Otarioidea", "Eared Seals & Walruses", "pinnipedia"),  # Otariidae + Odobenidae (walrus + sea lion sisters)
    ("odobenidae", "Odobenidae", "Walruses", "otarioidea"),
    ("pholidota", "Pholidota", "Pangolins", "ferae"),
    ("euungulata", "Euungulata", "Ungulates", "fereuungulata"),
    ("perissodactyla", "Perissodactyla", "Odd-toed Ungulates", "euungulata"),
    ("equidae", "Equidae", "Horses", "perissodactyla"),
    ("equus-caballus", "Equus caballus", "Horses", "equidae"),   # Ponyta/Rapidash
    ("hippotigris", "Hippotigris", "Zebras", "equidae"),         # Blitzle/Zebstrika (zebra subgenus)
    ("ceratomorpha", "Ceratomorpha", "Rhinos & Tapirs", "perissodactyla"),  # rhinos + tapirs are sisters; horses (Hippomorpha) branch first
    ("rhinocerotidae", "Rhinocerotidae", "Rhinos", "ceratomorpha"),
    ("tapiridae", "Tapiridae", "Tapirs", "ceratomorpha"),
    ("artiodactyla", "Artiodactyla", "Even-toed Ungulates", "euungulata"),
    # Camelidae (Tylopoda) is basal; everything else = Artiofabula.
    # Ruminants + Whippomorpha (hippos/whales) are sisters = Cetruminantia.
    ("artiofabula", "Artiofabula", "Pigs, Ruminants & Whales", "artiodactyla"),
    ("cetruminantia", "Cetruminantia", "Ruminants & Whale-kin", "artiofabula"),
    ("whippomorpha", "Whippomorpha", "Hippos & Whales", "cetruminantia"),  # whales nest with hippos
    ("ruminantia", "Ruminantia", "Cud-chewers", "cetruminantia"),
    ("bovidae", "Bovidae", "Cattle", "ruminantia"),
    ("bovinae", "Bovinae", "Cattle & Bison", "bovidae"),
    ("bos", "Bos", "Cattle", "bovinae"),          # Tauros (bull), Miltank (cow)
    ("bison", "Bison", "Bison", "bovinae"),        # Bouffalant (afro bison)
    ("caprinae", "Caprinae", "Sheep & Goats", "bovidae"),  # Mareep (sheep)
    ("ovis", "Ovis", "Sheep", "caprinae"),                 # Mareep/Ampharos + Wooloo/Dubwool
    ("capra", "Capra", "Goats", "caprinae"),               # Skiddo/Gogoat

    # Artificial Pokémon descend from Humans — man-made things, sorted by what they are.
    # everything humans bring into being. Splits by intent: pollution is human-CAUSED
    # (accidental byproduct) vs human-CREATED (deliberately made).
    ("anthropogenia", "Anthropogenia", "Human-made Life", "humans"),
    ("pollution", "Inquinamenta", "Pollutive", "anthropogenia"),   # byproducts (Grimer, Koffing)
    ("miasmata", "Miasmata", "Toxic Vapors", "pollution"),    # Koffing/Weezing — airborne pollution
    ("purgamenta", "Purgamenta", "Refuse", "pollution"),      # Trubbish/Garbodor — solid waste
    ("caenum", "Caenum", "Sludge", "pollution"),              # Grimer/Muk — liquid/chemical ooze
    ("human-created", "Artificia", "Human-created", "anthropogenia"),
    # Artificia splits by INTENT: made-to-function vs made-to-live.
    ("fabricata", "Fabricata", "Functional Artifacts", "human-created"),   # built for use — machines & structures
    ("mechanical", "Mechanica", "Mechanical", "fabricata"),         # machines/devices
    ("horologica", "Horologica", "Clockwork", "mechanical"),   # Klink + Magearna — gear/clockwork machines
    ("magnetica", "Magnetica", "Magnets", "mechanical"),       # Magnemite — electromagnetic
    ("motoria", "Motoria", "Engines", "mechanical"),           # Varoom — combustion motor
    ("capsulae", "Capsulae", "Capsules", "mechanical"),        # Voltorb — Poké Ball mimics
    ("aedificia", "Aedificia", "Edifices", "fabricata"),            # Duraludon (skyscraper) + Archaludon (bridge)
    ("vivificata", "Vivificata", "Constructed Life", "human-created"),  # constructs deliberately imbued with life (ancient → modern); NOT Animata (spontaneous ensoulment)
    ("automata", "Automata", "Animated Constructs", "vivificata"),  # Baltoy/Bronzor/Golett — ancient spirit/craft-animated figures
    ("fictilia", "Fictilia", "Clay Effigies", "automata"),   # Baltoy/Claydol — fired-clay dogū
    ("aenea", "Aenea", "Bronzeworks", "automata"),           # Bronzor/Bronzong — bronze mirror/bell
    ("saxea", "Saxea", "Stone Golems", "automata"),          # Golett/Golurk — stone guardian golem
    ("synthetic", "Synthetica", "Synthetic", "vivificata"),         # synthesized life — the modern, advanced attempt
    ("organica", "Organica", "Bio-engineered", "synthetic"),    # Castform + Silvally — wholly biological lab-made organisms
    ("cybernetica", "Cybernetica", "Cyborgs", "synthetic"),     # Genesect — organic (revived fossil) + machine
    ("digital", "Digitalia", "Digital", "synthetic"),             # made of code (Porygon)

    # ===== Gen 2 additions =====
    # archosaurs (dinosaurs + crocodilians — finally populated)
    ("dinosauria", "Dinosauria", "Dinosaurs", "ornithodira"),
    ("saurischia", "Saurischia", "Lizard-hipped Dinosaurs", "dinosauria"),
    ("sauropodomorpha", "Sauropodomorpha", "Sauropods", "saurischia"),
    ("theropoda", "Theropoda", "Theropods", "saurischia"),
    ("crocodylia", "Crocodylia", "Crocodilians", "archosauria"),
    ("crocodylidae", "Crocodylidae", "Crocodiles", "crocodylia"),     # Fuecoco + Sandile (true crocs)
    ("alligatoridae", "Alligatoridae", "Alligators", "crocodylia"),   # Totodile/Feraligatr (alligator)
    # more birds (under Neoaves)
    ("strigiformes", "Strigiformes", "Owls", "afroaves"),
    ("coraciimorphae", "Coraciimorphae", "Trogons, Woodpeckers & Kin", "afroaves"),  # Trogoniformes + Piciformes (closer to each other than to hawks/owls)
    ("trogoniformes", "Trogoniformes", "Trogons & Quetzals", "coraciimorphae"),
    ("corvidae", "Corvidae", "Crows & Jays", "passeriformes"),   # basal (Corvoidea)
    ("spheniscidae", "Spheniscidae", "Penguins", "austrodyptornithes"),
    # cartilaginous fish (sharks & rays) — sister to the bony fish, simplified under Vertebrata
    ("chondrichthyes", "Chondrichthyes", "Cartilaginous Fish", "gnathostomata"),
    ("myliobatidae", "Myliobatidae", "Rays", "chondrichthyes"),
    # more bony-fish & amphibian & mollusc families
    ("tetraodontiformes", "Tetraodontiformes", "Pufferfish & Allies", "eupercaria"),
    ("tetraodontoidei", "Tetraodontoidei", "Puffers & Sunfish", "tetraodontiformes"),
    ("tetraodontidae", "Tetraodontidae", "Pufferfish", "tetraodontoidei"),
    ("molidae", "Molidae", "Ocean Sunfish", "tetraodontoidei"),   # Alomomola (= "Mola mola")
    ("balistidae", "Balistidae", "Triggerfishes", "tetraodontiformes"),   # Bruxish — Picasso triggerfish, grinding teeth
    ("centrarchidae", "Centrarchidae", "Black Basses & Sunfishes", "eupercaria"),  # Basculin (the bass)
    ("lophiiformes", "Lophiiformes", "Anglerfish", "eupercaria"),
    ("anguilliformes", "Anguilliformes", "Eels", "actinopterygii"),
    ("cephalopoda", "Cephalopoda", "Cephalopods", "mollusca"),
    ("ammonoidea", "Ammonoidea", "Ammonites", "cephalopoda"),
    ("coleoidea", "Coleoidea", "Octopuses, Squid & Cuttlefish", "cephalopoda"),
    ("octopodiformes", "Octopodiformes", "Octopuses", "coleoidea"),          # 8 arms — Grapploct, Octillery
    ("decapodiformes", "Decapodiformes", "Squid & Cuttlefish", "coleoidea"),  # 10 arms — Malamar
    ("bivalvia", "Bivalvia", "Bivalves", "mollusca"),
    ("gastropoda", "Gastropoda", "Snails & Slugs", "mollusca"),
    ("tectipleura", "Tectipleura", "Sea Hares, Angels & Land Snails", "gastropoda"),
    ("euopisthobranchia", "Euopisthobranchia", "Sea Hares & Sea Angels", "tectipleura"),
    ("stylommatophora", "Stylommatophora", "Land Snails & Slugs", "tectipleura"),
    # "slugs" aren't a clade (shell-loss is convergent); the real split is infraorder
    # Helicoidei (Helicidae + Arionidae — snail & slug together) vs basal Clausiliidae.
    ("helicidae", "Helicidae", "Land Snails", "stylommatophora"),     # Shuckle (shelled)
    ("arionidae", "Arionidae", "Round-back Slugs", "stylommatophora"),  # Gulpin (shell-less)
    ("clausiliidae", "Clausiliidae", "Door Snails", "stylommatophora"),  # Shelmet — basal; hinged-visor shell (clausilium door)
    ("ambystomatidae", "Ambystomatidae", "Axolotls & Mole Salamanders", "salamandroidea"),
    # more arthropods
    ("arachnida", "Arachnida", "Arachnids", "chelicerata"),
    ("araneae", "Araneae", "Spiders", "arachnida"),
    ("mygalomorphae", "Mygalomorphae", "Mygalomorphs", "araneae"),
    ("araneomorphae", "Araneomorphae", "True Spiders", "araneae"),
    ("argyronetidae", "Dictynidae", "Diving-Bell Spider", "araneomorphae"),  # Dewpider/Araquanid — Argyroneta aquatica, the underwater air-bubble spider
    ("araneidae", "Araneidae", "Orb-Weavers", "araneomorphae"),              # Spinarak/Ariados — Argiope-style abdomen markings
    ("deinopidae", "Deinopidae", "Net-casting Spiders", "araneomorphae"),    # Tarountula/Spidops — silk-snare trap-setters
    ("scorpiones", "Scorpiones", "Scorpions", "arachnida"),
    ("odonata", "Odonata", "Dragonflies", "insecta"),
    # more mammals
    ("mustelidae", "Mustelidae", "Weasels & Badgers", "mustelaprocyonia"),
    ("lutrinae", "Lutrinae", "Otters", "mustelidae"),                 # Buizel (sea weasel)
    ("guloninae", "Guloninae", "Martens & Wolverines", "mustelidae"), # Sneasel/Weavile
    ("mustelinae", "Mustelinae", "Weasels & Ferrets", "mustelidae"),  # Sentret/Furret
    ("afrotheria", "Afrotheria", "Afrotheres", "atlantogenata"),
    ("cervidae", "Cervidae", "Deer", "ruminantia"),
    ("giraffidae", "Giraffidae", "Giraffes", "ruminantia"),
    ("suidae", "Suidae", "Pigs", "artiofabula"),
    # more plants
    ("asteraceae", "Asteraceae", "Daisies & Sunflowers", "asterids"),
    ("asteroideae", "Asteroideae", "Sunflowers", "asteraceae"),
    ("cichorioideae", "Cichorioideae", "Dandelions & Chicory", "asteraceae"),

    # ===== Gen 3 additions =====
    ("fungi", "Fungi", "Fungi", "opisthokonta"),                 # mushrooms — sister to Animalia
    ("amanitaceae", "Amanitaceae", "Amanitas", "fungi"),    # Foongus/Amoonguss (fly-agaric toadstool, poisonous)
    ("agaricaceae", "Agaricaceae", "Agarics", "fungi"),     # Shroomish/Breloom (common mushroom)
    ("amoebozoa", "Amoebozoa", "Amoebae", "amorphea"),        # Solosis/Reuniclus — blobby cell, division
    # mammals
    ("xenarthra", "Xenarthra", "Xenarthrans", "atlantogenata"),
    ("folivora", "Folivora", "Sloths", "xenarthra"),
    ("cetacea", "Cetacea", "Whales & Dolphins", "whippomorpha"),
    ("camelidae", "Camelidae", "Camels", "artiodactyla"),
    ("procyonidae", "Procyonidae", "Raccoons", "mustelaprocyonia"),
    ("herpestidae", "Herpestidae", "Mongooses", "herpestoidea"),
    ("mungotinae", "Mungotinae", "Social Mongooses", "herpestidae"),    # Patrat/Watchog — meerkat (Suricata)
    ("herpestinae", "Herpestinae", "Solitary Mongooses", "herpestidae"),  # Yungoos (Indian mongoose) + Zangoose (snake-fighter)
    ("hyaenidae", "Hyaenidae", "Hyenas", "herpestoidea"),
    # birds
    ("galliformes", "Galliformes", "Landfowl", "galloanserae"),
    ("hirundinidae", "Hirundinidae", "Swallows", "passerida"),
    ("fringillidae", "Fringillidae", "Finches", "passeroidea"),
    ("charadriiformes", "Charadriiformes", "Gulls & Shorebirds", "neoaves"),
    # fish
    ("sarcopterygii", "Sarcopterygii", "Lobe-finned Fish", "osteichthyes"),
    ("actinistia", "Actinistia", "Coelacanths", "sarcopterygii"),   # Relicanth (coelacanth, living fossil)
    ("selachii", "Selachii", "Sharks", "chondrichthyes"),
    # reptiles
    ("testudinidae", "Testudinidae", "Tortoises", "testudinoidea"),
    # invertebrates
    ("crinoidea", "Crinoidea", "Sea Lilies", "echinodermata"),
    ("neuroptera", "Neuroptera", "Antlions & Lacewings", "neuropteroidea"),
    ("lampyridae", "Lampyridae", "Fireflies", "polyphaga"),

    # ===== Gen 4 new clades =====
    # mammals
    ("castoridae", "Castoridae", "Beavers", "supramyomorpha"),
    ("sciuridae", "Sciuridae", "Squirrels", "rodentia"),
    ("pteromyini", "Pteromyini", "Flying Squirrels", "sciuridae"),  # Emolga (gliding patagium)
    ("sciurini", "Sciurini", "Tree Squirrels", "sciuridae"),        # Pachirisu (bushy-tailed)
    ("mephitidae", "Mephitidae", "Skunks", "musteloidea"),   # basal family of Musteloidea (not a top-level arctoid branch)
    ("hippopotamidae", "Hippopotamidae", "Hippos", "whippomorpha"),
    # amphibians
    ("dendrobatidae", "Dendrobatidae", "Poison Dart Frogs", "hyloidea"),
    # birds
    ("sturnidae", "Sturnidae", "Starlings", "muscicapoidea"),
    ("psittaciformes", "Psittaciformes", "Parrots", "psittacopasserae"),
    # insects
    ("orthoptera", "Orthoptera", "Crickets & Grasshoppers", "polyneoptera"),
    # mollusks
    ("nudibranchia", "Nudibranchia", "Sea Slugs", "gastropoda"),
    ("aplysiida", "Aplysiida", "Sea Hares", "euopisthobranchia"),   # Goomy → Goodra: rhinophore "horns" + a retained shell (Hisuian Goodra)
    ("gymnosomata", "Gymnosomata", "Sea Angels", "euopisthobranchia"),   # clione (Manaphy/Phione)
    # dinosaurs: the bird-hipped branch + dome/frill marginocephalians
    ("ornithischia", "Ornithischia", "Bird-hipped Dinosaurs", "dinosauria"),
    ("pachycephalosauria", "Pachycephalosauria", "Dome-heads", "ornithischia"),
    ("ceratopsia", "Ceratopsia", "Horned & Frilled Dinosaurs", "ornithischia"),
    # plants: first gymnosperms
    ("gymnospermae", "Gymnospermae", "Gymnosperms", "plantae"),
    ("droseraceae", "Droseraceae", "Venus Flytraps & Sundews", "sarcophyta"),

    # ===== LEGENDARY SCAFFOLDING (docs/legendary_genera.md) =====
    # ARCEUS (The Original One) is a backbone Pokémon node and the SINGLE ROOT of the
    # entire tree. The "genera" are an ordered creation cascade hanging off it; the whole
    # biological tree re-roots under Genera Quarta via Mew. Genera Secunda (The Heavens)
    # and Genera Ultima (Beyond the Veil / Ultra Beasts) have no Gen 1-4 members yet.
    ("thousand-arms", "Mille Bracchia", "Thousand Arms", "arceus"),  # Unown = Arceus's shaping arms
    ("genera-prima", "Genera Prima", "Cosmic Order", "arceus"),
    # the Creation Trio = the fabric of OUR reality (distinct from the Ultra dimension)
    ("continuum", "Continuum", "The Continuum", "genera-prima"),
    ("tempus", "Tempus", "Time", "continuum"),
    ("spatium", "Spatium", "Space", "continuum"),
    ("antimatter", "Antimateria", "Antimatter", "continuum"),  # Giratina / Distortion World
    ("luminaria", "Luminaria", "The Luminaries", "genera-secunda"),         # Cosmog → Solgaleo (sun) / Lunala (moon); listed above Tertia
    ("genera-tertia", "Genera Tertia", "The World", "genera-secunda"),
    ("superancients", "Praeveteres", "Superancients", "genera-tertia"),
    ("vulcania", "Vulcania", "Volcanic", "groudon-primal"),   # Heatran + Volcanion — volcanic kin of the magma-creator
    ("elemental-birds", "Tres Aves", "Elemental Birds", "lugia"),  # Lugia = their trio master
    ("elemental-beasts", "Tres Bestiae", "Elemental Beasts", "ho-oh"),  # Ho-Oh revived them (creation)
    ("forces-of-nature", "Vires Naturae", "Forces of Nature", "genera-tertia"),   # Tornadus/Thundurus/Landorus (listed above Quarta)
    ("genera-quarta", "Genera Quarta", "Life & Death", "genera-tertia"),
    # children of Quarta, in order: the life/death/order embodiments, then Biota
    # (Mew → all kingdoms), then the Mind→Ideals→Guardians cascade.
    ("kalos-trio", "Aequilibrium", "Life, Death & Order", "genera-quarta"),    # Xerneas/Yveltal/Zygarde
    # NOTE: creation cascade Life→Mind→Ideals→Guardians. Connector IDs keep their old
    # ordinals for stability; the DISPLAYED ordinals (sci) are renumbered to match the
    # cascade. Mapping: id genera-sexta = "Genera Quinta" (Mind); id genera-septima =
    # "Genera Sexta" (Ideals); id genera-quinta = "Genera Septima" (Guardians).
    ("genera-quinta", "Genera Septima", "Guardian Deities", "genera-septima"),  # appointed last, to protect & uphold the realized world
    ("duumviri", "Duumviri", "Tower Duo", "genera-quinta"),  # Ho-Oh + Lugia, masters of the beast/bird trios (parallels Triumviri)
    ("genera-sexta", "Genera Quinta", "Mind & Spirit", "genera-quarta"),   # awareness emerges from life
    ("lake-trio", "Tria Mentis", "Beings of Spirit", "genera-sexta"),  # knowledge/emotion/willpower (Uxie/Mesprit/Azelf)
    ("eon-duo", "Sensus", "Perception & Empathy", "genera-sexta"),     # the outward mind (Latias/Latios)
    ("somnia", "Somnia", "Dreams & Nightmares", "genera-sexta"),
    ("genera-septima", "Genera Sexta", "Ideals & Concepts", "genera-sexta"),   # ideals emerge from mind
    ("vota", "Vota", "Wishes & Hope", "genera-septima"),    # Jirachi
    ("gratia", "Gratia", "Gratitude", "genera-septima"),    # Shaymin
    # ===== Gen 5 new biological clades =====
    ("mandibulata", "Mandibulata", "Mandibulates", "euarthropoda"),  # myriapods + pancrustaceans
    ("myriapoda", "Myriapoda", "Myriapods", "mandibulata"),
    ("anomura", "Anomura", "Hermit Crabs & Kin", "meiura"),          # Dwebble (sister to true crabs)
    ("formicidae", "Formicidae", "Ants", "hymenoptera"),             # Durant
    ("chinchillidae", "Chinchillidae", "Chinchillas", "hystricomorpha"),  # Minccino
    ("vermilingua", "Vermilingua", "Anteaters", "xenarthra"),        # Heatmor
    ("columbidae", "Columbidae", "Pigeons & Doves", "neoaves"),      # Pidove
    ("agnatha", "Agnatha", "Jawless Fish", "vertebrata"),            # Tynamo (lamprey) [basal]
    ("pleuronectiformes", "Pleuronectiformes", "Flatfish", "carangaria"),  # Stunfisk
    ("martians", "Marticolae", "Mars-dwellers", "astricolae"),  # Elgyem (Grey/Martian alien)
    # ===== Gen 5 legendary scaffolding =====
    ("swords-of-justice", "Iustitia", "Swords of Justice", "genera-quinta"),     # guardian order (protects Pokémon) — with the other guardian trios
    ("triumviri", "Triumviri", "The Founding Three", "swords-of-justice"),       # Cobalion/Terrakion/Virizion (Three Musketeers); Keldeo (d'Artagnan) joins later
    ("tao", "Draco Originalis", "The Original Dragon", "genera-septima"),         # Reshiram (Truth) + Zekrom (Ideals) split off; Kyurem = empty remnant
    ("victory", "Victoria", "Victory", "genera-septima"),            # Victini
    ("music", "Musica", "Music & Arts", "genera-septima"),           # Meloetta
    # ===== Gen 6 new clades =====
    ("colossosauria", "Colossosauria", "Colossal Theropods", "theropoda"),     # coined: giant tyrant predators — Tyrannosauridae + the fictional kaiju (vs the bird line)
    ("tyrannosauridae", "Tyrannosauridae", "Tyrant Dinosaurs", "colossosauria"),   # Tyrunt/Tyrantrum (T. rex)
    ("gojirasauridae", "Gojirasauridae", "Kaiju", "colossosauria"),                # Larvitar→Tyranitar (Godzilla); cf. real genus Gojirasaurus
    # (Sauropodomorpha & Falconidae already existed — Amaura & Fletchling reuse them)
    ("erinaceidae", "Erinaceidae", "Hedgehogs", "eulipotyphla"),               # Chespin/Chesnaught (spiny)
    ("pantherinae", "Pantherinae", "Big Cats", "felidae"),                     # Litleo/Pyroar (lion)
    ("cirripedia", "Cirripedia", "Barnacles", "crustacea"),                  # Binacle/Barbaracle
    ("caridea", "Caridea", "Shrimp", "decapoda"),                             # Clauncher/Clawitzer (pistol shrimp)
    # (Gen 6 kalos-trio / Aequilibrium is defined up under genera-quarta, above Arbor Vitae)
    # ===== Gen 7 new bio clades =====
    ("eleutherozoa", "Eleutherozoa", "Free-moving Echinoderms", "echinodermata"),
    ("echinozoa", "Echinozoa", "Urchins & Sea Cucumbers", "eleutherozoa"),
    ("asteroidea", "Asteroidea", "Sea Stars", "eleutherozoa"),       # Staryu, Mareanie
    ("acanthasteridae", "Acanthasteridae", "Crown-of-thorns Starfish", "asteroidea"),  # Mareanie/Toxapex (coral predator)
    ("asteriidae", "Asteriidae", "Typical Sea Stars", "asteroidea"),                  # Staryu/Starmie
    ("holothuroidea", "Holothuroidea", "Sea Cucumbers", "echinozoa"),  # Pyukumuku
    ("otariidae", "Otariidae", "Sea Lions", "otarioidea"),            # Popplio
    ("piciformes", "Piciformes", "Woodpeckers & Toucans", "coraciimorphae"),   # Pikipek — afroavian (Coraciimorphae), sister to trogons
    ("isopoda", "Isopoda", "Isopods", "malacostraca"),                # Wimpod (giant isopod) — malacostracan, not a decapod
    ("diptera", "Diptera", "Flies", "mecopterida"),                  # Cutiefly (bee fly)
    ("clupeiformes", "Clupeiformes", "Herrings & Sardines", "otomorpha"),  # Wishiwashi
    ("strepsirrhini", "Strepsirrhini", "Lemurs & Kin", "primates"),   # Passimian (lemur)
    # ===== Gen 7 legendary scaffolding =====
    ("genera-secunda", "Genera Secunda", "The Heavens", "genera-prima"),    # Cosmog line (Solgaleo/Lunala)
    # Stands OUTSIDE the Genera framework on purpose — a wholly other dimension (Ultra Space),
    # so it gets a standalone name rather than the next ordinal: Xenomundum (xeno- = alien, tying
    # to the Xeno- UB families below; -mundum = world/realm).
    ("xenomundum", "Xenomundum", "Extra-dimensional", "arceus"),  # Necrozma + Ultra Beasts (from Ultra Space)
    ("lucivora", "Lucivora", "Light-devourers", "xenomundum"),        # Necrozma — the light-eating prism Legendary (not a UB); named clade, peer of Ultrabestiae
    ("necrozma-fused", "Coniuncta", "Fused Formes", "necrozma"),      # Dusk Mane + Dawn Wings (Necrozma fused w/ Solgaleo/Lunala); Ultra Necrozma stays a sibling
    # Ultra Beasts (Necrozma is a Legendary, not a UB → stays a sibling). UBs split by
    # what they mimic from our world: alien fauna vs alien constructs/objects.
    ("ultrabestiae", "Ultrabestiae", "Ultra Beasts", "xenomundum"),
    ("xenobestiae", "Xenobestiae", "Alien Fauna", "ultrabestiae"),    # ≈ Animalia
    ("xenarthropoda", "Xenarthropoda", "Alien Arthropods", "xenobestiae"),  # Buzzwole/Pheromosa/Naganadel
    ("xenotecta", "Xenotecta", "Alien Constructs", "ultrabestiae"),   # ≈ Anthropogenia (objects/machines)
    ("xenonumina", "Xenonumina", "Alien Spirits", "ultrabestiae"),    # ≈ Numina (Blacephalon, ghost-clown)
    # specific xeno-clades (each UB mirrors its real-world group)
    ("xenocnidaria", "Xenocnidaria", "Alien Cnidarians", "xenobestiae"),   # Nihilego (jellyfish)
    ("xenodraconia", "Xenodraconia", "Alien Dragons", "xenobestiae"),      # Guzzlord (Dark/Dragon)
    ("xenodiptera", "Xenodiptera", "Alien Flies", "xenarthropoda"),        # Buzzwole (mosquito)
    ("xenoblattodea", "Xenoblattodea", "Alien Roaches", "xenarthropoda"),  # Pheromosa (cockroach)
    ("xenohymenoptera", "Xenohymenoptera", "Alien Wasps", "xenarthropoda"),# Naganadel (wasp)
    ("xenomechanica", "Xenomechanica", "Alien Machines", "xenotecta"),     # Xurkitree (cables), Celesteela (rocket)
    ("xenolitha", "Xenolitha", "Alien Stoneworks", "xenotecta"),           # Stakataka (rampart)
    ("xenartificia", "Xenartificia", "Alien Artifacts", "xenotecta"),      # Kartana (origami blade)
    ("tapu", "Custodes Insularum", "Island Guardians (Tapu)", "genera-quinta"),  # the four Tapu
    ("custodes-galariae", "Custodes Galariae", "Hero Wolves", "genera-quinta"),  # Zacian (sword) + Zamazenta (shield) — defended Galar from the Darkest Day
    ("coronati", "Coronati", "The Crowned", "genera-quinta"),                    # Calyrex the King + its steeds (Glastrier/Spectrier) & Riders

    # ---- Gen 8 (Galar / Hisui) new families ----
    ("cricetidae", "Cricetidae", "Hamsters & Voles", "myomorpha"),    # Morpeko
    ("echinoidea", "Echinoidea", "Sea Urchins", "echinozoa"),          # Pincurchin
    ("carangaria", "Carangaria", "Jacks, Flatfish & Barracudas", "percomorpha"),
    ("sphyraenidae", "Sphyraenidae", "Barracudas", "carangaria"),         # Arrokuda/Barraskewda
    ("suliformes", "Suliformes", "Cormorants & Gannets", "aequornithes"),  # Cramorant
    ("chimaerae", "Chimaerae", "Fossil Chimeras", "vivificata"),        # the 4 Galar Frankenfossils — constructed life via reassembly-from-parts (3rd mode beside Automata/Synthetica)

    # ---- Gen 9 (Paldea) new families ----
    ("caelifera", "Caelifera", "Grasshoppers & Locusts", "orthoptera"),    # Nymble/Lokix
    ("ensifera", "Ensifera", "Crickets & Katydids", "orthoptera"),         # Kricketot/Kricketune
    ("delphinidae", "Delphinidae", "Dolphins", "cetacea"),                 # Finizen/Palafin
    ("mysticeti", "Mysticeti", "Baleen Whales", "cetacea"),                # Cetoddle/Cetitan + Wailmer/Wailord
    ("phoenicopteridae", "Phoenicopteridae", "Flamingos", "neoaves"),      # Flamigo
    ("procellariiformes", "Procellariiformes", "Petrels & Albatrosses", "austrodyptornithes"),  # Wattrel/Kilowattrel
    ("ciconiidae", "Ciconiidae", "Storks", "aequornithes"),                # Bombirdier — long slender stork bill + the baby-bundle sack
    ("annelida", "Annelida", "Segmented Worms", "lophotrochozoa"),         # Orthworm (earthworm) — spiralian
    ("siluriformes", "Siluriformes", "Catfish", "ostariophysi"),          # Dondozo
    ("gadiformes", "Gadiformes", "Cods & Hakes", "acanthomorpha"),         # Veluza (hake)
    ("gobiidae", "Gobiidae", "Gobies", "percomorpha"),                     # Tatsugiri (mimic goby)
    ("oleaceae", "Oleaceae", "Olives & Lilacs", "lamiids"),               # Smoliv/Arboliva
    ("solanaceae", "Solanaceae", "Nightshades", "lamiids"),               # Capsakid/Scovillain (chili pepper)
    ("halides", "Halogenida", "Halides", "non-silicata"),                  # Nacli/Garganacl (rock salt = halite, NaCl)
    ("sulfides", "Sulphida", "Sulfides", "non-silicata"),                  # Glimmet/Glimmora (toxic crystal — arsenic-sulfide-like)
    # --- tentative legendary / cosmological buckets (FLAGGED — to be restructured w/ user) ---
    ("thesauri-ruinae", "Thesauri Ruinae", "Treasures of Ruin", "thesauri"), # cursed treasures that absorbed human malice (object gained a malevolent soul)
]


def label_for(scientific, common):
    """Compose a connector's display label from its two names."""
    if scientific and common and scientific != common:
        return f"{scientific} ({common})"
    return scientific or common

# --------------------------------------------------------------------------- #
# lineage root id -> clade connector id
# --------------------------------------------------------------------------- #
ASSIGN = {
    # ============================ Gen 8 (Galar / Hisui) ============================
    # -- confident animal/plant assignments --
    "chewtle": "chelydra",           # Drednaw — common snapping turtle
    "rolycoly": "anthracitum",       # Coalossal — coal (amorphous carbon)
    "sinistea": "chadogu",           # Polteageist — haunted teacup
    "sizzlipede": "myriapoda",       # Centiskorch — centipede
    "rookidee": "corvidae",          # Corviknight — raven/jackdaw corvid
    "skwovet": "sciurini",           # Greedent — bushy-tailed tree squirrel (Eurasian red squirrel), beside Pachirisu
    "wooloo": "ovis",                # Dubwool — sheep
    "yamper": "canini",              # Boltund — corgi (domestic dog)
    "nickit": "vulpini",             # Thievul — fox
    "zarude": "panina",              # mythical rogue jungle ape — chimpanzee (territorial troops)
    "scorbunny": "leporidae",        # Cinderace — rabbit
    "sobble": "chamaeleonidae",      # Inteleon — chameleon
    "silicobra": "elapidae",         # Sandaconda — hooded cobra
    "grookey": "gorillini",          # Rillaboom — gorilla (drummer ape)
    "blipbug": "coccinellidae",      # Orbeetle — ladybird beetle
    "eiscue": "spheniscidae",        # penguin (with an ice-block head)
    "cufant": "afrotheria",         # Copperajah — elephant (copper)
    "pincurchin": "echinoidea",      # sea urchin
    "morpeko": "cricetidae",         # hamster
    "arrokuda": "sphyraenidae",      # Barraskewda — barracuda
    "clobbopus": "octopodiformes",   # Grapploct — octopus
    "cramorant": "suliformes",       # cormorant/gannet (ukai fishing bird)
    # -- judgment calls (FLAGGED) --
    "applin": "vermidracones",       # apple wyrm — worm-dragon
    "dreepy": "theriospectra",       # Dragapult — ghost of an extinct sea creature (beast ghost)
    "duraludon": "aedificia",        # duralumin alloy + skyscraper/bridge — human-made edifice, not a real dragon
    "gossifleur": "malvaceae",       # FLAG: Eldegoss — cotton (Gossypium) vs dandelion
    "hatenna": "strigae",            # Hatterene — witch/hag
    "impidimp": "cobali",            # Grimmsnarl — imp/goblin/troll
    "indeedee": "guardian-fae",      # Custodiae — devoted servant/guardian fae (butler/maid), like Gardevoir; not a goat
    "milcery": "dulces",             # Alcremie — whipped-cream sweet fae, beside Swirlix
    "snom": "lasiocampidae",         # Frosmoth — fluffy white lappet/"poodle" moth
    "stonjourner": "tutelae",        # Stonehenge megalith-guardian — genius loci beside Sigilyph (folklore, not geology)
    "toxel": "pleurodelinae",        # Toxtricity — toxic newt
    "falinks": "militia",            # the phalanx — embodiment of soldiery ("fall in" + phalanx), beside Pawniard
    "arctovish": "chimaerae", "arctozolt": "chimaerae",   # Galar Frankenfossils
    "dracovish": "chimaerae", "dracozolt": "chimaerae",
    # -- legendaries (tentative; see task — cosmology placement up for discussion) --
    "enamorus-therian": "forces-of-nature",  # 4th Force of Nature (Therian super-form)
    "eternatus": "exoparasita",       # planet-scale alien parasite (arrived on a meteorite)
    "kubfu": "ailuropodinae",         # Urshifu — kung-fu giant panda (basal bear subfamily)
    "calyrex": "coronati",            # the King — sovereign of Galar (+ steeds/Riders)
    "zacian": "custodes-galariae",    # sword hero wolf
    "zamazenta": "custodes-galariae", # shield hero wolf
    # ==============================================================================

    # --- arthropods / invertebrates ---
    "caterpie": "papilionoidea",      # butterfly
    "venonat": "saturniidae",         # moth
    "weedle": "vespidae",            # larva -> Beedrill hornet
    "pinsir": "lucanidae",            # stag beetle
    "scyther": "mantidae",
    "paras": "cicadidae",             # cicada-nymph host (kept with Nincada; not separated)
    "krabby": "brachyura",            # crab
    "kabuto": "xiphosura",            # horseshoe crab (helmet carapace)
    "shellder": "bivalvia", "omanyte": "ammonoidea",   # clam / ammonite
    "staryu": "asteriidae",   # typical 5-armed sea star
    "tentacool": "hydrozoa",          # Portuguese man o' war (siphonophore)

    # --- fishes / amphibians ---
    "magikarp": "cyprinidae", "goldeen": "cyprinidae",  # carp + goldfish
    "horsea": "syngnathidae",                           # seahorse
    "poliwag": "ranidae",             # spiral-gut tadpole -> bullfrog
    "bulbasaur": "bufonidae",         # true toad carrying a plant bulb (Let's Go hop)
    "magby": "salamandrinae",         # fire salamander (Salamandra)

    # --- reptiles ---
    "dratini": "bipedia",             # Dragonite = bipedal winged dragon; line ascends serpent→Western dragon
    "ekans": "elapidae",              # cobra (Elapidae, kin to the sea snakes)
    "charmander": "bipedia",          # Charizard = bipedal winged dragon (legs + arms + wings)
    "squirtle": "emydidae",           # aquatic pond turtle (Water type)
    "aerodactyl": "pterosauria",
    "lapras": "sauropterygia",        # plesiosaur (Nessie: long neck + 4 flippers); shell is a flourish, not a turtle
    # cubone: handled as a LORE_PARENTS edge (orphaned baby Kangaskhan theory)
    # magby: salamander -> caudata (see Amphibians section above)

    # --- birds ---
    "doduo": "palaeognathae",         # ratite (ostrich/emu runner)
    "farfetchd": "anatinae",          # mallard/wild duck
    "pidgey": "accipitrinae",         # hawk (Pidgeot the raptor)
    "spearow": "passeridae",          # sparrow

    # --- mammals: rodents/rabbits/etc ---
    "rattata": "rattini", "pichu": "murini",   # rat / mouse (both Muridae)
    "nidoran-f": "hystricidae", "nidoran-m": "hystricidae",   # quilled poison chimera (porcupine-group, not rabbit)
    "sandshrew": "pholidota",
    "diglett": "talpidae",
    "zubat": "chiroptera",
    "kangaskhan": "macropodidae",
    "psyduck": "ornithorhynchidae",   # platypus

    # --- mammals: carnivora ---
    "meowth": "felis",
    "vulpix": "vulpini", "growlithe": "canini",   # fox / dog within Canidae
    "munchlax": "brown-bear",
    "seel": "phocidae",

    # --- mammals: ungulates ---
    "ponyta": "equus-caballus",
    "rhyhorn": "rhinocerotidae",
    "drowzee": "tapiridae",
    "tauros": "bos",

    # --- mammals: primates / humanoids ---
    "mankey": "macaca",
    "machop": "wrestling",            # four-armed strongman/luchador
    "tyrogue": "pugilatoria",         # untrained child -> forks into the three Hitmons (striking sports)
    "mime-jr": "mime",                # mime/pantomime (Mr. Mime; Mr. Rime = comedian)
    "abra": "mentalism",              # stage mentalist/magician (Uri Geller homage: spoons, "abracadabra")
    "smoochum": "onna",               # yama-uba, the mountain witch (Jynx)
    "elekid": "gorillini",            # gorilla-like ape build (esp. Electivire)

    "eevee": "vulpini",               # fox (Eeveelutions ride along the fox line)

    # --- mammals: ambiguous (parented directly to Mammals, all FLAG) ---
    "slowpoke": "cryptobranchidae",   # Japanese giant salamander (slow, dopey)
    "lickitung": "plethodontidae",    # lungless salamander (projectile tongue!)
    "happiny": "tachyglossidae",      # echidna: lays an egg & pouches it
    "cleffa": "selenia",              # living moon-dweller (Mt. Moon / Moon Stone lore)
    "igglybuff": "ochotonidae",       # pika: round, short-eared puffball

    # --- plants ---
    "exeggcute": "arecaceae",         # coconut palm (monocot)
    "bellsprout": "nepenthaceae",     # pitcher plant (Victreebel = Nepenthes)
    "oddish": "rafflesiaceae",        # corpse flower (Vileplume = Rafflesia)
    "tangela": "fabaceae",            # tangled mass of vines = kudzu (a legume)

    # --- non-biological ---
    "geodude": "feldspatha", "onix": "feldspatha",  # granite/feldspar boulder rock
    "magnemite": "magnetica", "voltorb": "capsulae",  # magnets / Poké Balls
    "porygon": "digital",                                 # made of programming code
    "grimer": "caenum", "koffing": "miasmata",        # sludge & toxic gas
    # ditto: lore child of Mew (failed-clone theory) — see LORE_PARENTS
    "gastly": "nebulae",              # gaseous/shadow apparition (onibi soul-fire)

    # ===== Gen 2 first pass (provisional; FLAGGED entries need review) =====
    # starters
    "totodile": "alligatoridae",      # Feraligatr — alligator
    "chikorita": "sauropodomorpha",   # sauropod (long-necked herbivore)
    "cyndaquil": "soricidae",         # shrew ("Fire Mouse"; Typhlosion = badger-ish)
    # birds
    "hoothoot": "strigiformes",       # owl
    "murkrow": "corvidae",            # crow
    "skarmory": "falconidae",         # falcon (190 mph, peregrine-like diver)
    "delibird": "spheniscidae",       # penguin
    "natu": "trogoniformes",          # quetzal (green; Mesoamerican sacred-bird theming)
    # mammals
    "aipom": "platyrrhini",              # prehensile tail w/ hand = New World monkey
    "snubbull": "canini",             # bulldog
    "houndour": "canini",             # dog (hellhound)
    "smeargle": "canini",             # FLAG: painter beagle
    "sneasel": "guloninae",           # marten/fisher (Weavile, sharp-clawed climber)
    "sentret": "mustelinae",          # ferret (Furret)
    "teddiursa": "moon-bear",          # Asian black bear (crescent mark)
    "phanpy": "afrotheria",          # elephant
    "stantler": "cervidae",           # deer
    "girafarig": "giraffidae",        # giraffe
    "miltank": "bos",                 # cow
    "mareep": "ovis",                 # sheep
    "swinub": "suidae",               # FLAG: boar base / Mamoswine mammoth
    "azurill": "murini",              # "Aqua Mouse" (kept mouse over the rabbit reading)
    # aquatic
    "corsola": "anthozoa",            # coral
    "qwilfish": "tetraodontidae",     # pufferfish
    "mantyke": "myliobatidae",        # manta ray
    "chinchou": "lophiiformes",       # anglerfish (deep-sea light lure)
    "remoraid": "octopodiformes",     # Octillery = octopus (placed by final form)
    "wooper": "ambystomatidae",       # axolotl
    # reptiles
    "larvitar": "gojirasauridae",     # Tyranitar = Godzilla (kaiju theropod)
    "dunsparce": "tsuchinokidae",     # tsuchinoko cryptid-snake (basal)
    # arthropods
    "ledyba": "coccinellidae",        # ladybug
    "heracross": "dynastinae",        # rhinoceros/Hercules beetle
    "yanma": "odonata",               # dragonfly
    "spinarak": "araneidae",         # orb-weaver
    "gligar": "scorpiones",           # scorpion (bat wings secondary)
    "shuckle": "helicidae",           # soft body in a single hard shell (land snail)
    "pineco": "oiketicinae",          # bagworm moth (case-bound)
    "slugma": "volcanic-glass",       # molten lava -> obsidian/volcanic glass
    # plants
    "hoppip": "cichorioideae",        # dandelion (windborne fluff)
    "sunkern": "asteroideae",         # sunflower
    # mineral
    "bonsly": "petrified-wood",       # stone that mimics a tree = petrified wood (silica)
    # supernatural
    "misdreavus": "banshees",         # banshee/screech (Mismagius = witch)
    # unown: pinned with the legendaries (see LEGENDARIES) — to be grouped there later
    "togepi": "blessing-fae",         # luck/happiness bringer (Togekiss = jubilee)
    "wynaut": "ningyo",               # Wobbuffet = okiagari/Daruma self-righting doll

    # ===== Gen 3 first pass (provisional; FLAGGED entries need review) =====
    # starters
    "treecko": "gekkonidae",          # "Wood Gecko" w/ toe-pads
    "torchic": "galliformes",         # chicken (Blaziken = fighting rooster)
    "mudkip": "ambystomatidae",       # FLAG: axolotl/mudfish
    # mammals
    "poochyena": "hyaenidae",         # FLAG: Mightyena = hyena (vs dog)
    "zigzagoon": "procyonidae",       # FLAG: raccoon (rings)
    "slakoth": "folivora",            # sloth
    "skitty": "felis",                # cat
    "electrike": "canini",            # dog
    "plusle": "murini", "minun": "murini",   # mice
    "zangoose": "herpestinae",        # solitary mongoose (rival of Seviper)
    "spinda": "ailuropodinae",        # the "Spot Panda Pokémon" = giant panda
    "numel": "camelidae",             # camel
    "spoink": "suidae",               # pig
    "spheal": "odobenidae",           # line ends in Walrein = walrus (tusks)
    "whismur": "gensho",              # yamabiko, the echo spirit (sound theme)
    "makuhita": "sumo",               # sumo wrestler (Hariyama)
    "meditite": "meditation",         # yogi (Medicham)
    "ralts": "guardian-fae",          # noble guardian spirit (Gardevoir)
    "absol": "praesagia",             # hakutaku — disaster-omen mythic beast (design basis, not the vulpine silhouette)
    # birds
    "taillow": "hirundinidae",        # swallow
    "wingull": "charadriiformes",     # gull/pelican
    "swablu": "turdidae",             # bluebird (Sialia) = a thrush; Altaria = cloud-winged bird
    # reptiles / dragons
    "kecleon": "chamaeleonidae",      # color-changing chameleon
    "seviper": "viperidae",           # viper
    "bagon": "quadrupedia",           # quadruped winged dragon (Salamence) — see DRAGON DOCTRINE
    "tropius": "sauropodomorpha",     # FLAG: banana sauropod + plant
    # fish
    "carvanha": "selachii",           # FLAG: piranha base / Sharpedo shark
    "barboach": "cobitidae",          # dojo loach (Whiscash = loach/catfish)
    "feebas": "lampriformes",         # drab fish -> Milotic = oarfish/sea-serpent
    "luvdisc": "cichlidae",           # heart/disc fish (discus, Symphysodon)
    "relicanth": "actinistia",        # coelacanth (living fossil)
    "clamperl": "anguilliformes",     # eel (Huntail/Gorebyss); placed by final form
    "corphish": "astacidea",          # crayfish/lobster
    # arthropods / insects
    "wurmple": "lepidodimorphae",    # generalist: forks to Beautifly (butterfly) + Dustox (moth)
    "surskit": "gerridae",            # water strider
    "nincada": "cicadidae",           # cicada (Shedinja = the shed husk)
    "volbeat": "lampyridae", "illumise": "lampyridae",   # fireflies
    "trapinch": "neuroptera",         # FLAG: antlion -> Flygon dragon
    "anorith": "radiodonta",          # Anomalocaris (stem-arthropod radiodont)
    # echinoderm
    "lileep": "crinoidea",            # sea lily (crinoid)
    # plants & fungi
    "shroomish": "agaricaceae",       # common mushroom (Breloom)
    "cacnea": "cactaceae",            # cactus
    "budew": "rosoideae",             # rose (Rosa)
    "seedot": "fagaceae",             # acorn -> oak (placed by base; Shiftry = tengu later)
    "lotad": "mizu",                  # kappa (Lombre = classic kappa with head-dish)
    # supernatural
    "shuppet": "ningyo",              # abandoned doll turned vengeful spirit (Banette)
    "duskull": "reapers",             # grim reaper (Dusknoir ferries souls)
    "sableye": "oni",                 # gem-eyed gremlin/imp
    "snorunt": "onna",                # yuki-onna snow spirit (Froslass)
    "mawile": "onna",                 # futakuchi-onna deceiver
    # mineral / made / weird
    "nosepass": "oxida-multiplicia",  # magnetite Fe3O4 (spinel/multiple oxide); nose points north
    "aron": "ferrum",                 # living iron (eats iron ore; Aggron)
    "beldum": "ferrum",               # ferromagnetic iron (Metang/Metagross)
    "baltoy": "fictilia",            # animated clay dogū, made by ancient humans (Claydol dex)
    "torkoal": "testudinidae",        # coal tortoise
    "castform": "organica",           # synthesized at the Hoenn Weather Institute (man-made)
    "chingling": "instrumenta",       # wind-chime/bell that gained a spirit (Chimecho)
    "gulpin": "arionidae",            # shell-less gelatinous blob (round-back slug)
    # extraterrestrial (off-Earth, this-universe -> under Mew)
    "lunatone": "heliselene",            # "Meteorite Pokémon" (moon-shaped)
    "solrock": "heliselene",             # "Meteorite Pokémon" (sun-shaped)
    "deoxys": "astroviria",           # alien space virus (DNA Pokémon)

    # ===== Gen 4 first pass (provisional; FLAGGED entries need review) =====
    # starters
    "turtwig": "testudinidae",        # tortoise (Torterra = world-turtle)
    "chimchar": "macaca",             # monkey (Infernape = Sun Wukong, has a tail)
    "piplup": "spheniscidae",         # penguin (Empoleon = emperor penguin)
    # mammals
    "bidoof": "castoridae",           # beaver (Bibarel)
    "buneary": "leporidae",           # rabbit (Lopunny)
    "pachirisu": "sciurini",          # electric tree squirrel
    "shinx": "lynx-genus",            # lynx (Luxray)
    "glameow": "felis",               # cat (Purugly)
    "stunky": "mephitidae",           # skunk (Skuntank)
    "buizel": "lutrinae",             # otter (Floatzel = sea weasel)
    "hippopotas": "hippopotamidae",   # hippo (Hippowdon)
    "riolu": "canini",                # FLAG: jackal (Lucario = Anubis + martial artist)
    # birds
    "starly": "sturnidae",            # FLAG: starling base -> Staraptor raptor
    "chatot": "psittaciformes",       # parrot (musical notes)
    # amphibian
    "croagunk": "dendrobatidae",      # FLAG: poison dart frog (Toxicroak)
    # insects / arthropods
    "kricketot": "ensifera",          # cricket (Kricketune)
    "combee": "apidae",               # honeycomb bees (Vespiquen)
    "burmy": "oiketicinae",           # bagworm (Wormadam stays in case)
    "skorupi": "scorpiones",          # scorpion (Drapion)
    # fish / mollusk
    "finneon": "chaetodontidae",      # butterflyfish (Lumineon = wing-finned reef fish)
    "shellos": "nudibranchia",        # sea slug (Gastrodon; East/West Sea forms)
    "phione": "gymnosomata",          # clione/sea angel; Manaphy uniquely BREEDS = biological, not divine
    # reptiles / dragons / fossils
    "gible": "squamidracones",        # land-shark drake (Garchomp) — sleek-scaled, outermost of armor gradient
    "cranidos": "pachycephalosauria", # pachycephalosaur fossil (Rampardos)
    "shieldon": "ceratopsia",         # FLAG: shield-faced ceratopsian (Bastiodon)
    # plants
    "cherubi": "amygdaloideae",       # cherry (Prunus) — rose-family, Amygdaloideae
    "carnivine": "droseraceae",       # Venus flytrap
    "snover": "gymnospermae",             # FLAG: frost fir tree (Abomasnow = yeti)
    # supernatural / made
    "drifloon": "reapers",            # soul-balloon psychopomp (Drifblim)
    "spiritomb": "legiones",          # mass of 108 bound Japanese spirits (Buddhist sins; keystone = vessel)
    "rotom": "strepitores",           # poltergeist: a spirit that POSSESSES appliances (not tsukumogami)
    "bronzor": "aenea",               # ancient bronze mirror/bell (Bronzong)

    # ===== LEGENDARY SCAFFOLDING attachments (under Arceus) =====
    "unown": "thousand-arms",         # the thousand arms Arceus shaped the world with
    # First Genera — Cosmic Order. Origin Formes are the ancestral roots; the standard
    # /Altered forms descend from them (see backbone). Attach the Origin nodes.
    "dialga-origin": "tempus",                         # time (Celebi stems from Dialga, see LORE_PARENTS)
    "palkia-origin": "spatium",                        # space
    "giratina-origin": "antimatter",                   # antimatter / Distortion World
    # Third Genera — The World
    "groudon-primal": "superancients", "kyogre-primal": "superancients",
    "rayquaza": "superancients",
    # Heatran (volcanic earth) and Regigigas (continent-mover, + its Regis) descend from
    # Primal Groudon, the land-creator — see LORE_PARENTS.
    "articuno": "elemental-birds", "zapdos": "elemental-birds", "moltres": "elemental-birds",
    "articuno-galar": "elemental-birds", "zapdos-galar": "elemental-birds",
    "moltres-galar": "elemental-birds",
    "raikou": "elemental-beasts", "entei": "elemental-beasts", "suicune": "elemental-beasts",
    # (Manaphy/Phione live in the BIOLOGICAL tree as clione — see "phione" above.)
    # Fourth Genera — Life & Death -> MEW -> the entire biological tree
    "ho-oh": "duumviri", "lugia": "duumviri",   # Tower Duo (Guardian Deities)
    "mew": "genera-quarta",                            # the living world (→ Biota); Numina is the spirit counterpart
    # Fifth Genera — Mind & Spirit
    "uxie": "lake-trio", "mesprit": "lake-trio", "azelf": "lake-trio",
    "cresselia": "somnia", "darkrai": "somnia",        # dreams / nightmares
    "latias": "eon-duo", "latios": "eon-duo",          # Perception & Empathy (can't breed -> not animals)
    # Sixth Genera — Ideals & Concepts
    "jirachi": "vota", "shaymin": "gratia",

    # NOTE: regional forms are NOT assigned here.
    #  - Base-stage regional pairs (Alolan Rattata, Paldean Tauros, the 3-way Meowth,
    #    ...) are grouped at build time below under a per-SPECIES connector that
    #    inherits the Kantonian original's clade — see group_regional_forms().
    #    (Gen 2 adds Galarian Corsola, Hisuian Qwilfish/Sneasel, Paldean Wooper — they
    #    auto-group with corsola/qwilfish/sneasel/wooper above.)
    #  - Regional forms whose line has no regional pre-evo (Alolan Raichu/Marowak/
    #    Exeggutor, Galarian Mr. Mime/Weezing) are parented by the generator to their
    #    regular pre-evolution (Cubone -> Alolan Marowak), inheriting its clade.
    # ===== Gen 5 (Unova) first pass (provisional; FLAGGED entries need review) =====
    "snivy": "colubridae", "tepig": "suidae", "oshawott": "lutrinae",
    "patrat": "mungotinae", "lillipup": "canini", "purrloin": "pantherinae",  # Liepard = leopard (Panthera), classified by terminal form
    "blitzle": "hippotigris", "audino": "leporidae", "minccino": "chinchillidae",
    "deerling": "cervidae", "bouffalant": "bison", "mienfoo": "mustelinae",
    "cubchoo": "polar-bear", "zorua": "vulpini", "emolga": "pteromyini",
    "pansage": "three-wise-monkeys", "pansear": "three-wise-monkeys", "panpour": "three-wise-monkeys",
    "woobat": "chiroptera", "drilbur": "talpidae", "munna": "tapiridae",
    "heatmor": "vermilingua", "darumaka": "papionina",  # fire baboon/mandrill (Darmanitan)
    "throh": "pancratium", "sawk": "pancratium", "timburr": "fabrica",
    "pawniard": "militia", "gothita": "vates",
    "pidove": "columbidae", "ducklett": "anserinae", "rufflet": "haliaeetinae",
    "vullaby": "gypaetinae", "archen": "archaeopterygidae", "sigilyph": "tutelae",
    "axew": "loricidracones", "druddigon": "quadrupedia", "deino": "hydrae",
    "sandile": "crocodylidae", "scraggy": "agamidae", "tirtouga": "cheloniidae",
    "basculin": "centrarchidae", "alomomola": "molidae", "frillish": "scyphozoa",
    "tympole": "bufonidae", "stunfisk": "pleuronectiformes", "tynamo": "agnatha",
    "venipede": "myriapoda", "dwebble": "anomura", "karrablast": "adephaga",
    "shelmet": "clausiliidae", "joltik": "mygalomorphae", "larvesta": "saturniidae",
    "durant": "formicidae", "sewaddle": "naryciinae",  # leaf-case builder; adult breaks free (Leavanny)
    "foongus": "amanitaceae", "cottonee": "malvaceae", "petilil": "liliaceae",
    "maractus": "cactaceae", "ferroseed": "zygophyllaceae",
    "roggenrola": "quartzum", "cryogonal": "nix", "klink": "horologica",
    "golett": "saxea", "trubbish": "purgamenta", "vanillite": "stiria",
    "litwick": "instrumenta", "yamask": "defuncti", "elgyem": "martians", "solosis": "amoebozoa",
    # Gen 5 legendaries -> scaffolding
    # Therian Formes are ancestral (Reveal Glass = true form); the Incarnate form descends from each
    "tornadus-therian": "forces-of-nature", "thundurus-therian": "forces-of-nature", "landorus-therian": "forces-of-nature",
    "cobalion": "triumviri", "terrakion": "triumviri",
    "virizion": "triumviri", "keldeo": "swords-of-justice",   # Keldeo = the later apprentice (stays outside Triumviri)
    "reshiram": "tao", "zekrom": "tao", "kyurem": "tao",
    "victini": "victory", "meloetta": "music",
    "genesect": "cybernetica",        # bioengineered living fossil (revived + augmented by Team Plasma); cf. Kabutops theory
    # ===== Gen 6 (Kalos) first pass (provisional; FLAGGED entries need review) =====
    "chespin": "erinaceidae", "fennekin": "vulpini", "froakie": "ranidae",
    "bunnelby": "leporidae", "fletchling": "falconidae", "litleo": "pantherinae",
    "espurr": "felis", "furfrou": "canini", "skiddo": "capra",
    "pancham": "ailuropodinae", "dedenne": "murini", "helioptile": "agamidae",
    "tyrunt": "tyrannosauridae", "amaura": "sauropodomorpha", "hawlucha": "accipitrinae",
    "noibat": "chiroptera", "scatterbug": "papilionoidea", "skrelp": "syngnathidae",
    "clauncher": "caridea", "binacle": "cirripedia", "inkay": "decapodiformes",
    "honedge": "arma", "klefki": "instrumenta", "carbink": "adamas",
    "goomy": "aplysiida", "flabebe": "florales", "spritzee": "odoratae", "swirlix": "dulces",
    "phantump": "phytogami", "pumpkaboo": "phytogami", "bergmite": "glacies-perennis",  # haunted plants; iceberg (Avalugg)
    # Gen 6 legendaries
    "zygarde": "kalos-trio",   # Order — created by Arceus to instill balance; begets Life & Death
    # ===== Gen 7 (Alola) first pass (provisional; FLAGGED entries need review) =====
    "rowlet": "strigiformes", "litten": "felis", "popplio": "otariidae",
    "pikipek": "piciformes", "oricorio": "fringillidae",
    "rockruff": "canini", "yungoos": "herpestinae", "stufful": "sun-bear",
    "mudbray": "equus-caballus", "komala": "phascolarctidae", "oranguru": "ponginae",
    "passimian": "strepsirrhini", "togedemaru": "erinaceidae",
    "salandit": "salamandrinae", "turtonator": "macrochelys",
    "jangmo-o": "loricidracones", "drampa": "ophiodracones",
    "wishiwashi": "clupeiformes", "bruxish": "balistidae",
    "mareanie": "acanthasteridae", "pyukumuku": "holothuroidea",
    "dewpider": "argyronetidae", "wimpod": "isopoda", "grubbin": "lucanidae",
    "cutiefly": "diptera", "fomantis": "hymenopodidae", "crabrawler": "anomura",
    "morelull": "agaricaceae", "bounsweet": "clusiaceae", "comfey": "florales",
    "minior": "meteora", "meltan": "hydrargyrum",
    "silvally": "organica", "magearna": "horologica",
    "mimikyu": "larvae", "sandygast": "geogami", "dhelmise": "phytogami",
    "marshadow": "umbra", "zeraora": "acinonyx",
    # Gen 7 legendaries → scaffolding
    "cosmog": "luminaria", "necrozma": "lucivora",   # Cosmog→Solgaleo/Lunala; Necrozma → Ultra Space (Light-devourers)
    "tapu-koko": "tapu", "tapu-lele": "tapu", "tapu-bulu": "tapu", "tapu-fini": "tapu",
    # alien fauna — each to its specific xeno-clade
    "nihilego": "xenocnidaria", "guzzlord": "xenodraconia",
    "buzzwole": "xenodiptera", "pheromosa": "xenoblattodea", "poipole": "xenohymenoptera",
    # alien constructs
    "xurkitree": "xenomechanica", "celesteela": "xenomechanica",
    "stakataka": "xenolitha", "kartana": "xenartificia",
    # alien spirit (ghost-clown)
    "blacephalon": "xenonumina",

    # ===== Gen 9 (Paldea) =====
    # --- confident biology ---
    "sprigatito": "felis",            # Meowscarada — grass cat magician
    "fuecoco": "crocodylidae",        # Skeledirge — fire crocodile/singer
    "quaxly": "anatinae",             # Quaquaval — dancing duck
    "lechonk": "suidae",              # Oinkologne — pig
    "maschiff": "canini",             # Mabosstiff — mastiff
    "fidough": "canini",              # Dachsbun — dachshund (bread dog)
    "tandemaus": "murini",            # Maushold — house mice (Mus)
    "pawmi": "murini",                # Pawmot — electric-pouch mouse (pikaclone), with Pikachu/Dedenne/Plusle/Minun
    "shroodle": "strepsirrhini",      # Grafaiai — aye-aye
    "squawkabilly": "psittaciformes", # parrot/budgie
    "flittle": "palaeognathae",       # Espathra — ostrich
    "wiglett": "anguilliformes",      # Wugtrio — garden eel (convergent Diglett)
    "rellor": "scarabaeinae",         # Rabsca — dung beetle
    "klawf": "brachyura",             # ambush rock crab
    "toedscool": "agaricaceae",       # Toedscruel — walking mushroom (convergent Tentacool)
    "varoom": "motoria",              # Revavroom — living engine
    "gimmighoul": "thesauri",         # Gholdengo — haunted coin chest (haunted treasure)
    "poltchageist": "chadogu",        # Sinistcha — haunted matcha/tea-whisk bowl
    "bramblin": "phytogami",          # Brambleghast — haunted tumbleweed (dried-plant spirit)
    "frigibax": "lamellidracones",    # Baxcalibur — ice-plated drake (plated tier)
    "tadbulb": "ranidae",             # Bellibolt — bullfrog
    "nymble": "caelifera",            # Lokix — grasshopper/locust
    "finizen": "delphinidae",         # Palafin — dolphin
    "cetoddle": "mysticeti",          # Cetitan — baleen whale
    "wailmer": "mysticeti",           # Wailord — baleen whale (regrouped from bare Cetacea)
    "flamigo": "phoenicopteridae",    # flamingo
    "wattrel": "procellariiformes",   # Kilowattrel — petrel/frigatebird
    "orthworm": "annelida",           # steel earthworm
    "dondozo": "siluriformes",        # catfish
    "veluza": "gadiformes",           # hake
    "tatsugiri": "gobiidae",          # mimic goby (Dragon-named fish)
    "smoliv": "oleaceae",             # Arboliva — olive
    "capsakid": "solanaceae",         # Scovillain — chili pepper
    "nacli": "halides",               # Garganacl — rock salt (halite, NaCl)
    "glimmet": "sulfides",            # Glimmora — toxic crystal (arsenic-sulfide-like)

    # --- FLAGGED: ambiguous biology (tentative placement) ---
    "tarountula": "deinopidae",       # Spidops — net-casting/silk-trap spider
    "charcadet": "militia",           # Armarouge/Ceruledge — fire warrior-knights (soldiery)
    "tinkatink": "cobali",            # Tinkaton — hammer-forging kobold-smith fae (Cobali = kobold root)
    "greavard": "theriospectra",     # Houndstone — ghost of a dead dog (Church Grim), beside Dreepy
    "bombirdier": "ciconiidae",       # stork — long slender bill + baby-bundle sack (not the broad-billed shoebill)

    # --- Paradox Pokémon: each branches directly OFF the modern Pokémon it's based on (the
    #     Area Zero time machine generated it FROM that species → child edge). All wired via
    #     LORE_PARENTS. Cyclizar (the analog of Koraidon/Miraidon) gets its own home here:
    "cyclizar": "vehidracones",       # riding drake — Koraidon & Miraidon branch off it
    "terapagos": "testudinidae",      # "Tortoise Pokémon" (Galápagos) — crystal shell is its power, not its essence
    "wo-chien": "thesauri-ruinae", "chien-pao": "thesauri-ruinae",
    "ting-lu": "thesauri-ruinae", "chi-yu": "thesauri-ruinae",
    "pecharunt": "comitatus",         # mochi-peach mastermind — heads the Loyal Three (Momotarō villains)
    "ogerpon": "oni",                 # mask-wearing ogre/oni (Kitakami's Momotarō)
}

# Roots left without a clade assignment. 'mew' is the intentional TREE ROOT (all
# life hangs off it). The rest are legendaries awaiting their own plan. (Mewtwo is
# NOT here anymore — it's now a lore child of Mew.)
# ARCEUS is now the single ultimate root of the whole tree (no parent). Every other
# legendary is attached into the genera scaffolding via ASSIGN above; Mew re-roots the
# biological tree under Genera Quarta. (Standard Groudon/Kyogre descend from their Primals,
# which sit in Genera Tertia; Manaphy hangs off Phione in Sea Guardians.)
LEGENDARIES = {
    "arceus",  # The Original One — root of everything
}

# Genuine judgment calls — surfaced for review (Gen 4 first-pass provisionals).
FLAGGED = {
}

# Synthetic nodes that aren't Pokémon from the backbone. Humans = Homo sapiens, the
# ancestor the artificial Pokémon (mechanical/digital/pollution) descend from. Uses a
# Pokémon trainer sprite (Showdown) and an italicized binomial label.
HUMAN_SPRITE = "https://play.pokemonshowdown.com/sprites/trainers/red.png"
EXTRA_NODES = [
    {"id": "humans", "label": "Homo sapiens", "type": "", "parent": "hominini",
     "kind": "pokemon", "dex": "", "sprite": HUMAN_SPRITE, "forms": "",
     "fusion_parent": "", "sci": "Homo sapiens"},  # chimps (Panina) + humans are sisters
]

# Lore-based parent edges: deliberate exceptions to the real-world-family rule,
# attaching a lineage to another POKEMON (not a biological clade) based on in-game
# lore/fan theory. The child inherits its tree position through that Pokemon.
LORE_PARENTS = {
    # ---- Gen 8 ----
    # Regieleki & Regidrago are the Galar Regis — they join Regigigas's titan brood.
    "regieleki": "regigigas",
    "regidrago": "regigigas",
    # Glastrier (ice) & Spectrier (ghost) are Calyrex's two steeds (it fuses with them).
    "glastrier": "calyrex",
    "spectrier": "calyrex",
    # Each Rider fusion branches off its steed (Calyrex mounts it); fusion_parent → Calyrex (the King, the other half).
    "calyrex-ice": "glastrier",
    "calyrex-shadow": "spectrier",
    # Melmetal evolves from Meltan (via the Meltan-swarm event), so it nests under it
    # rather than sitting beside it under Native Metals.
    "melmetal": "meltan",
    # Type: Null is canonically Silvally restrained by a control mask, so we treat the
    # released form (Silvally) as ancestral and nest the restrained form under it —
    # inverting the battle-mechanics evolution arrow, per the super-form doctrine.
    "type-null": "silvally",
    # Necrozma's two fusion formes group under "Coniuncta"; Ultra Necrozma stays a sibling.
    "necrozma-dusk": "necrozma-fused",
    "necrozma-dawn": "necrozma-fused",
    # "Cubone is an orphaned baby Kangaskhan" — Kangaskhan -> Cubone -> Marowak.
    # Pure flavor (Mega Kangaskhan suggests the pouch baby is just a young
    # Kangaskhan), but thematically perfect for a fan phylogeny.
    "cubone": "kangaskhan",
    # Mew's clones attach directly to the root: Mewtwo is the canonical genetic
    # clone; Ditto is the classic "failed Mew clone" theory (shared pink colour,
    # 4.0 kg weight, and signature Transform).
    "mewtwo": "mew",
    "ditto": "mew",
    # The Regis were created in Regigigas's image — it commands them. Regigigas itself
    # sits in Genera Tertia -> Golem Titans (via ASSIGN); the three Regis hang off it.
    "regirock": "regigigas",
    "regice": "regigigas",
    "registeel": "regigigas",
    # Celebi, the time-travel mythical, stems from Origin Dialga — the ancestral form,
    # consistent with Heatran/Regigigas branching off Primal (not standard) Groudon.
    "celebi": "dialga-origin",
    # Hoopa warps SPACE (its rings are dimensional portals) -> Origin Palkia, the
    # space-god's ancestral form. Direct parallel to Celebi/time/Origin Dialga.
    "hoopa": "palkia-origin",
    # Diancie is "a Carbink that suddenly mutated" -> descends from Carbink (Mineralia, by essence)
    "diancie": "carbink",
    # Primal Groudon created the lands; the things of the land descend from it:
    # Heatran (volcanic earth) and Regigigas (continent-mover) -> its Regis.
    "heatran": "vulcania",
    "regigigas": "groudon-primal",
    # Volcanion (volcanic steam) joins Heatran under Vulcania (under Primal Groudon).
    "volcanion": "vulcania",

    # ===== Gen 9 Paradox: each branches off the modern Pokémon it's based on =====
    # The Area Zero time machine generated each paradox FROM its modern analog, so each
    # paradox is a child of the specific species it's modeled on (ancient & future alike).
    "great-tusk": "donphan", "iron-treads": "donphan",        # Donphan (past + future)
    "scream-tail": "jigglypuff",                              # Jigglypuff
    "brute-bonnet": "amoonguss",                              # Amoonguss
    "flutter-mane": "misdreavus",                             # Misdreavus
    "slither-wing": "volcarona", "iron-moth": "volcarona",   # Volcarona (past + future)
    "sandy-shocks": "magneton",                              # Magneton (not Magnezone)
    "roaring-moon": "salamence",                             # Salamence
    "walking-wake": "suicune", "gouging-fire": "entei", "raging-bolt": "raikou",  # legendary beasts
    "koraidon": "cyclizar", "miraidon": "cyclizar",          # Cyclizar (past + future)
    "iron-bundle": "delibird", "iron-hands": "hariyama", "iron-jugulis": "hydreigon",
    "iron-thorns": "tyranitar",
    "iron-valiant": "kirlia",                               # sibling of Gardevoir + Gallade (based on both)
    "iron-leaves": "virizion", "iron-boulder": "terrakion", "iron-crown": "cobalion",

    # Order begets the duality it balances: Zygarde → Xerneas (Life) + Yveltal (Death).
    "xerneas": "zygarde", "yveltal": "zygarde",
    # The Loyal Three are thralls controlled by Pecharunt (the peach-mochi mastermind).
    "okidogi": "pecharunt", "munkidori": "pecharunt", "fezandipiti": "pecharunt",
}

REGIONS = {"alola", "galar", "hisui", "paldea"}


def split_regional(node_id):
    """'rattata-alola' -> ('rattata', 'alola'); non-regional -> (node_id, None)."""
    toks = node_id.split("-")
    for i, t in enumerate(toks):
        if t in REGIONS:
            return "-".join(toks[:i]), t
    return node_id, None


def origin_adjective(dex):
    """Region adjective for an original (non-regional) form, by National Dex / gen:
    Kantonian, Johtonian, Hoennian, ... (used to label e.g. 'Johtonian Corsola')."""
    d = int(dex) if dex else 0
    for hi, adj in ((151, "Kantonian"), (251, "Johtonian"), (386, "Hoennian"),
                    (493, "Sinnohan"), (649, "Unovan"), (721, "Kalosian")):
        if d <= hi:
            return adj
    return "Original"  # Gen 7+ origins (Alola/Galar/Paldea) rarely pair; avoid clashes


def group_regional_forms(rows, by_id, root_ids):
    """Insert a per-species connector above each base-stage regional pair so the
    tree reads e.g. Rodents -> Rattata -> {Kantonian Rattata, Alolan Rattata}.

    Only fires when the Kantonian original is itself a clade-attached root with at
    least one regional sibling (so it excludes mid-chain regionals, which already
    hang off their own pre-evo). Returns the new connector rows to append."""
    groups = {}   # species slug -> [regional sibling ids]
    for rid in root_ids:
        sp, region = split_regional(rid)
        if region and sp in root_ids and sp in ASSIGN and sp not in LEGENDARIES:
            groups.setdefault(sp, []).append(rid)

    connectors = []
    for sp, members in groups.items():
        clade = ASSIGN[sp]
        conn_id = f"{sp}-forms"
        orig_label = by_id[sp]["label"]
        dex = by_id[sp]["dex"]
        adj = origin_adjective(dex)
        connectors.append((conn_id, "", orig_label, clade))  # species name only (no Latin)
        by_id[sp]["parent"] = conn_id                        # original under the connector
        by_id[sp]["label"] = f"{adj} {orig_label}"           # ...and distinguished by region
        for rid in members:
            by_id[rid]["parent"] = conn_id
    return connectors, groups


def main():
    src = sys.argv[1] if len(sys.argv) > 1 else "data/gen1_backbone.csv"
    out = sys.argv[2] if len(sys.argv) > 2 else "data/gen1_tree.csv"

    rows = list(csv.DictReader(open(src, newline="", encoding="utf-8")))
    by_id = {r["id"]: r for r in rows}
    roots = [r for r in rows if not r["parent"]]
    root_ids = {r["id"] for r in roots}

    known = {c[0] for c in CONNECTORS}
    bad = {v for v in ASSIGN.values() if v not in known}
    if bad:
        print("ERROR: assignments reference unknown connectors:", bad, file=sys.stderr)
        sys.exit(1)
    bad_lore = {v for v in LORE_PARENTS.values() if v not in by_id and v not in known}
    if bad_lore:
        print("ERROR: lore parents reference unknown nodes:", bad_lore, file=sys.stderr)
        sys.exit(1)

    # apply clade assignments + lore edges, then group regional variants
    for rid, clade in ASSIGN.items():
        if rid in by_id:
            by_id[rid]["parent"] = clade
    for rid, parent in LORE_PARENTS.items():
        if rid in by_id:
            by_id[rid]["parent"] = parent
    species_conns, groups = group_regional_forms(rows, by_id, root_ids)
    grouped = {rid for ids in groups.values() for rid in ids}

    # sanity: every non-legendary root is assigned, grouped, or given a lore parent
    missing = [r["id"] for r in roots
               if r["id"] not in ASSIGN and r["id"] not in LEGENDARIES
               and r["id"] not in grouped and r["id"] not in LORE_PARENTS]
    if missing:
        print("ERROR: unplaced non-legendary roots:", missing, file=sys.stderr)
        sys.exit(1)

    # append synthetic nodes (Humans) + connector rows (clades + species groups)
    out_rows = rows + EXTRA_NODES + [
        {"id": cid, "label": label_for(sci, common), "type": "", "parent": parent,
         "kind": "connector", "dex": "", "sprite": "", "forms": "", "fusion_parent": "",
         "sci": sci}
        for cid, sci, common, parent in (CONNECTORS + species_conns)
    ]

    # drop Pokémon forms with no displayable art (no sprite AND no dex) — PokeAPI lists
    # some Z-A forms (e.g. Mega Magearna ORIGINAL) before any official artwork exists.
    out_rows = [r for r in out_rows
                if not (r["kind"] == "pokemon"
                        and not r.get("sprite", "").strip()
                        and not r.get("dex", "").strip())]

    # stamp explicit sibling-order keys (default blank = 0) + apply label overrides
    for r in out_rows:
        if r["id"] in ORDER:
            r["ord"] = ORDER[r["id"]]
        if r["id"] in RELABEL:
            r["label"] = RELABEL[r["id"]]

    os.makedirs(os.path.dirname(os.path.abspath(out)) or ".", exist_ok=True)
    with open(out, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(COLS)
        for r in out_rows:
            w.writerow([r.get(c, "") for c in COLS])

    placed = sum(1 for rid in ASSIGN if rid in by_id)
    final_roots = [r["id"] for r in out_rows if not r["parent"]]
    print(f"Wrote {out}: {len(out_rows)} rows "
          f"({len(CONNECTORS)} clade + {len(species_conns)} species connectors, "
          f"{placed} lineages attached, {len(grouped)} regional forms grouped). "
          f"Roots: {', '.join(final_roots)}.")
    print(f"{len(FLAGGED)} assignments flagged as judgment calls — see FLAGGED in this script.")


if __name__ == "__main__":
    main()
