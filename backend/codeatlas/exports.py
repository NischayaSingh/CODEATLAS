import html
import json
import math

from pydantic import BaseModel, Field

from .atlas import aggregate


class Export(BaseModel):
    repo: str
    format: str
    level: int = Field(2, ge=0, le=3)
    ids: list[str] = Field(default_factory=list)


def tour(g):
    steps = []
    for label, nodes in [
        ("Start at an entry point", [n for n in g.nodes.values() if n.is_entry_point]),
        ("Explore a domain", [n for n in g.nodes.values() if n.kind == "domain"]),
        (
            "Follow a core function",
            [n for n in g.nodes.values() if n.kind in {"function", "paragraph"}],
        ),
        (
            "Review a hotspot",
            sorted(
                (n for n in g.nodes.values() if n.metrics.hotspot_score),
                key=lambda n: -n.metrics.hotspot_score,
            ),
        ),
        (
            "Inspect a data store",
            [n for n in g.nodes.values() if n.kind in {"table", "datafile"}],
        ),
    ]:
        if nodes:
            steps.append({"id": nodes[0].id, "note": label + " · " + nodes[0].qualname})
    return steps


def render(g, body):
    atlas = aggregate(g, body.level)
    if body.ids:
        selected = set(body.ids)
        atlas.nodes = [n for n in g.nodes.values() if n.id in selected]
        atlas.edges = [e for e in g.edges if e.src in selected and e.dst in selected]
    nodes = atlas.nodes

    def esc(s):
        return html.escape(str(s), quote=True)

    ix = {n.id: i for i, n in enumerate(nodes)}
    cols = max(1, math.ceil(math.sqrt(len(nodes) * 1.55)))
    w, h = cols * 170, max(1, math.ceil(len(nodes) / cols)) * 68

    def xy(i):
        return (i % cols * 170 + 5, i // cols * 68 + 5)

    rect = []
    for n in nodes:
        x, y = xy(ix[n.id])
        rect.append(
            f'<g class="node" tabindex="0" data-id="{esc(n.id)}"><title>{esc(n.qualname)}</title><rect x="{x}" y="{y}" width="160" height="58" rx="5" fill="#315647" stroke="#a9c6a3"/><text x="{x + 8}" y="{y + 19}" fill="#bedaa6" font-size="10">{esc(n.kind.upper())}</text><text x="{x + 8}" y="{y + 41}" fill="white" font-size="12">{esc(n.name[:20])}</text></g>'
        )
    roads = []
    for e in atlas.edges:
        a, b = xy(ix[e.src]), xy(ix[e.dst])
        roads.append(
            f'<path d="M {a[0] + 80} {a[1] + 29} L {b[0] + 80} {b[1] + 29}" stroke="#a4c4bb" opacity=".45"><title>{esc(e.kind)}</title></path>'
        )
    svg = f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="{w}" height="{h}" font-family="sans-serif"><rect width="100%" height="100%" fill="#142122"/><g id="scene">{"".join(rect + roads)}</g></svg>'
    payload = atlas.model_dump_json()
    if body.format == "json":
        return payload, "application/json"
    if body.format == "svg":
        return svg, "image/svg+xml"
    mermaid = (
        "flowchart LR\n"
        + "\n".join(
            f'  n{i}["{html.escape(n.name).replace(chr(10), " ")}"]'
            for i, n in enumerate(nodes)
        )
        + "\n"
        + "\n".join(f"  n{ix[e.src]} -->|{e.kind}| n{ix[e.dst]}" for e in atlas.edges)
    )
    if body.format == "mermaid":
        return mermaid, "text/plain"
    if body.format == "md":
        return (
            f"# {g.name}\n\n{len(g.sources)} files · {len(g.nodes)} symbols · {len(g.edges)} relationships\n\n## Entry points\n"
            + "\n".join("- " + n.qualname for n in g.nodes.values() if n.is_entry_point)
            + "\n\n## Domains\n"
            + "\n".join(
                "- " + n.qualname for n in g.nodes.values() if n.kind == "domain"
            )
            + "\n\n## Hotspots\n"
            + (
                "\n".join(
                    f"- {n.qualname} ({n.metrics.hotspot_score:.3f})"
                    for n in sorted(
                        g.nodes.values(), key=lambda n: -n.metrics.hotspot_score
                    )[:10]
                    if n.metrics.hotspot_score
                )
                or "No measured churn and complexity overlap."
            )
            + "\n\n## Dependency risks\n"
            + str(sum(e.resolution == "unresolved" for e in g.edges))
            + " unresolved relationships."
            + "\n\n## Atlas\n\n```mermaid\n"
            + mermaid
            + "\n```\n",
            "text/markdown",
        )
    if body.format != "html":
        raise ValueError("Unsupported format")
    safe = payload.replace("<", "\\u003c")
    steps = json.dumps([step for step in tour(g) if step["id"] in ix]).replace(
        "<", "\\u003c"
    )
    from string import Template

    page = """<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width"><title>CodeAtlas offline viewer</title><style>body{background:#142122;color:#e3f2dd;font:15px system-ui;margin:1rem}svg{width:100%;height:70vh;touch-action:none}.node{cursor:pointer}.active rect{stroke:#ffce66;stroke-width:4}button,input{padding:8px;margin:4px}output{display:block}</style><h1>CodeAtlas · $title</h1><label>Search <input id="q"></label><button id="next">Next tour stop</button><output id="info">Select a territory</output>$svg<script type="application/json" id="graph">$payload</script><script type="application/json" id="tour">$steps</script><script>
const data=JSON.parse(graph.textContent),steps=JSON.parse(tour.textContent),nodes=[...document.querySelectorAll('.node')],svg=document.querySelector('svg'),scene=document.querySelector('#scene');let i=0,x=0,y=0,k=1,drag;
function select(id){let n=data.nodes.find(v=>v.id===id);nodes.forEach(el=>el.classList.toggle('active',el.dataset.id===id));if(n)info.textContent=n.qualname+' · '+n.kind+' · '+(n.path||'')+' · line '+n.start_line}
nodes.forEach(el=>{el.onclick=()=>select(el.dataset.id);el.onkeydown=e=>{if(e.key==='Enter')el.click()}});
q.oninput=()=>{const n=data.nodes.find(v=>v.qualname.toLowerCase().includes(q.value.toLowerCase()));if(n)select(n.id);else info.textContent='No matching symbol'};
next.onclick=()=>{if(!steps.length)return;const s=steps[i++%steps.length];select(s.id);info.textContent=s.note};
function draw(){scene.setAttribute('transform','translate('+x+' '+y+') scale('+k+')')}
svg.onwheel=e=>{e.preventDefault();k=Math.max(.2,Math.min(10,k*(e.deltaY<0?1.15:.87)));draw()};
svg.onpointerdown=e=>{drag=[e.clientX,e.clientY]};svg.onpointermove=e=>{if(!drag||!e.buttons)return;const scale=svg.viewBox.baseVal.width/svg.clientWidth;x+=(e.clientX-drag[0])*scale;y+=(e.clientY-drag[1])*scale;drag=[e.clientX,e.clientY];draw()};svg.onpointerup=()=>drag=null;
</script></html>"""
    return Template(page).substitute(
        title=esc(g.name), svg=svg, payload=safe, steps=steps
    ), "text/html"
