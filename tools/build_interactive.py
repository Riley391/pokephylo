#!/usr/bin/env python3
"""
Build a self-contained interactive Poképhylo viewer (HTML + D3, no install).

Click any node to re-root the view to *just* that node's subtree; a breadcrumb climbs
back up; deep subtrees auto-collapse so even big branches stay readable; search jumps to
any Pokémon/clade. Pokémon show sprites, clades show italic scientific labels.

Usage:
  python3 tools/build_interactive.py data/gen1234_tree.csv out/gen1234_interactive.html
Open the HTML in a browser (needs internet for D3 + sprite images).
"""
import csv
import json
import sys
from collections import defaultdict

# Serve sprites via the jsDelivr CDN (fast, permitted for public hosting) rather than
# hotlinking raw.githubusercontent.com (slow, rate-limited, against GitHub ToS).
CDN = "https://cdn.jsdelivr.net/gh/PokeAPI/sprites@master"
ART = CDN + "/sprites/pokemon/other/official-artwork/{dex}.png"


def to_cdn(url):
    return (url or "").replace(
        "https://raw.githubusercontent.com/PokeAPI/sprites/master",
        CDN,
    )


def build_data(src):
    rows = list(csv.DictReader(open(src)))
    by = {r["id"]: r for r in rows}
    kids = defaultdict(list)
    for r in rows:
        kids[r["parent"]].append(r)
    roots = [r for r in rows if not r["parent"] or r["parent"] not in by]

    def node(r):
        d = {"id": r["id"], "name": r["label"] or r["id"], "sci": r.get("sci", ""),
             "kind": r["kind"], "type": r["type"]}
        if r["kind"] != "connector":
            sp = to_cdn(r["sprite"]) or (ART.format(dex=r["dex"]) if r["dex"] else "")
            if sp:
                d["sprite"] = sp
        # siblings sort by the optional "ord" key (lower = earlier); stable for ties,
        # so nodes without an "ord" keep their natural CSV order.
        ch = sorted(kids.get(r["id"], []), key=lambda x: int(x.get("ord") or 0))
        if ch:
            d["children"] = [node(c) for c in ch]
        return d

    if len(roots) == 1:
        return node(roots[0])
    return {"id": "_root", "name": "Poképhylo", "sci": "", "kind": "connector",
            "type": "", "children": [node(r) for r in roots]}


HTML = r"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Poképhylo — A Phylogenetic Tree of Every Pokémon</title>
<meta name="description" content="A complete, interactive phylogenetic tree of life for all 1,025 Pokémon — each placed in its nearest real-world clade, with coined kingdoms for the mineral, spectral, and extra-dimensional, all rooted at Arceus.">
<meta property="og:title" content="Poképhylo — A Phylogenetic Tree of Every Pokémon">
<meta property="og:description" content="Every Pokémon, sorted onto one continuous tree of life.">
<meta property="og:type" content="website">
<link rel="icon" href="data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 100 100'%3E%3Ctext y='.9em' font-size='90'%3E%F0%9F%8C%BF%3C/text%3E%3C/svg%3E">
<style>
  html,body{margin:0;height:100%;background:#0f1420;color:#e6edf3;
    font-family:Helvetica,Arial,sans-serif;overflow:hidden}
  #bar{position:fixed;top:0;left:0;right:0;height:44px;background:#161c2b;
    display:flex;align-items:center;gap:10px;padding:0 14px;z-index:10;
    box-shadow:0 1px 0 #0008;font-size:14px}
  #crumbs{flex:1;display:flex;justify-content:flex-end;align-items:center;
    overflow:hidden;white-space:nowrap;
    -webkit-mask-image:linear-gradient(to right,transparent 0,#000 30px);
    mask-image:linear-gradient(to right,transparent 0,#000 30px)}
  #crumbs span,#crumbs i{flex:0 0 auto}
  #crumbs span{cursor:pointer;color:#9ec1ff}
  #crumbs span:hover{text-decoration:underline}
  #crumbs i{color:#5a6478;font-style:normal;margin:0 6px}
  #search{background:#0f1420;border:1px solid #2a3346;color:#e6edf3;
    border-radius:6px;padding:5px 9px;width:200px;outline:none}
  .hint{color:#7a869c;font-size:12px}
  svg{width:100vw;height:100vh}
  .link{fill:none;stroke:#3a445c;stroke-width:1.4px}
  .clade text{fill:#cdd6e4;font-style:italic;font-size:13px}
  .mon text{fill:#e6edf3;font-size:12px}
  .node{cursor:pointer}
  .node:hover text{fill:#fff}
  .dot{fill:#8aa0c8;stroke:#0f1420;stroke-width:1.5}
  .more{fill:#f0a35e}
</style></head><body>
<div id="bar">
  <div id="crumbs"></div>
  <input id="search" placeholder="search a Pokémon or clade…" autocomplete="off"/>
  <span class="hint">click a node to focus · breadcrumb to go up</span>
</div>
<svg></svg>
<script src="https://cdn.jsdelivr.net/npm/d3@7.9.0/dist/d3.min.js"></script>
<script>
const DATA = __DATA__;
const MAXDEPTH = 4;           // levels shown below the focused node
// index id->node and id->parentId over the whole dataset
const byId = {}, parentOf = {};
(function idx(n, p){ byId[n.id]=n; parentOf[n.id]=p; (n.children||[]).forEach(c=>idx(c,n.id)); })(DATA, null);

const svg = d3.select("svg");
const g = svg.append("g");                 // zoom/pan target
const inner = g.append("g");               // centering for the focused subtree
const gLink = inner.append("g");           // links layer (always behind)
const gNode = inner.append("g");           // nodes layer (always on top)
const zoom = d3.zoom().scaleExtent([0.15, 3]).on("zoom", e => g.attr("transform", e.transform));
svg.call(zoom);

// zoom-to-fit: frame the current subtree in the viewport (instant on first load,
// animated on re-root, and re-fit on window resize — makes mobile/desktop sane).
let curExt = null, _didRender = false;
function fit(dur){
  if(!curExt) return;
  const el = svg.node();
  const W = el.clientWidth || innerWidth, H = el.clientHeight || innerHeight;
  const {x0,x1,y1,innerTx,innerTy} = curExt;
  const leftPad=30, rightPad=290, topInset=52, padX=28, padTop=16, padBot=26;
  const cx0=-leftPad+innerTx, cx1=y1+rightPad+innerTx, cy0=x0+innerTy, cy1=x1+innerTy;
  const cw=cx1-cx0, ch=cy1-cy0;
  let k=Math.min((W-2*padX)/cw,(H-topInset-padTop-padBot)/ch);
  k=Math.max(0.15,Math.min(k,1.4));
  const tx=(W-k*cw)/2-k*cx0, ty=topInset+padTop+(H-topInset-padTop-padBot-k*ch)/2-k*cy0;
  const tr=d3.zoomIdentity.translate(tx,ty).scale(k);
  (dur?svg.transition().duration(dur):svg).call(zoom.transform,tr);
}
let _rz; addEventListener("resize",()=>{clearTimeout(_rz);_rz=setTimeout(()=>fit(0),150);});

function fromHash(){ const h = decodeURIComponent((location.hash||"").slice(1)); return (h && byId[h]) ? h : DATA.id; }
let focusId = fromHash();
function setFocus(id){ focusId = id; history.replaceState(null, "", "#" + encodeURIComponent(id)); render(); }
window.addEventListener("hashchange", () => { const id = fromHash(); if (id !== focusId){ focusId = id; render(); } });

function ancestors(id){ const a=[]; let c=id; while(c!=null){ a.unshift(c); c=parentOf[c]; } return a; }

function render(){
  const focus = byId[focusId];
  const root = d3.hierarchy(focus);
  // prune deeper than MAXDEPTH; mark pruned-with-kids as "more"
  root.each(d => { if (d.depth >= MAXDEPTH && d.children){ d._kids = d.children.length; d.children = null; } });

  const dx = 26, dy = 230;
  d3.tree().nodeSize([dx, dy])(root);
  let x0=Infinity, x1=-Infinity;
  root.each(d => { if(d.x>x1)x1=d.x; if(d.x<x0)x0=d.x; });
  let y1=0; root.each(d => { if(d.y>y1)y1=d.y; });
  curExt = {x0, x1, y1, innerTx:140, innerTy:-x0+80};

  inner.transition().duration(400).attr("transform", `translate(140, ${-x0 + 80})`);

  const t = d3.transition().duration(400);

  const link = gLink.selectAll("path.link").data(root.links(), d => d.target.data.id);
  link.join(
    e => e.append("path").attr("class","link")
          .attr("d", d3.linkHorizontal().x(d=>d.y).y(d=>d.x)),
    u => u.transition(t).attr("d", d3.linkHorizontal().x(d=>d.y).y(d=>d.x)),
    x => x.remove()
  );

  const node = gNode.selectAll("g.node").data(root.descendants(), d => d.data.id);
  const ne = node.enter().append("g")
    .attr("class", d => "node " + (d.data.kind==="connector" ? "clade":"mon"))
    .attr("transform", d => `translate(${d.y},${d.x})`)
    .on("click", (e,d) => setFocus(d.data.id));

  ne.each(function(d){
    const s = d3.select(this);
    if (d.data.kind !== "connector" && d.data.sprite){
      s.append("image").attr("href", d.data.sprite).attr("x",-15).attr("y",-15)
       .attr("width",30).attr("height",30);
    } else {
      s.append("circle");
    }
    s.append("text").attr("dy","0.32em")
     .attr("x", d.data.kind==="connector" ? 10 : 19);
  });

  const all = node.merge(ne);
  // Re-apply dot style + (+N) label EVERY render — otherwise a node that persists
  // across a re-root keeps the collapsed/orange styling it first entered with.
  all.select("circle")
     .attr("class", d => d._kids ? "dot more" : "dot")
     .attr("r", d => d._kids ? 6 : 4);
  all.select("text")
     .text(d => d.data.name + (d._kids ? "  (+" + d._kids + ")" : ""));
  all.transition(t).attr("transform", d => `translate(${d.y},${d.x})`);
  node.exit().remove();

  // breadcrumb
  const cr = d3.select("#crumbs").html("");
  ancestors(focusId).forEach((id,i,arr) => {
    if (i) cr.append("i").text("›");
    const n = byId[id];
    cr.append("span").text(n.sci || n.name.split(" (")[0]).on("click", () => setFocus(id));
  });

  fit(_didRender ? 400 : 0);
  _didRender = true;
}

d3.select("#search").on("keydown", function(e){
  if (e.key !== "Enter") return;
  const q = this.value.trim().toLowerCase();
  if (!q) return;
  const hit = Object.values(byId).find(n =>
     (n.name||"").toLowerCase().includes(q) || (n.sci||"").toLowerCase().includes(q));
  if (hit){ setFocus(hit.children ? hit.id : (parentOf[hit.id]||hit.id)); }
});

render();
</script></body></html>
"""


def main():
    src = sys.argv[1] if len(sys.argv) > 1 else "data/gen1234_tree.csv"
    out = sys.argv[2] if len(sys.argv) > 2 else "out/gen1234_interactive.html"
    data = build_data(src)
    html = HTML.replace("__DATA__", json.dumps(data))
    with open(out, "w", encoding="utf-8") as f:
        f.write(html)
    n = [0]
    def c(d):
        n[0] += 1
        for k in d.get("children", []):
            c(k)
    c(data)
    print(f"wrote {out} ({n[0]} nodes)")


if __name__ == "__main__":
    main()
