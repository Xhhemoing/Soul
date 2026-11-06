import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
const here=path.dirname(fileURLToPath(import.meta.url));
const root=path.resolve(here,"../..");
const data=JSON.parse(fs.readFileSync(path.join(here,"diagram-data.json"),"utf8"));
const labels={"known":"现有能力","mixed":"已有基础 + 待验证／扩展","design":"设计规则／逻辑职责","candidate":"候选，暂不实施","boundary":"授权／数据边界","deferred":"后置／保持冻结"};
const colors={"known":"var(--success,#218567)","mixed":"var(--info,#287bb5)","design":"var(--primary,#6c5ec7)","candidate":"var(--warning,#a37317)","boundary":"var(--destructive,#b94b57)","deferred":"var(--muted-foreground,#667085)"};
const svgCss="svg{font-family:var(--font-sans,\"Microsoft YaHei\",\"PingFang SC\",Arial,sans-serif);color:var(--foreground,#202a3c)}\n.frame{fill:var(--card,#f6f8fb);fill-opacity:.65;stroke:var(--border,#ccd4df);stroke-width:1.2}\n.groupTitle{fill:var(--foreground,#202a3c);font-size:19px;font-weight:700}\n.groupSub{fill:var(--muted-foreground,#667085);font-size:13px}\n.box{fill:var(--background,#fff);stroke-width:1.7}\n.node{cursor:pointer}.node:hover .box,.node:focus .box{stroke-width:3.2}\n.nodeTitle{fill:var(--foreground,#202a3c);font-size:18px;font-weight:650}\n.nodeLine{fill:var(--foreground,#364259);font-size:14.8px}\n.edge{fill:none;stroke:var(--muted-foreground,#7b879a);stroke-width:1.6;stroke-linejoin:round}\n.edgeLabel{fill:var(--muted-foreground,#5e6e85);font-size:12.5px;paint-order:stroke;stroke:var(--background,#fff);stroke-width:4px;stroke-linejoin:round}\n.note{fill:var(--muted-foreground,#667085);font-size:15px}";
function esc(s){return String(s??"").replaceAll("&","&amp;").replaceAll("<","&lt;").replaceAll(">","&gt;").replaceAll('"',"&quot;");}
function xy(n,side){return side==="left"?[n.x,n.y+n.h/2]:side==="right"?[n.x+n.w,n.y+n.h/2]:side==="top"?[n.x+n.w/2,n.y]:[n.x+n.w/2,n.y+n.h];}
function wrap(s,max=38){const lines=[];let line="",units=0;for(const c of s){const u=/[\u2E80-\u9FFF\uFF00-\uFFEF]/.test(c)?2:1;if(units+u>max){lines.push(line);line="";units=0;}line+=c;units+=u;}if(line)lines.push(line);return lines;}
function svg(d){
 const out=[`<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ${d.width} ${d.height}" width="${d.width}" height="${d.height}" role="img" aria-labelledby="${d.id}-title ${d.id}-desc"><title id="${d.id}-title">Soul v0.5 — ${esc(d.title)}</title><desc id="${d.id}-desc">${esc(d.subtitle)} 实线是关系或数据流，不代表全链已交付；虚线是条件性路径。状态由节点颜色与详情标明。</desc><style>${svgCss}</style><defs><marker id="${d.id}-arrow" markerWidth="8" markerHeight="8" refX="7" refY="4" orient="auto-start-reverse"><path d="M1,1 L7,4 L1,7 Z" fill="var(--muted-foreground,#7b879a)"/></marker></defs>`];
 for(const g of d.groups){out.push(`<rect class="frame" x="${g.x}" y="${g.y}" width="${g.w}" height="${g.h}" rx="14"/><text class="groupTitle" x="${g.x+16}" y="${g.y+28}">${esc(g.title)}</text>`);if(g.sub)out.push(`<text class="groupSub" x="${g.x+16}" y="${g.y+47}">${esc(g.sub)}</text>`);}
 for(const e of d.edges){
  const f=d.nodes.find(n=>n.id===e.from),t=d.nodes.find(n=>n.id===e.to);if(!f||!t)throw Error("Missing node "+d.id);
  const a=xy(f,e.start||"bottom"),b=xy(t,e.end||"top");
  const pts=e.via?[a,...e.via,b]:(a[0]===b[0]||a[1]===b[1])?[a,b]:[a,[a[0],(a[1]+b[1])/2],[b[0],(a[1]+b[1])/2],b];
  out.push(`<path class="edge" d="${pts.map((p,i)=>(i?"L":"M")+p.join(",")).join(" ")}" ${e.dash?'stroke-dasharray="6 5"':""} marker-end="url(#${d.id}-arrow)"/>`);
  if(e.label){const p=e.labelAt||[(a[0]+b[0])/2-5,(a[1]+b[1])/2-7];out.push(`<text class="edgeLabel" x="${p[0]}" y="${p[1]}" text-anchor="middle">${esc(e.label)}</text>`);}
 }
 for(const n of d.nodes){
  out.push(`<g class="node" data-node="${n.id}" tabindex="0" role="button" aria-label="${esc(n.title+"，"+labels[n.status]+"，"+n.detail)}"><title>${esc(labels[n.status]+" · "+n.ref+"\n"+n.detail)}</title><rect class="box" x="${n.x}" y="${n.y}" width="${n.w}" height="${n.h}" rx="10" style="stroke:${colors[n.status]}" ${["candidate","deferred"].includes(n.status)?'stroke-dasharray="5 4"':""}/><circle cx="${n.x+n.w-12}" cy="${n.y+12}" r="3.5" style="fill:${colors[n.status]}"/><text class="nodeTitle" x="${n.x+14}" y="${n.y+27}">${esc(n.title)}</text>`);
  n.lines.forEach((s,i)=>out.push(`<text class="nodeLine" x="${n.x+14}" y="${n.y+52+i*21}">${esc(s)}</text>`));out.push("</g>");
 }
 for(const n of d.notes){out.push(`<g><path d="M${n.x},${n.y-17} v${wrap(n.text,Math.floor(n.w/7.7)).length*23+8}" stroke="var(--border,#ccd4df)" stroke-width="3"/>`);wrap(n.text,Math.floor((n.w-22)/7.7)).forEach((s,i)=>out.push(`<text class="note" x="${n.x+12}" y="${n.y+i*23}">${esc(s)}</text>`));out.push("</g>");}
 const lx=[28,180,412,614,806,960];
 Object.entries(labels).forEach(([k,v],i)=>out.push(`<circle cx="${lx[i]}" cy="${d.height-16}" r="4" style="fill:${colors[k]}"/><text class="groupSub" x="${lx[i]+10}" y="${d.height-12}">${esc(i===1?'已有基础 / 待验证':i===2?'设计规则':i===3?'候选未实施':i===4?'边界':i===5?'后置 / 冻结':v)}</text>`));
 out.push("</svg>");return out.join("\n");
}
function mermaid(d){
 const out=["flowchart TB"];
 for(let i=0;i<d.groups.length;i++){const g=d.groups[i];out.push(`  subgraph ${d.id}_g${i}["${g.title}"]`,"    direction LR");for(const n of d.nodes.filter(n=>n.x>=g.x&&n.y>=g.y&&n.x+n.w<=g.x+g.w&&n.y+n.h<=g.y+g.h))out.push(`    ${n.id}["${esc(n.title)}<br/>${n.lines.map(esc).join("<br/>")}"]:::${n.status}`);out.push("  end");}
 for(const n of d.nodes.filter(n=>!d.groups.some(g=>n.x>=g.x&&n.y>=g.y&&n.x+n.w<=g.x+g.w&&n.y+n.h<=g.y+g.h)))out.push(`  ${n.id}["${esc(n.title)}<br/>${n.lines.map(esc).join("<br/>")}"]:::${n.status}`);
 for(const e of d.edges)out.push(`  ${e.from} ${e.dash?(e.label?'-. "'+e.label+'" .->':"-.->"):(e.label?'-- "'+e.label+'" -->':"-->")} ${e.to}`);
 out.push("  classDef known fill:#effaf4,stroke:#218567,color:#173c2a","  classDef mixed fill:#eef6fd,stroke:#287bb5,color:#183b56","  classDef design fill:#f4f1fd,stroke:#6c5ec7,color:#35295d","  classDef candidate fill:#fffaec,stroke:#a37317,color:#5a421b,stroke-dasharray:5 4","  classDef boundary fill:#fff2f3,stroke:#b94b57,color:#612936","  classDef deferred fill:#f3f4f6,stroke:#667085,color:#344054,stroke-dasharray:5 4");
 return out.join("\n");
}
function build(data){
 const svgs=data.map(svg);
 const legend=Object.entries(labels).map(([k,v])=>`<span><i style="background:${colors[k]}"></i>${v}</span>`).join("");
 const payload=JSON.stringify({data,svgs,labels}).replaceAll("<","\\u003c");
 const html=`<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"/><meta name="viewport" content="width=device-width,initial-scale=1"/><title>Soul v0.5 · 详细框架图</title><style>
:root{--diagram-gap:12px}*{box-sizing:border-box}body{margin:0;color:var(--foreground,#202a3c);font-family:var(--font-sans,"Microsoft YaHei",Arial,sans-serif);font-size:14px;line-height:1.6}p{margin:8px 0}.meta{color:var(--muted-foreground,#667085);font-size:12px}.nav{display:flex;gap:6px;flex-wrap:wrap;margin:10px 0}
button{font:inherit;cursor:pointer;border:1px solid var(--border,#ccd4df);border-radius:var(--radius,8px);background:var(--card,#f6f8fb);color:var(--foreground,#202a3c);padding:7px 10px}
button[aria-selected=true]{border-color:var(--primary,#6c5ec7);color:var(--primary,#6c5ec7);font-weight:700}button:focus-visible,input:focus-visible{outline:2px solid var(--ring,#6c5ec7);outline-offset:2px}
.toolbar{display:flex;gap:10px;align-items:center;flex-wrap:wrap;margin:8px 0}.toolbar input{width:110px;accent-color:var(--primary,#6c5ec7)}.toolbar output{min-width:38px;font-variant-numeric:tabular-nums}
.legend{display:flex;flex-wrap:wrap;gap:4px 16px;font-size:12px;color:var(--muted-foreground,#667085);margin:10px 0}.legend span{display:inline-flex;align-items:center;gap:5px}.legend i{display:inline-block;width:8px;height:8px;border-radius:3px}
.viewport{width:100%;height:900px;overflow:auto;overscroll-behavior:contain;border:1px solid var(--border,#ccd4df);border-radius:var(--radius,10px);background:var(--background,#fff)}.viewport svg{display:block;width:100%;height:auto;max-width:none}
.details{margin-top:12px;padding:16px;border:1px solid var(--border,#ccd4df);border-radius:var(--radius,10px);background:var(--card,#f6f8fb);min-height:145px}.details h3{margin:0 0 4px;font-size:16px}.details p{margin:7px 0}.detail-meta{font-size:12px;color:var(--muted-foreground,#667085)}
@media(max-width:500px){.viewport{height:650px}.viewport svg{min-width:680px}.nav button{padding:6px 8px;font-size:12px}}
@media print{.nav,.toolbar,.details{display:none}.viewport{height:auto;overflow:visible;border:0}.viewport svg{width:100%!important;min-width:0}}
</style></head><body>
<div class="meta">Soul v0.5 · 最终设计映射 · 暂不实施 · 源码基点 8555658</div>
<nav class="nav" role="tablist" aria-label="框架视图">${data.map((d,i)=>`<button role="tab" data-view="${i}" aria-selected="${i===0}">${esc(d.title.replace(/^\d+ · /,""))}</button>`).join("")}</nav>
<p id="subtitle"></p><div class="legend">${legend}</div>
<div class="toolbar"><label for="zoom">缩放</label><input id="zoom" type="range" min="75" max="200" step="5" value="100"/><output id="scale">100%</output><button id="fit">适合宽度</button><button id="download">保存当前 SVG</button><span class="meta">点击模块查看依据；放大后可上下左右滚动</span></div>
<div class="viewport" id="viewport" role="region" aria-label="可缩放框架图" tabindex="0"></div>
<section class="details" id="details" aria-live="polite"></section>
<p class="meta">实线表示职责关系或数据流；虚线表示条件性、反馈或后续路径。是否已实现由颜色和详情判定，不能仅看箭头。图中候选均不构成开工或数据授权。</p>
<script>
const payload=${payload};let current=0;
const viewport=document.getElementById('viewport'),details=document.getElementById('details'),zoom=document.getElementById('zoom'),scale=document.getElementById('scale');
function detail(n){details.replaceChildren();const h=document.createElement('h3');h.textContent=n?n.title:payload.data[current].title;const m=document.createElement('div');m.className='detail-meta';m.textContent=n?(payload.labels[n.status]+' · 设计依据 '+n.ref):'选择图中任意模块，查看职责、限制和 v0.5 对应章节';const p=document.createElement('p');p.textContent=n?n.detail:payload.data[current].subtitle;details.append(h,m,p);}
function resize(){viewport.querySelector('svg').style.width=zoom.value+'%';viewport.style.height=Math.min(1450,Math.ceil(payload.data[current].height*Math.max(viewport.clientWidth,window.innerWidth<=500?680:0)/payload.data[current].width)+12)+'px';scale.textContent=zoom.value+'%';}
function show(i){current=i;viewport.innerHTML=payload.svgs[i];viewport.scrollTo(0,0);document.getElementById('subtitle').textContent=payload.data[i].subtitle;document.querySelectorAll('[data-view]').forEach(b=>b.setAttribute('aria-selected',String(Number(b.dataset.view)===i)));zoom.value='100';resize();detail(null);}
document.querySelectorAll('[data-view]').forEach(b=>b.addEventListener('click',()=>show(Number(b.dataset.view))));
function select(e){const g=e.target.closest('[data-node]');if(g)detail(payload.data[current].nodes.find(n=>n.id===g.dataset.node));}
viewport.addEventListener('click',select);viewport.addEventListener('keydown',e=>{if(e.key==='Enter'||e.key===' '){if(e.target.closest('[data-node]')){e.preventDefault();select(e);}}});
zoom.addEventListener('input',resize);document.getElementById('fit').addEventListener('click',()=>{zoom.value='100';resize();viewport.scrollTo(0,0);});
document.getElementById('download').addEventListener('click',()=>{const url=URL.createObjectURL(new Blob([payload.svgs[current]],{type:'image/svg+xml;charset=utf-8'}));const a=document.createElement('a');a.href=url;a.download='soul-v0.5-'+payload.data[current].id+'.svg';a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);});
show(0);
</script></body></html>`;
 const md=["# Soul v0.5 详细框架图","","依据：[v0.5 最终详细设计](2026-11-04-perception-modeling-v0.5.md)。状态：仅将已完成设计可视化，不新增能力或开工授权；现有质量与待验证项以原文为准。","","[打开交互图：切换视图、缩放、查看节点说明](2026-11-05-perception-modeling-v0.5-framework.html)。交互图离线可用，不加载远程脚本或字体。","","图例区分现有能力、已有基础但待验证／扩展、设计规则、候选未实施、授权／数据边界、后置或冻结。配色随主题变化，以图例文字和节点详情为准；候选与后置采用虚框。实线表示关系，不代表该全链已交付；虚线表示条件、反馈或后续关系。","","五张图的布局与 Mermaid 源码来自同一份 diagram-data.json。SVG 使用固定布局便于阅读；Mermaid 是可编辑的关系源，自动布局可能不同。未使用 Mermaid CLI 渲染 SVG。",""];
 data.forEach(d=>{md.push("## "+d.title,"",d.subtitle,"",`![${d.title}](assets/soul-v0.5-framework/${d.id}.svg)`,"",`[SVG 矢量图](assets/soul-v0.5-framework/${d.id}.svg) · [Mermaid 源文件](assets/soul-v0.5-framework/${d.id}.mmd)`,"","```mermaid",mermaid(d),"```","","| 模块 | 状态 | 职责、限制与依据 |","| --- | --- | --- |");d.nodes.forEach(n=>md.push(`| ${n.title.replaceAll("|","/")} | ${labels[n.status]} | ${n.detail.replaceAll("|","/")}（${n.ref}） |`));md.push("");});
 md.push("## 验证与维护","","- 本次是文档可视化；未修改应用、读取真实来源或进行模型质量实验。图面依据已由独立只读 agent 核对关键依赖与边界。","- 主分析与敏感性集合、C4 独立路径、D109 typed/说明 Memory、墓碑摘要与副本清除均按最终 v0.5 表达。","- 无本地 Mermaid CLI；可编辑源使用基础 flowchart 语法。SVG 由随附生成器固定布局输出，XML 与尺寸检查、工具渲染预览分别验证，不把它说成 Mermaid 编译通过。","- 重生成：在本文件目录下执行 node assets/soul-v0.5-framework/render.mjs；文本均以 UTF-8 读写。不安装依赖、不出网。","","源数据：[diagram-data.json](assets/soul-v0.5-framework/diagram-data.json)；生成器：[render.mjs](assets/soul-v0.5-framework/render.mjs)。","");
 return {svgs,html,md:md.join("\n")};
}
const out=build(data);
data.forEach((d,i)=>{fs.writeFileSync(path.join(here,d.id+".svg"),out.svgs[i],"utf8");fs.writeFileSync(path.join(here,d.id+".mmd"),mermaid(d)+"\n","utf8");});
fs.writeFileSync(path.join(root,"2026-11-05-perception-modeling-v0.5-framework.html"),out.html,"utf8");
fs.writeFileSync(path.join(root,"2026-11-05-perception-modeling-v0.5-framework.md"),out.md,"utf8");
console.log(JSON.stringify({views:data.length,nodes:data.reduce((s,d)=>s+d.nodes.length,0),htmlBytes:Buffer.byteLength(out.html),output:root}));
