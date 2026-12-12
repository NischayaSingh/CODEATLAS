// Export whatever diagram is on screen as standalone SVG, PNG or interactive HTML.

export type Drawing = {
  svg: string;
  width: number;
  height: number;
  name: string;
};

let current: (() => Drawing | null) | null = null;

/** The visible diagram registers itself so the header Export menu can use it. */
export function registerDiagram(provider: () => Drawing | null) {
  current = provider;
  return () => {
    if (current === provider) current = null;
  };
}

export const currentDiagram = () => current?.() ?? null;

export function escapeXml(text: string) {
  return text
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

export function download(blob: Blob, name: string) {
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = name;
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

// The viewer needs no server: drag to pan, wheel to zoom, click to trace links.
const viewer = `
const svg=document.querySelector('svg'),info=document.getElementById('info');
const nodes=[...svg.querySelectorAll('[data-node]')],links=[...svg.querySelectorAll('[data-src]')];
let box=svg.getAttribute('viewBox').split(' ').map(Number),start;
const apply=()=>svg.setAttribute('viewBox',box.join(' '));
svg.addEventListener('wheel',e=>{e.preventDefault();const f=e.deltaY<0?0.9:1.1,r=svg.getBoundingClientRect(),s=Math.max(box[2]/r.width,box[3]/r.height),x=box[0]+(e.clientX-r.left)*s,y=box[1]+(e.clientY-r.top)*s;box=[x-(x-box[0])*f,y-(y-box[1])*f,box[2]*f,box[3]*f];apply()},{passive:false});
svg.addEventListener('pointerdown',e=>{start=[e.clientX,e.clientY]});
svg.addEventListener('pointermove',e=>{if(!start||!e.buttons)return;const r=svg.getBoundingClientRect(),s=Math.max(box[2]/r.width,box[3]/r.height);box[0]-=(e.clientX-start[0])*s;box[1]-=(e.clientY-start[1])*s;start=[e.clientX,e.clientY];apply()});
function trace(id){const near=new Set([id]);for(const way of[['src','dst'],['dst','src']]){const todo=[id];while(todo.length){const at=todo.pop();for(const l of links)if(l.dataset[way[0]]===at&&!near.has(l.dataset[way[1]])){near.add(l.dataset[way[1]]);todo.push(l.dataset[way[1]])}}}
nodes.forEach(n=>n.style.opacity=!id||near.has(n.dataset.node)?1:.18);links.forEach(l=>l.style.opacity=!id||(near.has(l.dataset.src)&&near.has(l.dataset.dst))?1:.06)}
nodes.forEach(n=>{n.style.cursor='pointer';n.addEventListener('click',e=>{e.stopPropagation();trace(n.dataset.node);info.textContent=n.querySelector('title')?.textContent||n.dataset.node})});
svg.addEventListener('dblclick',()=>{trace('');info.textContent=''});
document.getElementById('find').addEventListener('input',e=>{const q=e.target.value.toLowerCase();nodes.forEach(n=>n.style.opacity=!q||n.textContent.toLowerCase().includes(q)?1:.18)});
`;

export async function exportDrawing(
  drawing: Drawing,
  format: "svg" | "png" | "html",
) {
  const file = drawing.name.replace(/[^\w-]+/g, "-") || "codeatlas";
  if (format === "svg") {
    download(new Blob([drawing.svg], { type: "image/svg+xml" }), file + ".svg");
    return;
  }
  if (format === "html") {
    const light = document.body.classList.contains("light");
    const [bg, text, line, field] = light
      ? ["#f5f1e8", "#1f2a37", "#d9cfba", "#fffdf8"]
      : ["#12161c", "#ece5d6", "#343c47", "#181d24"];
    const page = `<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width"><title>${escapeXml(drawing.name)}</title><style>body{margin:0;background:${bg};color:${text};font:14px system-ui}header{display:flex;gap:16px;align-items:center;padding:10px 16px;flex-wrap:wrap}input{padding:6px 10px;border-radius:3px;border:1px solid ${line};background:${field};color:inherit}svg{display:block;width:100vw;height:calc(100vh - 56px);touch-action:none;cursor:grab}</style><header><strong>${escapeXml(drawing.name)}</strong><input id="find" placeholder="Search diagram" aria-label="Search diagram"><span>Drag to pan · scroll to zoom · click to trace · double-click to reset</span><output id="info"></output></header>${drawing.svg}<script>${viewer}</script></html>`;
    download(new Blob([page], { type: "text/html" }), file + ".html");
    return;
  }
  const url = URL.createObjectURL(
    new Blob([drawing.svg], { type: "image/svg+xml" }),
  );
  try {
    const image = new Image();
    await new Promise((done, failed) => {
      image.onload = done;
      image.onerror = () => failed(Error("PNG rendering failed"));
      image.src = url;
    });
    // Stay within browser canvas limits for very large diagrams.
    const scale = Math.min(2, 8000 / Math.max(drawing.width, drawing.height));
    const canvas = document.createElement("canvas");
    canvas.width = Math.ceil(drawing.width * scale);
    canvas.height = Math.ceil(drawing.height * scale);
    canvas
      .getContext("2d")!
      .drawImage(image, 0, 0, canvas.width, canvas.height);
    const blob = await new Promise<Blob | null>((done) =>
      canvas.toBlob(done, "image/png"),
    );
    if (!blob) throw Error("PNG rendering failed");
    download(blob, file + ".png");
  } finally {
    URL.revokeObjectURL(url);
  }
}
