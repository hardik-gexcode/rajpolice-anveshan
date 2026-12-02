"use strict";

const $ = (selector) => document.querySelector(selector);
const nav = [
  ["home","⌂","Home"],["desk","▣","Case desk"],["statements","▤","Statements"],
  ["risk","◈","Mule risk"],["trail","↗","Money trail"],["infra","◎","Infrastructure"],
  ["joint","⌘","Joint graph"],["requests","≡","Lawful requests"],["report","⇩","Case report"]
  ,["intake","↥","Case intake"],["validation","◩","Model validation"],["judge","✓","Judge check"]
];
const state = {data:null, tab:"desk", ack:"", rule:"FIFO", account:"", utr:"", q:"", page:0,
  activityRange:"3M", activityMeasure:"payments", portable:false, preview:null, statements:new Map(), restricted:null, focus:"", layers:new Set(["money","infrastructure","bridge","cross-case","pending"])};
const fmt = new Intl.NumberFormat("en-IN",{style:"currency",currency:"INR",maximumFractionDigits:2,minimumFractionDigits:0});
const dates = new Intl.DateTimeFormat("en-IN",{dateStyle:"medium",timeZone:"Asia/Kolkata"});
const clock = new Intl.DateTimeFormat("en-IN",{timeStyle:"short",timeZone:"Asia/Kolkata"});
const esc = v => String(v ?? "").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"})[c]);
const rs = value => fmt.format((value || 0) / 100);
const when = (time, precision) => time ? dates.format(new Date(time)) + (precision === "date" ? " · date only" : " · "+clock.format(new Date(time))+" IST") : "Unavailable";
const ok = (...values) => !state.q || values.some(v=>String(v??"").toLowerCase().includes(state.q));
const scoped = x => !state.ack || !x.ack || x.ack === state.ack;
const claims = () => state.data.claims.filter(scoped);
const label = a => state.data.statements[a]?.owner || a;
const nice = v => String(v??"").replaceAll("_"," ").toLowerCase().replace(/^\w/,c=>c.toUpperCase());
const code = v => `<span class="mono">${esc(v)}</span>`;
const small = v => `<small>${esc(v)}</small>`;
const pill = (v,k="") => `<span class="pill ${k}">${esc(v)}</span>`;
const blank = v => `<p class="empty">${esc(v)}</p>`;
const btn = (t,a,v="",p=false) => `<button type="button" class="action${p?" primary":""}" data-action="${a}" data-value="${esc(v)}">${esc(t)}</button>`;
const options = (items,v) => items.map(([a,b])=>`<option value="${esc(a)}"${a===v?" selected":""}>${esc(b)}</option>`).join("");
const table = (heads,rows) => rows.length ? `<div class="table-wrap"><table><thead><tr>${heads.map(h=>`<th scope="col">${esc(h)}</th>`).join("")}</tr></thead>
  <tbody>${rows.map(row=>`<tr>${row.map(x=>`<td>${x}</td>`).join("")}</tr>`).join("")}</tbody></table></div>` : blank("No records match this view.");
const panel = (t,body,subtitle="",extra="") => `<section class="panel"><header class="panel-head"><div><h2>${esc(t)}</h2>${subtitle?`<p class="secondary">${esc(subtitle)}</p>`:""}</div>${extra}</header>${body}</section>`;
const page = (t,sub,extra="") => `<div class="page-head"><div><h1>${esc(t)}</h1><p>${esc(sub)}</p></div>${extra}</div>`;
const metric = (t,v,sub) => `<article class="metric"><span>${esc(t)}</span><b>${esc(v)}</b><small>${esc(sub)}</small></article>`;
const filter = (t,a,v,on) => `<button class="filter" type="button" data-action="${a}" data-value="${esc(v)}" aria-pressed="${on}">${esc(t)}</button>`;
const methods = () => `<div class="pills" aria-label="Tracing method">${[["FIFO","FIFO"],["LIFO","LIFO"],["PRO","Pro rata"]].map(([k,v])=>filter(v,"rule",k,state.rule===k)).join("")}</div>`;
const ruleMeter = (score, label) => `<meter min="0" max="100" value="${score}" aria-label="${esc(label)}"></meter>`;
const refs = v => esc(Array.isArray(v)?v.join(" · "):v);
let resize, activityResize, graphZoom, toastTimer;
function notify(message) {
  const el=$("#toast");el.textContent=message;el.classList.add("show");
  clearTimeout(toastTimer);toastTimer=setTimeout(()=>el.classList.remove("show"),4500);
}
async function get(url, args) {
  const response=await fetch(appURL(url),{signal:AbortSignal.timeout(url.includes("/preview")?120000:20000),...args});
  if (!response.ok) {
    const info=await response.json().catch(()=>({}));
    throw new Error(info.error || "Request failed ("+response.status+")");
  }
  return response;
}
const appURL=url=>new URL(url.replace(/^\//,""),document.baseURI);
function hero(title, copy, kicker, extra="") {
  return `<section class="hero"><div><p class="eyebrow">${esc(kicker)}</p><h1>${esc(title)}</h1><p>${esc(copy)}</p>${extra}</div>
    <canvas id="hero-graph" role="img" aria-label="Illustration of evidence links"></canvas></section>`;
}
function home() {
  return hero("Follow the money. Find the infrastructure.","Trace reported payments and inspect evidence behind each link.",
    "Anveshan / PS05",btn("Open case desk","go","desk",true));
}
function desk() {
  const data=state.data, subject=data.case_metadata.find(c=>c.ack===state.ack), scope=claims();
  const summary={}; const totals=[];
  for (const [rule,run] of Object.entries(data.trails)) {
    let sum=0;
    for (const root of run.roots.filter(scoped)) for (const [a,amount] of Object.entries(root.held)) {
      (summary[a] ??= {FIFO:0,LIFO:0,PRO:0})[rule]+=amount;sum+=amount;
    }
    totals.push(sum);
  }
  const rank=Object.entries(summary).map(([a,v])=>[a,Math.min(...Object.values(v)),Math.max(...Object.values(v))])
    .filter(([a])=>ok(a,label(a))).sort((a,b)=>b[1]-a[1]||b[2]-a[2]);
  const linked=new Set(data.trails.FIFO.edges.filter(scoped).flatMap(e=>[e.sender,e.receiver]).filter(a=>data.statements[a]));
  const timeline=data.timeline.filter(e=>scoped(e)&&ok(e.label,e.kind,e.ack));
  const events=state.q ? timeline.slice(0,12) : [
    ...timeline.filter(e=>e.kind==="registration"&&(!subject||subject.domains.includes(e.label))).slice(0,3),
    ...timeline.filter(e=>e.kind==="complaint_payment").slice(0,4)
  ].sort((a,b)=>a.time.localeCompare(b.time));
  const chronology=events.length ? `<div class="timeline">${events.map(e=>`<article><span class="marker ${e.kind==="registration"?"infra":""}"></span>
    <time datetime="${esc(e.time)}">${esc(dates.format(new Date(e.time)))}</time><div><strong>${esc(e.label)}</strong>${small(nice(e.kind))}</div></article>`).join("")}</div>` : blank("No timeline results.");
  const intake=data.intake;
  const routing=intake?'<div class="mt">'+panel("Intake receipt","<p>"+code(intake.receipt)+" · "+esc(intake.status)+"</p><p>"+esc(intake.routing.join(" · "))+"</p>",intake.delivery)+"</div>":"";
  return deskHeading(subject)+
    `<div class="cards">${metric("Reported loss",rs(scope.reduce((a,b)=>a+b.amount,0)),"From the complaint records")}
    ${metric("Verified UTRs",data.trails.FIFO.roots.filter(scoped).length+" / "+scope.length,"Matched to statement debits")}
    ${metric("Accounts in trace",linked.size,"Observed statements")}
    ${metric("Estimated funds held",rs(Math.min(...totals))+" – "+rs(Math.max(...totals)),"Range across three tracing rules")}</div>
    <div class="split">${panel("Hold-first list",table(["Account","Estimated range",""],rank.slice(0,9).map(([a,l,h])=>[
      " <strong>"+esc(label(a))+"</strong><br>"+code(a),`<span class="amount">${rs(l)} – ${rs(h)}</span>`,btn("Draft request","account-request",a)])),
      "Ranked by the amount held under every tracing rule.")}
    ${panel("Case timeline",chronology,"Registration and payment evidence in IST.")}</div>
    <div class="mt">${panel("Complaint register",table(["Acknowledgement","Reported payments","Domains",""],
      data.case_metadata.filter(scoped).filter(x=>ok(x.ack,x.description,...x.domains)).map(x=>[
      code(x.ack)+"<br>"+small(x.description),data.claims.filter(c=>c.ack===x.ack).length,refs(x.domains),btn("Open","ack",x.ack)])))}</div>`+routing;
}
function statements() {
  const list=Object.values(state.data.statements), current=state.data.statements[state.account];
  const data=state.preview||state.statements.get(state.account);
  const rows=(data?.rows||[]).filter(r=>ok(r.account,r.utr,r.counterparty,r.narration,r.source));
  const size=30, selected=Math.min(state.page,Math.max(0,Math.ceil(rows.length/size)-1));
  const select=`<div class="actions"><select id="account" aria-label="Select statement">${options(list.map(x=>[x.account,x.bank+" · "+x.account]),state.account)}</select>
    ${state.portable?pill("Offline snapshot"): '<label class="file-label" for="file">Preview a statement</label><input type="file" id="file" accept=".pdf,.xlsx,.csv" hidden>'}</div>`;
  let content=blank("Loading statement data…");
  if(data) content=`<div class="pills">${pill(data.rows.length+" rows")}${pill(data.issues.length?data.issues.length+" review flags":"Balances reconciled",data.issues.length?"ochre":"green")}</div>
    ${data.issues.length?`<details class="mt"><summary>Review source rows</summary><pre>${esc(data.issues.join("\n"))}</pre></details>`:""}
    <div class="mt">${table(["IST","Entry","Gross","Balance","Counterparty","UTR","Source"],rows.slice(selected*size,(selected+1)*size).map(r=>[
      esc(when(r.time,r.precision)),pill(r.direction,r.direction==="CR"?"green":"orange"),rs(r.amount_paise),rs(r.balance_paise),
      esc(r.counterparty)+"<br>"+small(r.narration),code(r.utr||"—"),small(r.source)+"<br>"+small(r.field_confidence.amount)]))}</div>
    ${rows.length>size?`<div class="actions mt">${selected>0?btn("Previous","page","-1"):""}${small("Page "+(selected+1)+" of "+Math.ceil(rows.length/size))}
      ${(selected+1)*size<rows.length?btn("Next","page","1"):""}</div>`:""}`;
  return page("Bank statements","Inspect normalized rows, balances and source evidence.",select)+
    panel(state.preview?"Upload preview · "+state.preview.bank:current?.owner||"Normalized statement",content,
      state.preview?"Load a case bundle to include this statement in a trace.":current?.source||"",state.preview?btn("Close preview","preview-close"):"")+
    (state.data.parse_errors.length?`<div class="mt">${panel("Import warnings",`<pre>${esc(state.data.parse_errors.map(e=>e.file+" · "+e.error).join("\n"))}</pre>`)}</div>`:"");
}
function accountReview(review, scoredRows) {
  if (!review) return "";
  const rows = review.accounts.filter(row=>ok(row.account,row.status,row.reported_layer));
  const layers = values => values.map(value=>"L"+value).join(", ") || "—";
  const weights=Object.entries(state.data.risk_weights||{});
  const calculation=weights.length?`<details class="mt"><summary>How the rule score is calculated</summary>
    <p>Score = min(100, sum of the weights for the rules that fire)). Each rule contributes once.</p>
    <p>${esc(weights.map(([rule,weight])=>rule+" "+weight).join(" · "))}</p>
    <p>FIFO uses oldest funds first. LIFO uses newest funds first. Pro rata allocates each debit in proportion to the funds present. These choices determine traced layers. The account risk score uses transaction evidence.</p>
    </details>`:"";
  return `<div class="mt">${panel("Selected account review", methods()+calculation+table(
    ["Account","Layer","Mule risk score","Evidence coverage","Review status","Supporting evidence"], [...rows.map(row=>[
      code(row.account),
      row.destination_layers.length?code(layers(row.destination_layers))+"<br>"+small("Complaint layer"):small("Unverified"),
      row.export_points!=null?ruleMeter(row.export_points,"Provisional rule points")+" "+pill(row.export_points+" points · provisional","ochre")+"<br>"+
        small(row.export_signals.map(signal=>signal.code+" +"+signal.points).join(" · ")):small("Unavailable"),
      small(row.complaints+" complaints · "+row.incoming+" incoming · "+row.outgoing+" onward"),
      pill(row.status,row.rapid_links.length?"ochre":"")+"<br>"+
        small(row.rapid_links.length+" time-ordered UTR links within "+review.rapid_window_minutes+" min")+
        (row.nonincreasing_time_links?"<br>"+small(row.nonincreasing_time_links+" timestamp conflicts"):""),
      row.evidence.length?`<details><summary>${row.matches} matching rows</summary>${
        (row.export_signals||[]).map(signal=>`<div class="detail-row"><strong>${esc(signal.code)} +${signal.points}</strong><br>
          ${small(signal.code==="RAPID" ? rs(signal.linked_debits_paise)+" linked out of "+rs(signal.credit_paise)
            : signal.recipients+" distinct recipients within "+signal.seconds+" seconds")}<br>
          ${small(signal.evidence.join(" · "))}</div>`).join("")
      }${
        row.rapid_links.slice(0,12).map(link=>`<div class="detail-row"><strong>${link.seconds}s onward</strong>
          <br>${small(link.credit+" → "+link.debit)}</div>`).join("")
      }${row.evidence.slice(0,20).map(item=>`<div class="detail-row">${esc(item.kind)}
        · ${code(item.outbound_ref||item.inbound_ref||"—")} · ${item.amount_paise===null?"—":rs(item.amount_paise)}
        <br>${small(item.source)}</div>`).join("")}
        ${row.matches>20?small("Showing the first 20 rows. The local review JSON has every match."):""}</details>`:small("No matching rows")
    ]),...scoredRows]), "The trace method updates statement-supported layers. Complaint layers and provisional points use the source rows shown."
  )}${review.files_skipped.length?panel("Account review coverage",small(review.files_skipped.length+" files skipped. See the review JSON for details.")):""}</div>`;
}
function risk(){
  const colors={High:"red",Medium:"orange",Watch:"ochre",Low:"green"};
  const rows=state.data.risk.filter(r=>(!state.priorityOnly||r.ml?.precision_first)&&ok(r.account,r.owner,r.bank,...r.signals.map(s=>s.code)));
  const scoredRows=rows.map(r=>[
      " <strong>"+esc(r.owner||r.bank)+"</strong><br>"+code(r.account)+"<br>"+small(r.bank),
      `${ruleMeter(r.score,"Rule score")} ${r.score} / 100<br>${pill(r.band,colors[r.band])}`,
      r.signals.length?`<details><summary>${esc(r.signals.map(s=>s.code).join(", "))}</summary>${r.signals.map(s=>`<div class="detail-row">
        <strong>${esc(s.code)} +${s.weight}</strong><p>${esc(s.description)}</p>${small(nice(s.basis))}<br>${small(s.evidence.join(" · "))}</div>`).join("")}</details>`:small("No rule triggered."),
      r.ml?pill(r.ml.precision_first?"Precision-first":r.ml.triage?"Review suggested":"Below threshold",r.ml.triage?"ochre":"")+"<br>"+
        small("Boost "+r.ml.synthetic_boost_score.toFixed(3)+" · anomaly "+r.ml.isolation_score.toFixed(3)):small("Rules only")
    ]);
  const title=page("Mule risk board","Review account scores and the source transactions behind each flag.");
  if(state.data.account_review){
    const depthByAccount=new Map();
    const traceLabel=state.rule==="PRO"?"Pro rata":state.rule;
    for(const edge of state.data.trails[state.rule].edges.filter(scoped)){
      if(!edge.traced_paise||edge.kind==="RETURN_TO_VICTIM")continue;
      if(!depthByAccount.has(edge.receiver))depthByAccount.set(edge.receiver,new Set());
      depthByAccount.get(edge.receiver).add(edge.layer+1);
    }
    return title+accountReview(state.data.account_review,scoredRows.map(([account,score,evidence,triage],index)=>{
      const depths=[...(depthByAccount.get(rows[index].account)||[])].sort((a,b)=>a-b);
      return [account,depths.length?code(depths.map(n=>"L"+n).join(", "))+"<br>"+small(traceLabel+" trail"):small("No traced layer"),
        score,small("Bank statement"),triage,evidence];
    }));
  }
  return title+panel("Account evidence",table(["Account","Rule score","Triggered evidence","Model triage"],scoredRows),
    "Scores support triage. The baseline was evaluated on independent synthetic cases.",
    state.data.model_evaluation?filter("Precision-first only","priority","",Boolean(state.priorityOnly)):"");
}
function graphShell(name) {
  return `<div class="graph-tools"><label>${phrase("Layout","लेआउट")} <select id="graph-layout" aria-label="Graph layout">
    ${options([["landscape",phrase("Landscape","क्षैतिज")],["vertical",phrase("Vertical","ऊर्ध्वाधर")]],state.graphLayout)}</select></label>
    ${btn("−","zoom","out")}${btn("+","zoom","in")}${btn("Reset view","zoom","reset")}</div>
    <canvas id="graph" class="graph ${state.graphLayout==="vertical"?"graph-vertical":""}" tabindex="0" aria-label="${esc(name)} graph"></canvas>
    <div class="graph-legend"><span>Orange · money</span><span>Green · infrastructure</span><span>Gold · bridge</span><span>Violet · cross-case</span><span>Dashed grey · pending</span></div>`;
}
function trailData(filtered=true) {
  return state.data.trails[state.rule].edges.filter(e=>scoped(e)&&e.victim_utr===state.utr&&
    ok(e.victim_utr,e.transfer_utr,e.sender,e.receiver,e.kind,label(e.sender),label(e.receiver))&&
    (!filtered||((state.trailHop===""||e.layer===Number(state.trailHop))&&
      (!state.trailAccount||[e.sender,e.receiver].includes(state.trailAccount)))));
}
function trail(){
  const available=claims();
  if(!available.some(c=>c.utr===state.utr))state.utr=[...available].sort((a,b)=>b.amount-a.amount)[0]?.utr||"";
  const unfiltered=trailData(false);
  const layers=[...new Set(unfiltered.map(e=>e.layer))].sort((a,b)=>a-b);
  if(state.trailHop!==""&&!layers.includes(Number(state.trailHop)))state.trailHop="";
  const accounts=[...new Set(unfiltered.filter(e=>state.trailHop===""||Number(state.trailHop)===e.layer)
    .flatMap(e=>[e.sender,e.receiver]))].sort();
  if(!accounts.includes(state.trailAccount))state.trailAccount="";
  const filters=`<div class="hop-controls"><label>${phrase("Hop layer","लेन-देन की परत")} <select id="trail-hop" aria-label="Hop layer">${options(
    [["",phrase("All layers","सभी परतें")],...layers.map(n=>[String(n),"L"+n+(n===0?" · "+phrase("Victim transfer","पीड़ित का भुगतान"):"")])],state.trailHop)}</select></label>
    <label>${phrase("Account or node","खाता या नोड")} <select id="trail-account" aria-label="Account or node">${options(
    [["",phrase("All accounts","सभी खाते")],...accounts.map(value=>[value,value])],state.trailAccount)}</select></label></div>`;
  const edges=trailData(), focus=state.data.trails[state.rule].roots.find(r=>scoped(r)&&r.victim_utr===state.utr);
  const held=Object.entries(focus?.held||{}), terminal=Object.entries(focus?.terminal||{});
  const amount=rows=>rows.reduce((sum,[,value])=>sum+value,0);
  const select=`<select id="utr" aria-label="Victim UTR">${options(available.map(c=>[c.utr,c.utr+" · "+rs(c.amount)]),state.utr)}</select>`;
  return page("Money trail","Replay statement-led movements from a reported UTR.",select)+
    `<div class="cards">${metric("Reported amount",rs(focus?.reported_paise),"Victim payment")}
     ${metric("Held under this rule",rs(amount(held)),state.rule+" · "+phrase("selected UTR total","चुने गए UTR की कुल राशि"))}
     ${metric("Last observed movements",rs(amount(terminal)),"Outside the traced ledger")}
     ${metric("Allocation entries",edges.length,phrase("Matches current filters","मौजूदा फ़िल्टर के अनुसार"))}</div>
    ${panel("Fund movement",methods()+filters+graphShell("Money trail")+`<p id="graph-detail" class="callout">Select a node for held funds and dwell time.</p>`,
       "Line width represents attributed funds. Drag to pan or use zoom controls.")}
    <div class="split mt">${panel("Funds still held",table(["Account","Estimated balance"],held.map(([a,v])=>[code(a),rs(v)])))}
     ${panel("Terminal movements",table(["Observed type","Attributed amount"],terminal.map(([a,v])=>[esc(nice(a)),rs(v)])))}</div>
    <div class="mt">${panel("Hop evidence",table(["Hop","Sender","Recipient","Traced","IST / transfer UTR","Provenance"],edges.map(e=>[
      "L"+e.layer,code(e.sender),code(e.receiver)+"<br>"+small(nice(e.kind)),rs(e.traced_paise)+"<br>"+small("of "+rs(e.gross_paise)),
      esc(when(e.time,e.precision))+"<br>"+code(e.transfer_utr||"—"),`<details><summary>Source</summary><p>${refs(e.evidence)}</p>${small(nice(e.strength))}</details>`
    ])))}</div>`;
}

function infra(){
  const d=state.data.infrastructure;
  const domains=Object.entries(d.domains).filter(([n,r])=>ok(n,JSON.stringify(r),JSON.stringify(d.dns[n]))).map(([name,r])=>{
    const registrar=d.graph.find(e=>e.from==="domain:"+name&&e.relation==="registered_via_registrar");
    const stamp=(r.events||[]).map(e=>small(nice(e.eventAction)+" · "+e.eventDate)).join("<br>");
    return panel(name,stamp+`<p class="secondary">Registrar · ${esc(registrar?.to.split(":").slice(1).join(":")||"Unavailable")}</p>
      <details class="mt"><summary>DNS records and RDAP source</summary><pre>${esc(JSON.stringify(d.dns[name]||{},null,2))}</pre>${small(name+".json")}</details>`);
  }).join("");
  const ips=table(["Address","Ownership","Region","Reverse DNS","Indicator"],d.ips.filter(r=>ok(...Object.values(r))).map(r=>
    [code(r.ip),esc(r.org)+"<br>"+small("AS "+r.asn+" · "+r.type),esc(r.region),code(r.reverse_dns),esc(r.anon_flag||"—")+"<br>"+small(r.note)]));
  const history=table(["Name","Type","Value","Observation interval"],d.history.filter(r=>ok(...Object.values(r))).map(r=>
    [code(r.name),esc(r.type),code(r.value),esc(r.first_seen+" – "+r.last_seen)+"<br>"+small(r.note)]));
  const pivots=d.pivots.filter(r=>ok(...Object.values(r))).map(r=>`<div class="list-card"><strong>${esc(r.domain)}</strong><p class="secondary">Shared certificate with ${esc(r.via)} · ${refs(r.evidence)}</p></div>`).join("");
  return page("Infrastructure","Review offline registry, DNS, certificates and network observations.",pill(d.snapshot?"Snapshot "+d.snapshot.slice(0,10):"No snapshot","green"))+
    `<p class="callout">${esc(d.limitations)}</p><div class="domain-list mt">${domains||blank("No matching domain records.")}</div>
    <div class="split mt">${panel("IP and hosting intelligence",ips)}${panel("Certificate pivots",pivots||blank("No matching certificate leads."))}</div>
    <div class="mt">${panel("Passive DNS history",history)}</div>
    <div class="split mt">${panel("Certificate log",table(["Certificate","Logged UTC","SAN names"],d.certificates.filter(r=>ok(...Object.values(r))).map(r=>[
      code(r.crtsh_id)+"<br>"+small(r.issuer),esc(r.logged_at),esc(r.san_names.replaceAll(";"," · "))])))}
    ${panel("Discovered subdomains",table(["Name","Snapshot answer","Source"],d.subdomains.filter(r=>ok(...Object.values(r))).map(r=>[
      code(r.subdomain+"."+r.domain),code(r.resolves_to),small(r.evidence)])))}</div>
    <div class="mt">${panel("Payment-window correlation",table(["UTR","IST","Domain / IP","Source"],d.history_matches.filter(r=>scoped(r)&&ok(...Object.values(r))).map(r=>
      [code(r.utr),esc(when(r.utc,"minute")),code(r.name)+"<br>"+code(r.value),refs(r.evidence)])))}</div>`;
}
function relationships(){
  const d=state.data.graph.filter(r=>scoped(r)&&state.layers.has(r.layer));
  if(state.focus&&!state.q)return d.filter(r=>r.from===state.focus||r.to===state.focus);
  if(state.q)return d.filter(r=>ok(r.from,r.to,r.relation));
  const order={bridge:0,"cross-case":1,infrastructure:2,money:3,pending:4};
  return d.sort((a,b)=>order[a.layer]-order[b.layer]);
}
function joint(){
  const enabled={money:"Money",infrastructure:"Infrastructure",bridge:"Bridges","cross-case":"Cross-case",pending:"Pending legal"};
  const links=relationships();
  return page("Joint relationship graph","Follow evidence links between complaints, payments and infrastructure.")+
    panel("Case relationships",`<div class="pills">${Object.entries(enabled).map(([k,v])=>filter(v,"layer",k,state.layers.has(k))).join("")}
      ${state.focus?btn("Clear node focus","unfocus"):""}</div>${graphShell("Joint relationship")}
      <p class="callout" id="graph-detail">${state.focus?esc(state.focus)+" · ":""}Showing ${Math.min(links.length,46)} of ${links.length} relationships. Select a node to focus.</p>`)+
    `<div class="mt">${panel("Shared accounts",table(["Account","Related complaints"],state.data.cross_case.filter(x=>ok(x.account,label(x.account),x.acknowledgements))
      .map(r=>[code(r.account),refs(r.acknowledgements)])))}</div>
    <div class="mt">${panel("Shared infrastructure",table(["Address","Related complaints","Status"],state.data.shared_infrastructure.filter(x=>ok(...Object.values(x)))
      .map(r=>[code(r.ip),refs(r.acknowledgements),esc(r.strength)])))}</div>`;
}
function visibleDrafts(){
  return [...state.data.drafts,...(state.restricted?.drafts||[])].filter(r=>scoped(r)&&ok(r.kind,r.holder,r.body));
}
function requests(){
  const records=visibleDrafts();
  const content=records.map((r,i)=>`<div class="list-card"><details><summary>${esc(r.holder+" · "+nice(r.kind))}</summary>
    <pre id="draft-${i}">${esc(r.body)}</pre></details><div class="mt actions">${btn("Save PDF","notice-pdf",i,true)}${btn("Email notice","notice-email",i)}${btn("Edit notice","notice",i)}${btn("Copy draft","copy","draft-"+i)}</div></div>`).join("");
  const privateReview=state.data.reviewer&&state.data.restricted_available?`<div class="mt">${panel("Simulated lawful response review",
    state.restricted?table(["Account","IP / port","Exact IST","Status","Evidence"],state.restricted.cgnat.map(r=>
      [code(r.account),code(r.ip+":"+(r.port??"?")),esc(r.ist),esc(nice(r.match)),refs(r.evidence)])):blank("Open the supplied simulated responses in reviewer mode."),
    "Restricted synthetic exhibits.",state.restricted?"":btn("Open simulated replies","restricted"))}</div>`:"";
  return page("Lawful requests","Review and copy information-request drafts for the relevant record holder.")+
    panel("Request drafts",content||blank("No drafts match the selection."),"",btn("New notice","notice","",true))+privateReview;
}
function report(){
  const controls=state.data.reviewer?`<label class="secondary"><input id="confirm" type="checkbox"> I reviewed the selected complaint and tracing method.</label>
    <div class="actions mt" id="report-downloads"><button type="button" class="action primary" disabled>Download PDF</button>
      <button type="button" class="action" disabled>Download Excel</button></div>`:blank("A reviewer must approve report downloads.");
  return page("Case report","Review findings, tracing assumptions and source exhibits before export.")+
    `<div class="split">${panel("Export report",methods()+`<div class="mt">${controls}</div>`,state.ack?"Complaint "+state.ack:"All supplied complaints")}
    ${panel("Review notes",`<p class="secondary">${esc(state.data.infrastructure.limitations)}</p><p class="secondary mt">Compare all three methods and review date-only records before interpreting held balances.</p>`)}</div>
    <div class="mt">${panel("Evidence ledger",table(["Exhibit","Source","SHA-256","Chain"],state.data.evidence.filter(e=>ok(e.id,e.source,e.sha256)).map(e=>
      [code(e.id),esc(e.source),code(e.sha256),code(e.chain)])),"Source files are linked by SHA-256.",
      state.data.evidence_chain_valid?pill("Chain verified","green"):pill("Review chain","red"))}</div>`;
}
function intake(){
  const workspace=state.workspace;
  if(!workspace?.can_import)return page("Case intake","A reviewer can import a PS05 evidence bundle in the live workspace.")+
    blank(state.portable?"Open the live workspace to submit files.":"Sign in with reviewer access to import a case.");
  return page("Case intake","Import a PS05 ZIP to normalize statements, trace UTRs and score accounts.")+
    panel("Import evidence",'<form id="case-upload" class="stack"><label for="case-zip">Case ZIP</label><input id="case-zip" name="bundle" type="file" accept=".zip,application/zip" required><p class="secondary">Use the organizer’s synthetic evidence bundle. Maximum 64 MB.</p><div class="actions"><button class="action primary" type="submit">Import and analyze</button></div><p id="intake-status" role="status"></p></form>')+
    '<div class="mt">'+panel("Saved workspaces",table(["Workspace",""],[
      [workspace.selected?"Sample case":"Sample case · open",btn("Open","workspace","")],
      ...workspace.cases.map(item=>[code(item.label)+(item.id===workspace.selected?" · open":""),btn("Open","workspace",item.id)])
    ]))+'</div>';
}
function judge(){
  if(state.portable||!state.data.reviewer)return page("Judge check","Use reviewer access in the live workspace to score a case.");
  const result=state.judgeResult;
  const form='<form class="stack" id="judge-check"><label for="answer-key">1. Answer key</label><input id="answer-key" type="file" accept=".json,.csv,.xlsx" required><label for="answer-schema">2. Scoring specification (JSON)</label><input id="answer-schema" type="file" accept=".json" required><div class="actions"><button class="action primary" type="submit">Compare answer key</button></div><p id="judge-status" role="status"></p></form>';
  const download='<a class="action" href="'+esc(appURL("/api/predictions"))+'">Download computed predictions</a>';
  const body=page("Judge check","Compare the open case with an independently supplied answer key. The case is scored before the key is read.")+
    panel("Reference comparison",form,"The scoring specification identifies the tables, unique IDs, columns and tolerances.",download);
  if(!result)return body;
  return body+'<div class="mt">'+panel("Comparison results",'<p>'+esc(result.match+" of "+result.expected_items+" exact · "+result.different+" different · "+result.missing+" missing · "+result.ambiguous+" ambiguous · "+result.unexpected+" unexpected")+'</p>'+table(["Table","ID","Status"],[...result.items,...result.extras].slice(0,100).map(r=>[esc(r.table),esc(r.key.join(" / ")),esc(r.status)])),
    "Download the full comparison for every row and field.",btn("Download comparison JSON","judge-download"))+'</div>';
}
function validation(){
  const result=state.data.model_evaluation;
  const pct=value=>(100*value).toFixed(2)+"%";
  if(!result)return page("Model validation","Load the current trained model to see its evaluated operating points.");
  const rows=[["Precision-first",result.precision_first],["Standard review",result.standard]].map(([name,row])=>
    [name,pct(row.precision),pct(row.recall),pct(row.f1),pct(row.pr_auc_average_precision),
      row.confusion[1][1]+" true / "+row.confusion[0][1]+" false",row.confusion[1][0]]);
  return page("Model validation","Compare the two queue thresholds on the same "+result.standard.count+" held-out synthetic accounts.")+
    panel("Held-out results",table(["Queue","Precision","Recall","F1","PR-AUC","Referred","Missed positives"],rows),
    "The precision-first threshold was selected on validation before evaluating the holdout.")+
    '<div class="mt">'+panel("Review both queues",blank("Precision-first is for a smaller review queue. Standard review covers more positives. Labels from your actual investigations are needed to estimate operational precision."),"",btn("Open mule risk","go","risk"))+'</div>';
}
const views={home,desk,statements,risk,trail,infra,joint,requests,report,intake,validation,judge};
const shades={money:"#bc4c21",infrastructure:"#236654",bridge:"#93670a","cross-case":"#624c85",pending:"#77867d"};
function drawGraph(){
  const canvas=$("#graph")||$("#hero-graph");
  if(!canvas)return;
  const hero=canvas.id==="hero-graph";
  const fixed={"Victim UTR":[.10,.69],"First recipient":[.32,.63],"Other accounts":[.60,.78],"Cash exit":[.87,.71],
    "Reported domain":[.43,.25],"Historical IP":[.66,.26],"Linked complaint":[.89,.31]};
  const trailRows=state.tab==="trail"?trailData():[];
  let edges;
  if(hero) edges=[["Victim UTR","First recipient","money"],["First recipient","Other accounts","money"],["Other accounts","Cash exit","money"],
    ["First recipient","Reported domain","bridge"],["Reported domain","Historical IP","infrastructure"],["Historical IP","Linked complaint","cross-case"]]
    .map(([from,to,layer])=>({from,to,layer}));
  else if(state.tab==="trail"){
    const grouped=new Map();
    for(const e of trailRows){
      const key=e.sender+"|"+e.receiver;
      if(grouped.has(key))grouped.get(key).traced_paise+=e.traced_paise;
      else grouped.set(key,{from:e.sender,to:e.receiver,layer:"money",traced_paise:e.traced_paise});
    }
    edges=[...grouped.values()];
  }else edges=relationships().slice(0,46);
  const names=[...new Set(edges.flatMap(e=>[e.from,e.to]))];
  const screen={scale:1,dx:0,dy:0,nodes:new Map(),drag:null};
  function paint(){
    const w=canvas.clientWidth,h=canvas.clientHeight;
    if(!w||!h)return;
    const ratio=Math.min(window.devicePixelRatio||1,2);
    canvas.width=w*ratio;canvas.height=h*ratio;
    const ctx=canvas.getContext("2d");
    ctx.scale(ratio,ratio);
    ctx.font=(hero?10:11)+"px Segoe UI,sans-serif";
    if(!hero){
      ctx.fillStyle="#e5e9e2";
      for(let x=12;x<w;x+=20)for(let y=12;y<h;y+=20)ctx.fillRect(x,y,1,1);
    }
    if(!names.length){ctx.fillStyle="#65706a";ctx.fillText("No relationships match this view.",20,34);return;}
    const nodes=new Map(),columns=new Map(),depth=new Map();
    if(state.tab==="trail")for(const e of trailRows){
      if(!depth.has(e.sender))depth.set(e.sender,e.layer);
      if(!depth.has(e.receiver))depth.set(e.receiver,e.layer+1);
    }
    const group={complaint:0,case:0,utr:0,account:1,upi:1,phone:1,domain:2,certificate:2,ip:3,asn:3,provider:3,pending:3};
    const vertical=!hero&&state.graphLayout==="vertical";
    const place=(name,x,y)=>{
      if(vertical)[x,y]=[y,x];
      nodes.set(name,{x:(x-.5)*w*screen.scale+w/2+screen.dx,y:(y-.5)*h*screen.scale+h/2+screen.dy});
    };
    if(hero)names.forEach(n=>place(n,...fixed[n]));
    else{
      for(const n of names){const column=depth.get(n)??group[n.split(":")[0]]??2;(columns.get(column)||columns.set(column,[]).get(column)).push(n);}
      const keys=[...columns.keys()].sort((a,b)=>a-b);
      keys.forEach((key,i)=>columns.get(key).forEach((n,j,v)=>place(n,keys.length===1?.50:.11+i*.78/(keys.length-1),.025+(j+1)*.90/(v.length+1))));
    }
    ctx.lineCap="round";
    for(const e of edges){
      const a=nodes.get(e.from),b=nodes.get(e.to);
      if(a===b)continue;
      const separation=b.x-a.x, horizontal=Math.abs(separation)>14;
      const bend=horizontal?separation*.55:Math.max(35,Math.abs(b.y-a.y)*.44);
      const verticalBend=(b.y-a.y)*.55;
      const side=Math.abs(verticalBend)<10?35:0;
      const midA=vertical?[a.x+side,a.y+verticalBend]:[a.x+bend,a.y];
      const midB=vertical?[b.x+side,b.y-verticalBend]:[horizontal?b.x-bend:b.x+bend,b.y];
      const angle=Math.atan2(b.y-midB[1],b.x-midB[0]),x=b.x-Math.cos(angle)*9,y=b.y-Math.sin(angle)*9;
      ctx.beginPath();ctx.strokeStyle=shades[e.layer];ctx.globalAlpha=.72;
      ctx.lineWidth=e.traced_paise?Math.min(5,.6+Math.log10(Math.max(10,e.traced_paise))/2):1.4;
      ctx.setLineDash(["bridge","pending"].includes(e.layer)?[5,4]:[]);
      ctx.moveTo(a.x,a.y);ctx.bezierCurveTo(...midA,...midB,x,y);ctx.stroke();
      if(!hero){ctx.beginPath();ctx.fillStyle=shades[e.layer];ctx.moveTo(x,y);
        ctx.lineTo(x-7*Math.cos(angle-.49),y-7*Math.sin(angle-.49));ctx.lineTo(x-7*Math.cos(angle+.49),y-7*Math.sin(angle+.49));ctx.fill();}
    }
    ctx.globalAlpha=1;ctx.setLineDash([]);ctx.textAlign="center";
    for(const [name,pos] of nodes){
      const edge=edges.find(e=>e.from===name||e.to===name);
      ctx.fillStyle=shades[edge.layer];ctx.beginPath();ctx.arc(pos.x,pos.y,hero?4.8:6,0,Math.PI*2);ctx.fill();
      let title=name.replace(/^(account|domain|ip|case|utr|complaint):/,"");
      if(title.length>23)title=title.slice(0,21)+"…";
      if(!hero){const width=ctx.measureText(title).width+8;ctx.fillStyle="#fbfcf9";ctx.fillRect(pos.x-width/2,pos.y+8,width,14);}
      ctx.fillStyle="#25332c";ctx.fillText(title,pos.x,pos.y+(hero?16:19));
    }
    screen.nodes=nodes;
  }
  graphZoom=direction=>{
    if(direction==="reset")Object.assign(screen,{scale:1,dx:0,dy:0});
    else screen.scale=Math.min(4,Math.max(.55,screen.scale*(direction==="in"?1.24:1/1.24)));
    paint();
  };
  if(!hero){
    canvas.addEventListener("pointerdown",e=>{screen.drag=[e.clientX,e.clientY,screen.dx,screen.dy];canvas.setPointerCapture(e.pointerId);});
    canvas.addEventListener("pointermove",e=>{if(!screen.drag)return;screen.dx=screen.drag[2]+e.clientX-screen.drag[0];screen.dy=screen.drag[3]+e.clientY-screen.drag[1];paint();});
    canvas.addEventListener("pointerup",e=>{
      if(!screen.drag)return;
      const distance=Math.hypot(e.clientX-screen.drag[0],e.clientY-screen.drag[1]);screen.drag=null;
      if(distance>6)return;
      const r=canvas.getBoundingClientRect(),x=e.clientX-r.left,y=e.clientY-r.top;
      const node=[...screen.nodes].find(([,p])=>Math.hypot(x-p.x,y-p.y)<18)?.[0];
      if(!node)return;
      if(state.tab==="joint"){state.focus=node;render();return;}
      const range=["FIFO","LIFO","PRO"].map(k=>state.data.trails[k].roots.find(a=>scoped(a)&&a.victim_utr===state.utr)?.held[node]||0);
      const dw=trailRows.filter(e=>e.sender===node&&e.dwell_minutes!=null).map(e=>e.dwell_minutes);
      $("#graph-detail").textContent=label(node)+" · "+node+" · Held range "+rs(Math.min(...range))+" – "+rs(Math.max(...range))+
        (dw.length?" · Recorded dwell "+Math.min(...dw)+"–"+Math.max(...dw)+" min":"");
    });
    canvas.addEventListener("pointercancel",()=>{screen.drag=null;});
    canvas.addEventListener("keydown",e=>{if(["+","-","0"].includes(e.key)){e.preventDefault();graphZoom(e.key==="+"?"in":e.key==="-"?"out":"reset");}});
  }
  resize=new ResizeObserver(paint);resize.observe(canvas);paint();
}
function render(){
  if(!state.data)return;
  while(portableUrls.length)URL.revokeObjectURL(portableUrls.pop());
  resize?.disconnect();activityResize?.disconnect();graphZoom=null;
  $("#navigation").innerHTML=nav.filter(([k])=>k!=="intake"||state.workspace).map(([k,i,t],n)=>(n===2?'<span class="nav-heading">Evidence</span>':n===7?'<span class="nav-heading">Review</span>':"")+
    `<a class="nav-link" href="#${k}"${state.tab===k?' aria-current="page"':""}><span class="nav-icon" aria-hidden="true">${i}</span>${t}</a>`).join("");
  $("#scope").innerHTML=`<select id="ack" aria-label="Complaint scope">${options([["","All complaints"],...state.data.case_metadata.map(c=>[c.ack,c.ack])],state.ack)}</select>`;
  $("#content").innerHTML=views[state.tab]();
  translateInterface();drawGraph();drawActivity();
}
async function fillStatement(){
  if(!state.account||state.statements.has(state.account))return;
  const account=state.account;
  try{
    state.statements.set(account,await (await get("/api/statement/"+encodeURIComponent(account))).json());
    if(state.tab==="statements"&&account===state.account)render();
  }catch(error){notify(error.message);}
}
function route(){
  const key=location.hash.slice(1);
  const initialTab=state.portable&&state.data?.account_review?"risk":"desk";
  state.tab=Object.hasOwn(views,key)?key:initialTab;
  render();if(state.tab==="statements")fillStatement();
}
window.addEventListener("hashchange",()=>{route();window.scrollTo(0,0);});
document.addEventListener("submit",async e=>{
  if(e.target.id==="judge-check"){
    e.preventDefault();
    const key=$("#answer-key").files[0], schema=$("#answer-schema").files[0], status=$("#judge-status");
    const control=e.target.querySelector("button");
    if(!key||!schema)return;
    if(key.size>8*1024*1024||schema.size>256*1024){status.textContent="Use a key up to 8 MB and a specification up to 256 KB.";return;}
    control.disabled=true;status.textContent="Comparing the open case with the answer key…";
    try {
      const data=await new Promise((resolve,reject)=>{
        const reader=new FileReader();
        reader.onload=()=>resolve(reader.result.split(",",2)[1]);reader.onerror=reject;reader.readAsDataURL(key);
      });
      const response=await get("/api/judge-score",{method:"POST",headers:{"Content-Type":"application/json","X-Anveshan-Intake":"1"},
        body:JSON.stringify({key:data,suffix:"."+key.name.split(".").pop().toLowerCase(),schema:JSON.parse(await schema.text())})});
      state.judgeResult=await response.json();
      render();
    }catch(error){status.textContent=error.message||"The comparison could not be read.";control.disabled=false;}
    return;
  }
  if(e.target.id!=="case-upload")return;
  e.preventDefault();
  const file=$("#case-zip").files[0];
  if(!file)return;
  const status=$("#intake-status"), control=e.target.querySelector("button");
  control.disabled=true;
  status.textContent="Processing statements and matching transfers. Scanned PDFs can take a minute.";
  try{
    await get("/api/case-intake",{method:"POST",headers:{"Content-Type":"application/zip","X-Anveshan-Intake":"1"},
      body:file,signal:AbortSignal.timeout(240000)});
    await openWorkspace();
  }catch(error){status.textContent=error.message;control.disabled=false;}
});
async function openWorkspace(){
  state.judgeResult=null;
  state.ack="";state.rule="FIFO";state.utr="";state.q="";state.focus="";state.preview=null;state.restricted=null;
  state.statements.clear();
  $("#search").value="";
  history.replaceState(null,"","#desk");
  await boot();
}
document.addEventListener("input",e=>{if(e.target.id==="search"){state.q=e.target.value.trim().toLowerCase();state.page=0;render();}});
document.addEventListener("change",async e=>{
  const v=e.target.value;
  if(e.target.id==="language"){state.language=v;remember("anveshan-language",v);render();return;}
  if(e.target.id==="trail-hop"){state.trailHop=v;render();return;}
  if(e.target.id==="trail-account"){state.trailAccount=v;render();return;}
  if(e.target.id==="graph-layout"){state.graphLayout=v;remember("anveshan-layout",v);render();return;}
  if(e.target.id==="ack"){state.ack=v;state.utr="";render();}
  if(e.target.id==="account"){state.account=v;state.preview=null;state.page=0;render();fillStatement();}
  if(e.target.id==="utr"){state.utr=v;render();}
  if(e.target.id==="activity-measure"){state.activityMeasure=v;render();$("#activity-measure")?.focus();}
  if(e.target.id==="confirm"){
    if(!e.target.checked){render();return;}
    const query=new URLSearchParams({ack:state.ack,rule:state.rule});
    try{
      if(!state.portable)await get("/api/review?"+query,{method:"POST",headers:{"Content-Type":"application/json"},body:'{"reviewed":true}'});
      if(!e.target.checked||!e.target.isConnected)return;
      const actions=$("#report-downloads"); actions.replaceChildren();
      for(const [suffix,title] of [["pdf","Download PDF"],["xlsx","Download Excel"]]){
        const link=document.createElement("a"); link.className="action"+(suffix==="pdf"?" primary":"");
        if(state.portable){
          const item=document.getElementById(["export",state.ack,state.rule,suffix].join("-"));
          if(!item)continue;
          const mime=suffix==="pdf"?"application/pdf":"application/vnd.openxmlformats-officedocument.spreadsheetml.sheet";
          const object=URL.createObjectURL(new Blob([decode(item.textContent)],{type:mime}));
          portableUrls.push(object);
          link.href=object;link.download="anveshan-report."+suffix;
        }else link.href=appURL("/api/report."+suffix+"?"+query);
        link.textContent=title;actions.append(link);
      }
    }catch(error){notify(error.message);render();}
  }
  if(e.target.id==="file"&&e.target.files.length){
    const file=e.target.files[0];notify("Parsing the selected statement…");
    try{
      state.preview=await (await get("/api/preview?file="+encodeURIComponent(file.name),{method:"POST",body:file})).json();
      state.page=0;render();notify("Statement preview ready.");
    }catch(error){notify(error.message);}
  }
});
document.addEventListener("click",async e=>{
  const trigger=e.target.closest("[data-action]");
  if(!trigger)return;
  const {action,value}=trigger.dataset;
  if(action==="notice"){openNotice(value===""?null:visibleDrafts()[Number(value)]);return;}
  if(action==="notice-pdf"){openNotice(visibleDrafts()[Number(value)],true);return;}
  if(action==="notice-email"){openNoticeMail(visibleDrafts()[Number(value)]);return;}
  if(action==="go"){location.hash=value;return;}
  if(action==="account-request"){state.q=value.toLowerCase();$("#search").value=value;location.hash="requests";return;}
  if(action==="rule"){state.rule=value;render();return;}
  if(action==="range"){state.activityRange=value;render();document.querySelector(".range-toggle[aria-pressed=true]")?.focus();return;}
  if(action==="ack"){state.ack=value;state.utr="";render();return;}
  if(action==="layer"){state.layers.has(value)?state.layers.delete(value):state.layers.add(value);render();return;}
  if(action==="unfocus"){state.focus="";render();return;}
  if(action==="zoom"){graphZoom?.(value);return;}
  if(action==="page"){state.page=Math.max(0,state.page+Number(value));render();return;}
  if(action==="preview-close"){state.preview=null;state.page=0;render();return;}
  if(action==="retry"){boot();return;}
  if(action==="priority"){state.priorityOnly=!state.priorityOnly;render();return;}
  if(action==="judge-download"){
    const link=document.createElement("a"), url=URL.createObjectURL(new Blob([JSON.stringify(state.judgeResult,null,2)],{type:"application/json"}));
    link.href=url;link.download="judge-comparison.json";link.click();setTimeout(()=>URL.revokeObjectURL(url),2000);
    return;
  }
  try{
    if(action==="workspace"){
      await get("/api/case-select",{method:"POST",headers:{"Content-Type":"application/json","X-Anveshan-Intake":"1"},
        body:JSON.stringify({id:value})});
      await openWorkspace();
    }
    if(action==="copy"){await copyText(document.getElementById(value).textContent);notify("Draft copied.");}
    if(action==="restricted"){state.restricted=await(await get("/api/restricted")).json();render();}
  }catch(error){notify(error.message);}
});

const HOUR=3600000, DAY=24*HOUR, IST_OFFSET=5.5*HOUR;
const activityRanges={
  H:[HOUR/6,6,"Last hour · 10-minute buckets"],D:[HOUR,24,"Last day · hourly"],
  W:[DAY,7,"Last week · daily"],M:[DAY,30,"Last 30 days · daily"],
  "3M":[7*DAY,13,"Last 13 weeks · weekly"],Y:[30*DAY,12,"Last 360 days · 30-day buckets"],
};
const compactMoney=new Intl.NumberFormat("en-IN",{style:"currency",currency:"INR",notation:"compact",maximumFractionDigits:1});
const shortDay=new Intl.DateTimeFormat("en-IN",{day:"numeric",month:"short",timeZone:"Asia/Kolkata"});
function activity(){
  return `<section class="activity-card" aria-labelledby="activity-title">
    <div class="activity-head"><div><h2 id="activity-title">Case activity</h2><p id="activity-window" class="secondary"></p></div>
    <label class="activity-measure"><span class="sr-only">Activity measure</span><select id="activity-measure">
    ${options([["payments","Reported payments"],["movement","Traced movement"]],state.activityMeasure)}</select></label></div>
    <div class="range-switch" role="group" aria-label="Activity time range">
    ${Object.keys(activityRanges).map(key=>`<button type="button" class="range-toggle" data-action="range" data-value="${key}"
       title="${esc(activityRanges[key][2])}" aria-pressed="${state.activityRange===key}">${key}</button>`).join("")}</div>
    <div class="chart-frame"><canvas id="activity-chart" tabindex="0" aria-label="Amount by time bucket. Use left and right arrows to read each value."></canvas></div>
    <div class="activity-foot"><span id="activity-caption" aria-live="polite"></span><span id="activity-note"></span></div>
  </section>`;
}
function deskHeading(subject){
  return `<div class="desk-intro">
    <section class="case-lead"><div><p class="eyebrow">${subject?esc(subject.ack):"Case desk"}</p>
    <h1>${esc(subject?.description||"Follow the evidence.")}</h1>
    <p>Trace reported payments and connect financial activity to the infrastructure behind it.</p>
    <div class="actions">${btn("Explore money trail","go","trail",true)}${btn("Open relationship graph","go","joint")}</div></div>
    <canvas id="hero-graph" role="img" aria-label="Concept map from a victim UTR to recipients and infrastructure"></canvas>
    </section>${activity()}</div>`;
}
function activityPoints() {
  if(state.activityMeasure==="payments"){
    return claims().map(c=>({time:Date.parse(c.time),precision:"minute",amount:c.amount}));
  }
  return state.data.trails[state.rule].edges.filter(e=>scoped(e)&&e.layer>0)
    .map(e=>({time:Date.parse(e.time),precision:e.precision,amount:e.traced_paise}));
}
function drawActivity(){
  const canvas=$("#activity-chart");
  if(!canvas)return;
  const [step,count,description]=activityRanges[state.activityRange];
  const points=activityPoints().filter(p=>Number.isFinite(p.time));
  const accepted=step<DAY?points.filter(p=>p.precision!=="date"):points;
  const source=accepted.length?accepted:points;
  const latest=source.reduce((max,p)=>Math.max(max,p.time),0);
  const end=Math.floor((latest+IST_OFFSET)/step)*step-IST_OFFSET+step;
  const start=end-step*count;
  const buckets=Array.from({length:count},(_,i)=>({start:start+i*step,amount:0,count:0}));
  for(const point of accepted){
    const bin=buckets[Math.floor((point.time-start)/step)];
    if(bin){bin.amount+=point.amount;bin.count++;}
  }
  let active=buckets.reduce((at,b,i)=>b.count?i:at,-1);
  const emptySeries=!buckets.some(b=>b.count);
  const stamp=t=>step<DAY?clock.format(new Date(t)):shortDay.format(new Date(t));
  $("#activity-window").textContent=description+(source.length?" · IST":"");
  $("#activity-note").textContent=step<DAY&&accepted.length<points.length ? "Date-only rows excluded" :
    state.activityMeasure==="movement" ? state.rule+" · Amounts sum across traced hops" : "Complaint records";
  function paint(){
    const w=canvas.clientWidth,h=canvas.clientHeight;
    if(!w||!h)return;
    const dpi=Math.min(2,window.devicePixelRatio||1);
    canvas.width=w*dpi;canvas.height=h*dpi;
    const ctx=canvas.getContext("2d");ctx.scale(dpi,dpi);
    const left=10,right=w-57,top=20,base=h-32;
    const max=Math.max(100,...buckets.map(b=>b.amount));
    const pow=10**Math.floor(Math.log10(max));
    const round=Math.ceil(max/pow)*pow;
    const x=i=>left+i*(right-left)/Math.max(count-1,1), y=v=>base-v/round*(base-top);
    ctx.font="11px Segoe UI, sans-serif";
    for(let tick=0;tick<=4;tick++){
      const height=y(round*tick/4);
      ctx.beginPath();ctx.strokeStyle="#eae4dd";ctx.moveTo(left,height);ctx.lineTo(right,height);ctx.stroke();
      ctx.fillStyle="#66605a";ctx.textAlign="right";ctx.fillText(compactMoney.format(round*tick/400),w-6,height+4);
    }
    const stride=Math.ceil((count-1)/3);
    if(source.length)for(let i=0;i<count;i+=stride){
      ctx.beginPath();ctx.strokeStyle="#eee9e3";ctx.moveTo(x(i),top);ctx.lineTo(x(i),base);ctx.stroke();
      ctx.fillStyle="#66605a";ctx.textAlign=i?"center":"left";ctx.fillText(stamp(buckets[i].start),x(i),base+19);
    }
    if(emptySeries){
      ctx.fillStyle="#59514b";ctx.textAlign="center";ctx.fillText("No dated activity in this range.",(left+right)/2,(base+top)/2);
      $("#activity-caption").textContent="No matching events";
      return;
    }
    function trace(){
      ctx.moveTo(x(0),y(buckets[0].amount));
      for(let i=1;i<count;i++){
        const mid=(x(i-1)+x(i))/2;
        ctx.bezierCurveTo(mid,y(buckets[i-1].amount),mid,y(buckets[i].amount),x(i),y(buckets[i].amount));
      }
    }
    ctx.beginPath();trace();ctx.lineTo(right,base);ctx.lineTo(left,base);ctx.closePath();
    const fill=ctx.createLinearGradient(0,top,0,base);fill.addColorStop(0,"#f3a26266");fill.addColorStop(1,"#ffd3ad08");
    ctx.fillStyle=fill;ctx.fill();
    ctx.beginPath();trace();ctx.strokeStyle="#b9501d";ctx.lineWidth=2;ctx.stroke();
    for(let i=0;i<count;i++)if(buckets[i].count||i===active){
      ctx.beginPath();ctx.arc(x(i),y(buckets[i].amount),i===active?5:3.5,0,Math.PI*2);
      ctx.fillStyle="#fffaf4";ctx.fill();ctx.strokeStyle=i===active?"#2a2521":"#b9501d";ctx.lineWidth=1.6;ctx.stroke();
    }
    if(active>=0){
      const b=buckets[active], word=rs(b.amount);
      ctx.font="600 12px Segoe UI, sans-serif";
      const width=ctx.measureText(word).width+18, leftLabel=Math.max(3,Math.min(right-width+3,x(active)-width/2));
      const labelY=Math.max(3,y(b.amount)-33);
      ctx.fillStyle="#27221e";ctx.beginPath();ctx.roundRect(leftLabel,labelY,width,23,6);ctx.fill();
      ctx.fillStyle="#fff";ctx.textAlign="center";ctx.fillText(word,leftLabel+width/2,labelY+16);
      const dateLabel=step>DAY?stamp(b.start)+" – "+stamp(b.start+step-1):stamp(b.start);
      $("#activity-caption").textContent=dateLabel+" · "+word+" · "+b.count+(b.count===1?" entry":" entries");
    }
  }
  const handle=e=>{
    const box=canvas.getBoundingClientRect();
    active=Math.max(0,Math.min(count-1,Math.round((e.clientX-box.left-10)/Math.max(1,box.width-67)*(count-1))));
    paint();
  };
  canvas.addEventListener("pointermove",e=>{if(e.pointerType!=="touch")handle(e);});
  canvas.addEventListener("pointerup",handle);
  canvas.addEventListener("keydown",e=>{
    if(!["ArrowLeft","ArrowRight","Home","End"].includes(e.key))return;
    e.preventDefault();
    active=e.key==="Home"?0:e.key==="End"?count-1:Math.max(0,Math.min(count-1,active+(e.key==="ArrowRight"?1:-1)));
    paint();
  });
  activityResize=new ResizeObserver(paint);
  activityResize.observe(canvas);paint();
}
const portableUrls=[];
const decode=b64=>Uint8Array.from(atob(b64.trim()),ch=>ch.charCodeAt(0));
async function copyText(text){
  try{if(navigator.clipboard){await navigator.clipboard.writeText(text);return;}}catch(_error){}
  const field=document.createElement("textarea");
  field.className="sr-only";field.value=text;document.body.append(field);field.select();
  try{if(!document.execCommand("copy"))throw new Error("Select the draft text to copy it.");}
  finally{field.remove();}
}
async function boot(){
  $("#content").innerHTML='<p class="loading" role="status">Opening case exhibits…</p>';
  try{
    const snapshot=$("#case-snapshot");
    if(snapshot){
      if(!globalThis.DecompressionStream)throw new Error("Open this offline workspace with a recent version of Edge, Chrome, Firefox or Safari.");
      const stream=new Blob([decode(snapshot.textContent)]).stream().pipeThrough(new DecompressionStream("gzip"));
      const data=await new Response(stream).json();
      state.portable=true;
      state.data=data.case;
      state.statements=new Map(Object.entries(data.statements));
      $(".sidebar-foot small").textContent="Offline sample workspace";
    }else{
      if(location.protocol==="file:"){
        $("#content").innerHTML=page("Open the live workspace","Start Anveshan with Start-Anveshan.cmd, then open the local workspace.")+
          '<a class="action primary" href="http://127.0.0.1:8000/">Open live Anveshan ↗</a>';
        return;
      }
      state.workspace=await get("/api/workspace").then(response=>response.json()).catch(()=>null);
      state.data=await(await get("/api/case")).json();
    }
    state.account=Object.keys(state.data.statements)[0]||"";
    route();
  }catch(error){
    $("#content").innerHTML=page("Case could not load",error.message)+
      (location.protocol==="file:"?"":btn("Try again","retry","",true)+
      (state.workspace?.can_import?btn("Return to sample","workspace"):""));
  }
}

const savedPreference=(key,fallback)=>{
  try{return localStorage.getItem(key)||fallback;}catch(_error){return fallback;}
};
function remember(key,value){
  try{localStorage.setItem(key,value);}catch(_error){}
}
state.language=savedPreference("anveshan-language","en")==="hi"?"hi":"en";
state.graphLayout=savedPreference("anveshan-layout","landscape")==="vertical"?"vertical":"landscape";
state.trailHop="";
state.trailAccount="";
state.noticeDrafts=new Map();
const phrase=(en,hi)=>state.language==="hi"?hi:en;
const translation={
  "Investigation workspace":"जाँच कार्यक्षेत्र","Offline evidence":"ऑफ़लाइन साक्ष्य","Home":"मुखपृष्ठ","Case desk":"प्रकरण डेस्क",
  "Statements":"बैंक विवरण","Mule risk":"खाता जोखिम","Money trail":"धन प्रवाह","Infrastructure":"डिजिटल अवसंरचना",
  "Joint graph":"संबंध ग्राफ़","Lawful requests":"विधिसम्मत अनुरोध","Case report":"प्रकरण रिपोर्ट","Case intake":"प्रकरण पंजीकरण",
  "Model validation":"मॉडल सत्यापन","Judge check":"उत्तर-कुंजी जाँच","Evidence":"साक्ष्य","Review":"समीक्षा",
  "All complaints":"सभी शिकायतें","Follow the evidence.":"साक्ष्यों की कड़ियाँ जोड़ें।","Case activity":"प्रकरण गतिविधि",
  "Reported payments":"रिपोर्ट किए गए भुगतान","Traced movement":"ट्रेस किया गया धन प्रवाह","Reported loss":"रिपोर्ट की गई हानि",
  "Verified UTRs":"सत्यापित UTR","Accounts in trace":"धन प्रवाह में खाते","Estimated funds held":"खातों में अनुमानित राशि",
  "Explore money trail":"धन प्रवाह देखें","Open relationship graph":"संबंध ग्राफ़ खोलें","Hold-first list":"राशि वाले खातों की सूची",
  "Case timeline":"प्रकरण समयरेखा","Complaint register":"शिकायत रजिस्टर","Bank statements":"बैंक विवरण",
  "Preview a statement":"बैंक विवरण की झलक","Mule risk board":"संदिग्ध खाता जोखिम","Account evidence":"खाते के साक्ष्य",
  "Fund movement":"धन की आवाजाही","Funds still held":"खातों में शेष राशि","Terminal movements":"अंतिम दर्ज लेन-देन",
  "Hop evidence":"हर परत का साक्ष्य","Hop":"परत","Sender":"प्रेषक","Recipient":"प्राप्तकर्ता","Traced":"ट्रेस की गई राशि",
  "Provenance":"साक्ष्य स्रोत","Source":"स्रोत","Reset view":"दृश्य रीसेट करें","Pro rata":"आनुपातिक",
  "Joint relationship graph":"संयुक्त संबंध ग्राफ़","Case relationships":"प्रकरण के संबंध",
  "IP and hosting intelligence":"IP और होस्टिंग की जानकारी","Discovered subdomains":"मिले हुए सबडोमेन",
  "Historical DNS":"ऐतिहासिक DNS","Passive DNS history":"निष्क्रिय DNS इतिहास","Certificate pivots":"प्रमाणपत्र से मिले संबंध",
  "Certificate log":"प्रमाणपत्र लॉग","Shared accounts":"साझा खाते","Shared infrastructure":"साझा अवसंरचना",
  "Import evidence":"साक्ष्य अपलोड करें","Case ZIP":"प्रकरण ZIP","Import and analyze":"अपलोड और विश्लेषण करें",
  "Saved workspaces":"सहेजे गए प्रकरण","Sample case":"नमूना प्रकरण","Open":"खोलें",
  "Request drafts":"अनुरोध के प्रारूप","Edit notice":"नोटिस संपादित करें","New notice":"नया नोटिस",
  "Save PDF":"PDF सहेजें","Email notice":"नोटिस ईमेल करें",
  "Copy draft":"प्रारूप कॉपी करें","Export report":"रिपोर्ट निर्यात करें","Download PDF":"PDF डाउनलोड करें",
  "Download Excel":"Excel डाउनलोड करें","Evidence ledger":"साक्ष्य सूची","Chain verified":"साक्ष्य शृंखला सत्यापित",
  "Intake receipt":"पंजीकरण रसीद","Compare answer key":"उत्तर-कुंजी से तुलना करें","Held-out results":"परीक्षण परिणाम",
  "Review and copy information-request drafts for the relevant record holder.":"संबंधित संस्था के सूचना-अनुरोध प्रारूप की समीक्षा करें।",
  "Replay statement-led movements from a reported UTR.":"रिपोर्ट किए गए UTR से बैंक विवरण पर आधारित धन प्रवाह देखें।",
  "Import a PS05 ZIP to normalize statements, trace UTRs and score accounts.":"बैंक विवरण सामान्य करने, UTR ट्रेस करने और खाता जोखिम देखने के लिए PS05 ZIP अपलोड करें।",
  "Select a node for held funds and dwell time.":"खाते में बची राशि और समय देखने के लिए नोड चुनें।",
  "Assigned for internal review":"आंतरिक समीक्षा के लिए सौंपा गया",
  "Financial Fraud Review":"वित्तीय धोखाधड़ी समीक्षा","Digital Infrastructure Review":"डिजिटल अवसंरचना समीक्षा",
  "Evidence Quality Review":"साक्ष्य गुणवत्ता समीक्षा","Cross-Case Intelligence":"संबंधित प्रकरणों का विश्लेषण"
};
function translateInterface(){
  document.documentElement.lang=state.language;
  $("#language").value=state.language;
  $("#upload-shortcut").hidden=!state.workspace?.can_import;
  $("#upload-shortcut").textContent=phrase("Upload case","प्रकरण अपलोड करें");
  const search=$("#search");
  search.placeholder=phrase("Account, UTR or domain","खाता, UTR या डोमेन");
  search.setAttribute("aria-label",search.placeholder);
  for(const [selector,en] of [[".top-label","Investigation workspace"]]){
    $(selector).textContent=phrase(en,translation[en]);
  }
  if(state.language!=="hi")return;
  for(const root of [$("#content"),$("#navigation"),$("#scope")]){
    const walker=document.createTreeWalker(root,NodeFilter.SHOW_TEXT);
    while(walker.nextNode()){
      const node=walker.currentNode;
      if(node.parentElement.closest("pre,code,textarea"))continue;
      const match=translation[node.nodeValue.trim()];
      if(match)node.nodeValue=node.nodeValue.replace(node.nodeValue.trim(),match);
    }
  }
}
const noticeItems={
  bank:[
    ["Account opening and KYC records","खाता खोलने और KYC के अभिलेख"],
    ["Account statements for the specified period","निर्दिष्ट अवधि के खाता विवरण"],
    ["UTR, beneficiary and counterpart records","UTR, लाभार्थी और संबंधित लेन-देन के अभिलेख"],
    ["Transaction channel, timestamps and source records","लेन-देन माध्यम, समय और स्रोत अभिलेख"]
  ],
  registrar:[["Domain registration and change history","डोमेन पंजीकरण और बदलाव का इतिहास"],["Records preservation for the stated interval","निर्दिष्ट अवधि के अभिलेख सुरक्षित रखें"]],
  hosting:[["IP allocation history for the stated interval","निर्दिष्ट अवधि का IP आवंटन इतिहास"],["Preserve relevant service records","संबंधित सेवा अभिलेख सुरक्षित रखें"]],
  isp:[["IP and source-port allocation for the specified timestamp","निर्दिष्ट समय पर IP और स्रोत पोर्ट का आवंटन"]],
};
function noticeKey(record){
  return JSON.stringify([state.workspace?.selected||"sample",record?.ack||state.ack||"",record?.kind,record?.holder,record?.facts||{}]);
}
function openNotice(record,quick=false){
  const scope=record?.ack||state.ack||"";
  const facts=record?.facts||{};
  const key=noticeKey(record);
  const previous=state.noticeDrafts.get(key);
  const available=noticeItems[record?.kind||"bank"]||noticeItems.bank;
  const initial={
    number:"", date:"", office:"", authority:"", recipient:record?.holder||"", reference:scope,
    account:facts.account||"",ifsc:facts.ifsc||"",branch:"",utr:facts.utr||"", moment:facts.when||"",
    domain:facts.domain||"",ip:facts.ip||"",port:facts.port||"",asn:facts.asn||"", context:"",signature:"", orientation:"portrait",
  };
  const labels={
    number:["Notice reference","नोटिस क्रमांक"],date:["Notice date","नोटिस दिनांक"],office:["Office address and contact","कार्यालय का पता और संपर्क"],
    authority:["Legal authority (officer to verify)","विधिक आधार (अधिकारी सत्यापित करें)"],recipient:["Recipient and address","प्राप्तकर्ता और पता"],
    reference:["Complaint reference","शिकायत संदर्भ"],account:["Account number","खाता संख्या"],ifsc:["IFSC","IFSC"],branch:["Branch","शाखा"],
    utr:["UTR / reference","UTR / संदर्भ"],moment:["Transaction date or time window and time zone","लेन-देन की तारीख या समय अवधि और समय क्षेत्र"],
    domain:["Domain","डोमेन"],ip:["IP address","IP पता"],port:["Source port","स्रोत पोर्ट"],asn:["ASN","ASN"],
    context:["Case facts and purpose of the request","प्रकरण के तथ्य और अनुरोध का उद्देश्य"],signature:["Officer name and designation","अधिकारी का नाम और पद"]
  };
  const values=previous?.values||initial;
  const selectedChecks=previous?.checks||available.map(()=>Boolean(record));
  function print(current,checks,extra){
    const paper=$("#notice-print");
    paper.className=current.orientation==="landscape"?"notice-landscape":"notice-portrait";
    const lines=["reference","account","ifsc","branch","utr","moment","domain","ip","port","asn"].filter(field=>current[field])
      .map(field=>`<tr><th scope="row">${esc(phrase(...labels[field]))}</th><td>${esc(current[field])}</td></tr>`).join("");
    const items=available.filter((_,i)=>checks[i]).map(captions=>phrase(...captions)).concat(extra.split("\n").filter(Boolean));
    paper.innerHTML=`<header><h1>CYBER CRIME DEPARTMENT</h1><p>${esc(current.office)}</p></header>
    <p class="notice-mark">${phrase("DRAFT · FOR OFFICER REVIEW","प्रारूप · अधिकारी की समीक्षा हेतु")}</p>
    <div class="notice-ref"><span>${esc(phrase("Notice reference","नोटिस क्रमांक"))} · ${esc(current.number||"—")}</span><span>${esc(phrase("Date","दिनांक"))} · ${esc(current.date||"—")}</span></div>
    <h2>${phrase("NOTICE","नोटिस")}</h2>
    ${current.authority?`<p class="notice-authority">${esc(current.authority)}</p>`:""}
    <p><b>${phrase("To","प्रति")}</b><br>${esc(current.recipient||"—")}</p>
    ${lines?`<table aria-label="Case identifiers"><tbody>${lines}</tbody></table>`:""}
    ${current.context?`<p>${esc(current.context)}</p>`:""}
    ${items.length?`<h3>${phrase("Records requested","अनुरोधित अभिलेख")}</h3><ul>${items.map(item=>`<li>${esc(item)}</li>`).join("")}</ul>`:""}
    <p class="notice-signature">________________________<br>${esc(current.signature||phrase("Officer name and designation","अधिकारी का नाम और पद"))}</p>`;
    document.body.classList.add("printing-notice");
    window.print();
  }
  if(quick){print(values,selectedChecks,previous?.extra||"");return;}
  const fields=Object.entries(labels).map(([name,captions])=>{
    const caption=phrase(...captions);
    const multiline=["office","recipient","context"].includes(name);
    return `<label class="notice-field ${multiline?"notice-wide":""}">${esc(caption)}
      ${multiline?`<textarea name="${name}" rows="${name==="context"?4:2}">${esc(values[name])}</textarea>`:
      `<input name="${name}" type="${name==="date"?"date":"text"}" value="${esc(values[name])}">`}</label>`;
  }).join("");
  const checks=available.map((captions,i)=>`<label class="notice-check"><input type="checkbox" name="request-${i}"
    ${selectedChecks[i]?"checked":""}><span>${esc(phrase(...captions))}</span></label>`).join("");
  const dialog=$("#notice-editor");
  dialog.innerHTML=`<h2 id="notice-title">${phrase("Edit lawful notice","विधिसम्मत नोटिस संपादित करें")}</h2>
    <p class="secondary">${phrase("Draft for officer review. Confirm the authority, recipient and requested records before signing.","अधिकारी की समीक्षा हेतु प्रारूप। हस्ताक्षर से पहले विधिक आधार, प्राप्तकर्ता और अनुरोधित अभिलेख सत्यापित करें।")}</p>
    <form id="notice-form"><div class="notice-fields">${fields}</div>
    <fieldset><legend>${phrase("Records to request","अनुरोधित अभिलेख")}</legend>${checks}
    <label class="notice-field">${phrase("Additional requests","अतिरिक्त अनुरोध")}<textarea name="extra" rows="2">${esc(previous?.extra||"")}</textarea></label></fieldset>
    ${record?`<details><summary>${phrase("Source request notes","मूल अनुरोध के नोट")}</summary><pre>${esc(record.body)}</pre></details>`:""}
    <div class="notice-actions"><label>${phrase("Paper","पृष्ठ")} <select name="orientation">${options([["portrait",phrase("Portrait","ऊर्ध्वाधर")],["landscape",phrase("Landscape","क्षैतिज")]],values.orientation)}</select></label>
    <button type="button" class="action" id="notice-close">${phrase("Close","बंद करें")}</button>
    <button type="submit" class="action primary">${phrase("Print / Save as PDF","प्रिंट / PDF सहेजें")}</button></div></form>`;
  const form=$("#notice-form");
  const capture=()=>{
    const data=new FormData(form);
    const current=Object.fromEntries(Object.keys(initial).map(name=>[name,String(data.get(name)||"").trim()]));
    const checks=available.map((_,i)=>data.has("request-"+i));
    const extra=String(data.get("extra")||"").trim();
    state.noticeDrafts.set(key,{values:current,checks,extra});
    return {current,checks,extra};
  };
  form.addEventListener("input",capture);
  $("#notice-close").addEventListener("click",()=>{capture();dialog.close();});
  form.addEventListener("submit",event=>{
    event.preventDefault();
    const {current,checks,extra}=capture();
    print(current,checks,extra);
  });
  dialog.showModal();
}
window.addEventListener("afterprint",()=>document.body.classList.remove("printing-notice"));

function openNoticeMail(record){
  if(!record)return;
  let contacts=[];
  try{
    const saved=JSON.parse(savedPreference("anveshan-notice-cc","[]"));
    if(Array.isArray(saved))contacts=saved.filter(item=>typeof item?.name==="string"&&typeof item?.email==="string").slice(0,30);
  }catch(_error){}
  const prior=state.noticeDrafts.get(noticeKey(record));
  const edited=prior?.values;
  const relevant=noticeItems[record.kind]||noticeItems.bank;
  const selected=prior?.checks||relevant.map(()=>true);
  const renderedFacts=edited?[
    "Recipient: "+edited.recipient,"Complaint reference: "+edited.reference,
    ...[["Notice reference","number"],["Notice date","date"],["Office","office"],["Authority","authority"],
        ["Account","account"],["IFSC","ifsc"],["Branch","branch"],["UTR","utr"],["Date/time","moment"],
        ["Domain","domain"],["IP","ip"],["Source port","port"],["ASN","asn"],["Case facts","context"],["Officer","signature"]]
      .filter(([,field])=>edited[field]).map(([caption,field])=>caption+": "+edited[field]),
    "",...relevant.filter((_,index)=>selected[index]).map(item=>"- "+phrase(...item)),prior.extra||""
  ].join("\n"):record.body;
  const dialog=$("#notice-editor");
  dialog.innerHTML=`<h2 id="notice-title">${phrase("Email notice","नोटिस ईमेल करें")}</h2>
    <form id="notice-mail-form" class="stack">
      <label class="notice-field">To<input name="to" type="email" placeholder="recipient@bank.example" required></label>
      <label class="notice-field">${phrase("Bank CC contacts","बैंक CC संपर्क")}<select id="notice-cc-contact"></select></label>
      <label class="notice-field">${phrase("CC · separate addresses with commas","CC · पते अल्पविराम से अलग करें")}<input name="cc" type="text" placeholder="name@example.com"></label>
      <details><summary>${phrase("Save a verified CC contact","सत्यापित CC संपर्क सहेजें")}</summary>
        <div class="notice-fields"><label class="notice-field">${phrase("Contact name","संपर्क नाम")}<input id="cc-name" value="${esc(record.holder)}" maxlength="80"></label>
        <label class="notice-field">Email<input type="email" id="cc-address" maxlength="180"></label></div>
        <button type="button" class="action" id="cc-save">${phrase("Save to dropdown","ड्रॉपडाउन में सहेजें")}</button>
      </details>
      <label class="notice-field">${phrase("Subject","विषय")}<input name="subject" maxlength="180" value="${esc("Draft notice · "+record.ack)}" required></label>
      <label class="notice-field">${phrase("Message","संदेश")}<textarea name="body" rows="8" maxlength="12000" required>${esc("DRAFT · FOR OFFICER REVIEW\n\n"+renderedFacts)}</textarea></label>
      <label class="notice-field">${phrase("Attach saved PDF (optional, direct send only)","सहेजा गया PDF संलग्न करें (वैकल्पिक, सीधे भेजने पर)")}<input type="file" id="notice-mail-pdf" accept=".pdf,application/pdf"></label>
      <p id="notice-mail-status" role="status" class="secondary"></p>
      <label class="notice-check"><input name="confirmed" type="checkbox">${phrase("I verified the recipients and am authorized to send this message.","मैंने प्राप्तकर्ताओं की पुष्टि की है और यह संदेश भेजने के लिए अधिकृत हूँ।")}</label>
      <div class="notice-actions"><button type="button" id="notice-mail-close" class="action">${phrase("Close","बंद करें")}</button>
      <button type="button" class="action" id="notice-mail-client">${phrase("Open mail app","मेल ऐप खोलें")}</button>
      <button type="submit" class="action primary" id="notice-mail-send" disabled>${phrase("Send email","ईमेल भेजें")}</button></div>
    </form>`;
  const form=$("#notice-mail-form"),list=$("#notice-cc-contact"),status=$("#notice-mail-status"),send=$("#notice-mail-send");
  const refresh=()=>{list.innerHTML=options([["",phrase("Choose a saved contact","सहेजा गया संपर्क चुनें")],
    ...contacts.map(item=>[item.email,item.name+" · "+item.email])],"");};
  const setCC=email=>{
    const values=form.elements.cc.value.split(/[,;]/).map(text=>text.trim()).filter(Boolean);
    form.elements.cc.value=[...new Set([...values,email])].join(", ");
  };
  refresh();
  list.addEventListener("change",()=>{if(list.value)setCC(list.value);list.value="";});
  $("#cc-save").addEventListener("click",()=>{
    const name=$("#cc-name").value.trim(), address=$("#cc-address");
    const email=address.value.trim();
    if(!name||!email||!address.checkValidity()){status.textContent=phrase("Enter the contact name and a valid email address.","संपर्क का नाम और सही ईमेल पता दर्ज करें।");return;}
    contacts=[{name,email},...contacts.filter(item=>item.email!==email)].slice(0,30);
    remember("anveshan-notice-cc",JSON.stringify(contacts));refresh();setCC(email);address.value="";
    status.textContent=phrase("Contact added to CC.","संपर्क CC में जोड़ा गया।");
  });
  const payload=()=>{
    const data=Object.fromEntries(new FormData(form));
    data.confirmed=form.elements.confirmed.checked;
    return data;
  };
  $("#notice-mail-close").addEventListener("click",()=>dialog.close());
  $("#notice-mail-client").addEventListener("click",()=>{
    if(!form.reportValidity())return;
    if($("#notice-mail-pdf").files.length){
      status.textContent=phrase("Attach the PDF inside your mail app, or remove it here before opening the draft.","मेल ऐप में PDF संलग्न करें, या प्रारूप खोलने से पहले यहाँ से हटाएँ।");return;
    }
    const {to,cc,subject,body}=payload();
    const query=[["cc",cc],["subject",subject],["body",body]].filter(([,v])=>v).map(([k,v])=>k+"="+encodeURIComponent(v)).join("&");
    location.href="mailto:"+encodeURIComponent(to)+"?"+query;
  });
  form.addEventListener("submit",async event=>{
    event.preventDefault();
    const data=payload();
    if(!data.confirmed){status.textContent=phrase("Confirm the recipients and authorization first.","पहले प्राप्तकर्ताओं और अनुमति की पुष्टि करें।");return;}
    send.disabled=true;
    status.textContent=phrase("Submitting your email…","ईमेल भेजा जा रहा है…");
    try{
      const pdf=$("#notice-mail-pdf").files[0];
      if(pdf){
        if(pdf.size>2097152)throw new Error(phrase("Attach a PDF up to 2 MB.","अधिकतम 2 MB का PDF संलग्न करें।"));
        data.pdf=await new Promise((resolve,reject)=>{
          const reader=new FileReader();
          reader.onload=()=>resolve(reader.result.split(",",2)[1]);reader.onerror=reject;reader.readAsDataURL(pdf);
        });
      }
      const result=await(await get("/api/notice-mail",{method:"POST",headers:{"Content-Type":"application/json","X-Anveshan-Intake":"1"},body:JSON.stringify(data)})).json();
      status.textContent=result.transport==="outlook"
        ? phrase("Submitted to Outlook. Check its Outbox or Sent Items for status.","Outlook को भेजा गया। स्थिति के लिए Outbox या Sent Items देखें।")
        : phrase("Accepted by mail relay: ","मेल सर्वर ने स्वीकार किया: ")+result.accepted+
          (result.refused.length?phrase(". Refused: ","। अस्वीकार: ")+result.refused.join(", "):"");
    }catch(error){status.textContent=error.message;send.disabled=false;}
  });
  status.textContent=state.portable
    ? phrase("This offline viewer opens your mail app. Direct send is available from the local portal when it has a sending account.","यह ऑफ़लाइन व्यूअर मेल ऐप खोलता है। सीधे भेजने के लिए स्थानीय पोर्टल में प्रेषक खाता चाहिए।")
    : phrase("No direct sending account was detected. Use Open mail app to send through your signed-in mail app.","सीधे भेजने के लिए कोई खाता नहीं मिला। साइन इन किए हुए मेल ऐप से भेजने के लिए मेल ऐप खोलें।");
  if(!state.portable)get("/api/notice-mail").then(response=>response.json()).then(config=>{
    if(config.direct){
      send.disabled=false;
      status.textContent=config.transport==="outlook"
        ? phrase("Send email uses your default account in classic Outlook.","ईमेल भेजने के लिए क्लासिक Outlook का डिफ़ॉल्ट खाता इस्तेमाल होगा।")
        : phrase("Direct send is ready. Check the recipients and confirm before sending.","सीधे भेजने की सुविधा तैयार है। भेजने से पहले प्राप्तकर्ताओं की जाँच करके पुष्टि करें।");
    }
  }).catch(()=>{});
  dialog.showModal();
}
boot();
