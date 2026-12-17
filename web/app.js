"use strict";
const $ = id => document.getElementById(id);
let sid = null, busy = false, proposal = null, trace = [];

async function api(path, body) {
  const response = await fetch(path, body === undefined ? {} : {method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(body)});
  const data = await response.json();
  if (!response.ok && !data.reply) throw new Error(data.error || "Request failed");
  return data;
}
function notice(text) { $("notice").hidden = !text; $("notice").textContent = text || ""; }
function messageContent(target, text) {
  const pattern=/\[([^\]\n]+)\]\((https?:\/\/[^\s)]+)\)|(https?:\/\/[^\s<>)]+)/g;
  let end=0;
  for(const match of text.matchAll(pattern)) {
    target.append(document.createTextNode(text.slice(end,match.index)));
    const raw=match[2]||match[3], url=raw.replace(/[.,;!?]+$/,"");
    let allowed=false;
    try{const parsed=new URL(url);allowed=["amazon.com","www.amazon.com"].includes(parsed.hostname)&&!parsed.username&&!parsed.password;}catch{}
    if(allowed){const a=document.createElement("a");a.href=url;a.textContent=match[1]||url;a.target="_blank";a.rel="noopener noreferrer";target.append(a,document.createTextNode(raw.slice(url.length)));}
    else target.append(document.createTextNode(match[0]));
    end=match.index+match[0].length;
  }
  target.append(document.createTextNode(text.slice(end)));
}
function bubble(role, text, error=false) {
  $("welcome")?.remove();
  const el = document.createElement("div"); el.className = "bubble " + role + (error ? " error" : "");
  const label=document.createElement("span"); label.className="role"; label.textContent=role === "user" ? "You" : "Catalog assistant";
  const content=document.createElement("div"); messageContent(content,text);
  el.append(label,content); $("messages").append(el); el.scrollIntoView({block:"end"}); return el;
}
function setBusy(value) { busy=value; $("send").disabled=value; $("message-input").disabled=value; $("confirm").disabled=value; $("new-chat").disabled=value; $("mobile-new").disabled=value; $("mobile-history").disabled=value; document.querySelectorAll("[data-prompt],.product button,#history button").forEach(b=>b.disabled=value); }
function showState(state) {
  $("session-state").textContent=JSON.stringify(state,null,2); proposal=state.proposal;
  $("proposal").hidden=!proposal; $("proposal-name").textContent=proposal?.name || "";
  $("selection").hidden=!state.selection; $("selection").textContent=state.selection ? "Saved shortlist: "+state.selection.name : "";
}
function products(items=[]) {
  $("products").replaceChildren(); $("product-count").textContent=items.length+" product"+(items.length===1?"":"s");
  if (!items.length) {const empty=document.createElement("p");empty.className="empty-evidence";empty.textContent="Products will appear here after a search or comparison.";$("products").append(empty);}
  for (const p of items) {
    const card=document.createElement("article");card.className="product";
    for (const [tag,cls,text] of [["span","brand-label",p.brand || "Catalog listing"],["h3","",p.name],["span","product-id",p.id],["p","",(p.features || p.description || "No additional description in this record.").slice(0,340)],["span","unknown","Price and stock unverified"]]) {
      const node=document.createElement(tag);node.className=cls;node.textContent=text;card.append(node);
    }
    const link=document.createElement("a");link.textContent="View source listing";link.href="https://www.amazon.com/dp/"+encodeURIComponent(p.id);link.target="_blank";link.rel="noopener noreferrer";card.append(link);
    const button=document.createElement("button");button.textContent="Choose for shortlist";button.disabled=busy;button.addEventListener("click",()=>send("Select "+p.id+" for my shortlist."));card.append(button);
    $("products").append(card);
  }
}
function showTrace(events) {
  trace=events; $("trace").textContent=JSON.stringify(events,null,2);
  const calls=events.filter(e=>e.type==="model_response"), tools=events.filter(e=>e.type==="tool_result");
  const metrics=[["Model calls",calls.length],["Tool calls",tools.length],["Model time",(calls.reduce((a,e)=>a+e.latency_ms,0)/1000).toFixed(1)+"s"],["Output tokens",calls.reduce((a,e)=>a+(e.usage.output_tokens||0),0)]];
  $("metrics").replaceChildren(...metrics.map(([label,value])=>{const el=document.createElement("div");el.textContent=label;const v=document.createElement("strong");v.textContent=value;el.append(v);return el;}));
}
async function history() {
  const data=await api("/conversations"); $("history").replaceChildren();
  $("mobile-history").replaceChildren(new Option("Open conversation…",""));
  for (const entry of data.conversations) {const b=document.createElement("button");b.textContent=entry.title;b.title=entry.title;b.className=entry.id===sid?"active":"";b.disabled=busy;b.addEventListener("click",()=>load(entry.id));$("history").append(b);$("mobile-history").append(new Option(entry.title,entry.id));}
  $("mobile-history").value=sid||"";
}
async function load(id) {
  if(busy)return;
  try {const data=await api("/conversations/"+id);sid=id;localStorage.setItem("product-lab-session",sid);$("messages").replaceChildren();for(const m of data.messages)bubble(m.role,m.content);showState(data.state);products(data.products);showTrace((await api("/conversations/"+sid+"/events")).events);await history();notice("");}catch(e){notice(e.message);}
}
async function newChat() {if(busy)return;const data=await api("/conversations",{});sid=data.id;localStorage.setItem("product-lab-session",sid);$("messages").replaceChildren();bubble("assistant","What product are you looking for? Tell me what matters to you, and I’ll help compare the available evidence.");products([]);showState(data);showTrace([]);await history();}
async function send(text) {
  if(busy || !text.trim())return;
  setBusy(true); let pending;
  try {
    if(!sid){const data=await api("/conversations",{});sid=data.id;localStorage.setItem("product-lab-session",sid);}
    notice("");bubble("user",text);$("message-input").value="";
    pending=bubble("assistant","Searching and checking the catalog…");pending.classList.add("busy");
    const result=await api("/conversations/"+sid+"/messages",{request_id:crypto.randomUUID(),message:text});pending.remove();bubble("assistant",result.reply,!result.ok);showState(result.state);products(result.products);showTrace(result.trace);if(!result.ok)notice("This turn did not complete. See Developer view for the recorded cause.");}
  catch(e){pending?.remove();bubble("assistant",e.message,true);notice("The local service may have stopped. Check its terminal and resource stop report before restarting.");}
  finally{setBusy(false);await history().catch(()=>{});$("message-input").focus();}
}
$("composer").addEventListener("submit",e=>{e.preventDefault();send($("message-input").value);});
$("message-input").addEventListener("keydown",e=>{if(e.key==="Enter"&&!e.shiftKey){e.preventDefault();send(e.target.value);}});
document.querySelectorAll("[data-prompt]").forEach(b=>b.addEventListener("click",()=>send(b.dataset.prompt)));
$("new-chat").addEventListener("click",()=>newChat().catch(e=>notice(e.message)));
$("mobile-new").addEventListener("click",()=>newChat().catch(e=>notice(e.message)));
$("mobile-history").addEventListener("change",e=>{if(e.target.value)load(e.target.value);});
$("inspect-toggle").addEventListener("click",()=>{const open=$("inspector").hidden;$("inspector").hidden=!open;$("inspect-toggle").setAttribute("aria-expanded",String(open));if(open)$("inspector").scrollIntoView({block:"start"});});
$("refresh-trace").addEventListener("click",async()=>{if(sid)try{showTrace((await api("/conversations/"+sid+"/events")).events);}catch(e){notice(e.message);}});
$("confirm").addEventListener("click",async()=>{if(!proposal||busy)return;setBusy(true);try{const result=await api("/conversations/"+sid+"/confirm",{request_id:crypto.randomUUID(),proposal_id:proposal.proposal_id});bubble("assistant",result.reply,!result.ok);showState(result.state);showTrace(result.trace);}catch(e){notice(e.message);}finally{setBusy(false);}});
async function health(){try{const h=await api("/health");$("model-status").textContent=(h.model||"Scripted routing")+" · "+h.model_status+" · "+h.products+" catalog records";if(h.model_status==="offline"||h.model_status==="model_missing")notice("The selected local model is not ready. Start the guarded local launcher from your terminal.");}catch(e){$("model-status").textContent="Local service unavailable";}}
(async()=>{await health();const previous=localStorage.getItem("product-lab-session");if(previous)await load(previous);else await history();})();
setInterval(health,15000);
