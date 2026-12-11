/* EcoLoopChain shared front-end helpers (vanilla JS, no build step). */
const $ = (s, el = document) => el.querySelector(s);
const $$ = (s, el = document) => [...el.querySelectorAll(s)];
const ROLE = document.body.dataset.role || "";
const ORG = document.body.dataset.org || "";
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[c]));
const inr = (v) => v == null ? "—" : "₹" + Math.round(v).toLocaleString("en-IN");
const tons = (v) => v == null ? "—" : (+v).toLocaleString("en-IN", {maximumFractionDigits: 2}) + " t";
const pct = (v) => v == null ? "—" : (Math.abs(v - Math.round(v)) < .05 ? Math.round(v) : (+v).toFixed(1)) + "%";
const when = (iso) => iso ? new Date(iso).toLocaleString() : "";

async function api(path, opts = {}) {
  const o = {...opts, headers: {...(opts.headers || {})}};
  if (o.body && !(o.body instanceof FormData) && typeof o.body !== "string") {
    o.body = JSON.stringify(o.body); o.headers["Content-Type"] = "application/json";
  }
  const r = await fetch(path, o);
  const ct = r.headers.get("content-type") || "";
  const data = ct.includes("json") ? await r.json() : await r.text();
  if (!r.ok) {
    let msg = data && data.detail ? data.detail : r.statusText;
    if (Array.isArray(msg)) msg = msg.map((d) => `${(d.loc || []).slice(-1)[0]}: ${d.msg}`).join("; ");
    throw new Error(msg);
  }
  return data;
}

function toast(msg, level = "info", link) {
  const t = document.createElement("div");
  t.className = "toast " + level;
  t.innerHTML = esc(msg) + (link ? ` · <a href="${link}">open</a>` : "");
  $("#toasts").appendChild(t);
  setTimeout(() => t.remove(), 6500);
}

function busy(btn, on, label) {
  if (!btn) return;
  if (on) { btn.dataset.label = btn.innerHTML; btn.disabled = true; btn.innerHTML = `<span class="spinner"></span> ${label || "Working…"}`; }
  else { btn.disabled = false; btn.innerHTML = btn.dataset.label || btn.innerHTML; }
}

/* ---------- session / roles ---------- */
let META = null;
async function meta() { return META || (META = await api("/api/meta")); }
const ROLE_HOME = {generator: "/generator", manufacturer: "/manufacturer", collector: "/collector", admin: "/admin"};
async function setSession(role, org) {
  const m = await meta();
  if (!org) {
    if (role === "generator") org = m.factories.find((f) => !f.factory_id.startsWith("C"))?.factory_id;
    if (role === "collector") org = m.factories.find((f) => f.factory_id.startsWith("C"))?.factory_id;
    if (role === "manufacturer") org = m.manufacturers[0]?.manufacturer_id;
  }
  await api("/api/session", {method: "POST", body: {role, org_id: org || ""}});
  return org;
}
$("#roleSwitch")?.addEventListener("change", async (e) => {
  if (!e.target.value) return;
  await setSession(e.target.value);
  location.href = ROLE_HOME[e.target.value];
});
async function orgPicker(el, kind) {
  const m = await meta();
  const list = kind === "manufacturer" ? m.manufacturers.map((x) => [x.manufacturer_id, `${x.name} (${x.city})`])
    : m.factories.filter((f) => kind === "collector" ? f.factory_id.startsWith("C") : !f.factory_id.startsWith("C")).map((x) => [x.factory_id, `${x.name} (${x.city})`]);
  el.innerHTML = list.map(([id, n]) => `<option value="${id}" ${id === ORG ? "selected" : ""}>${esc(n)}</option>`).join("");
  el.addEventListener("change", async () => { await setSession(kind, el.value); location.reload(); });
  if (!ORG || !list.some(([id]) => id === ORG)) { await setSession(kind, el.value); location.reload(); }
}

/* ---------- drawer ---------- */
function openDrawer(html) { $("#drawer").innerHTML = `<button class="btn secondary sm" onclick="closeDrawer()" style="float:right">✕ Close</button>` + html; $("#drawer").classList.add("open"); $("#overlay").classList.add("open"); }
function closeDrawer() { $("#drawer").classList.remove("open"); $("#overlay").classList.remove("open"); }

/* ---------- live events (SSE with polling fallback) ---------- */
let unseen = 0;
const eventHandlers = [];
function onLiveEvent(fn) { eventHandlers.push(fn); }
function handleEvent(ev) {
  if (!(ev.roles || []).includes("all") && !(ev.roles || []).includes(ROLE)) return;
  const link = ev.data?.plan_id ? `/plans/${ev.data.plan_id}` : ev.data?.passport_id ? `/passport/${ev.data.passport_id}` : (ev.kind === "disruption" ? "/approvals" : null);
  toast(ev.title, ev.level === "warning" ? "warning" : "info", link);
  if (["disruption", "approval", "batch", "match", "pickup", "reserved", "delivery"].includes(ev.kind) && !(ev.kind === "pickup" && ROLE === "collector")) { unseen++; $("#bellBadge").style.display = "inline"; $("#bellBadge").textContent = unseen; }
  eventHandlers.forEach((f) => f(ev));
}
(function connect() {
  if (!window.EventSource) return poll();
  const es = new EventSource("/api/events");
  ["batch", "match", "pickup", "plan", "approval", "reserved", "disruption", "delivery"].forEach((k) => es.addEventListener(k, (m) => handleEvent(JSON.parse(m.data))));
  es.onerror = () => { es.close(); setTimeout(poll, 1000); };
})();
let lastId = 0;
async function poll() { try { const evs = await api("/api/events/recent?after=" + lastId); evs.forEach((e) => { if (lastId) handleEvent(e); lastId = Math.max(lastId, e.id); }); if (!lastId) lastId = 1; } catch (e) {} setTimeout(poll, 5000); }

/* ---------- shared renderers ---------- */
const STATUS_CHIP = {proposed: "info", buyer_approved: "info", seller_approved: "info", approved: "ok", reserved: "ok", in_transit: "info", delivered: "ok",
  rejected: "bad", declined: "bad", disrupted: "warn", superseded: "", reservation_failed: "bad", available: "ok", cancelled: "bad", quality_rejected: "bad",
  open: "info", matched: "info", fulfilled: "ok", no_supply: "warn", void: "bad", pass: "ok", conditional: "warn", fail: "bad", blocked: "bad"};
const chip = (s, label) => `<span class="chip ${STATUS_CHIP[s] ?? ""}">${esc(label || String(s).replace(/_/g, " "))}</span>`;
const VER_CHIP = {"independently verified": "ok", "self-reported": "warn", "AI-estimated": "ai"};
const verChip = (v) => `<span class="chip ${VER_CHIP[v] || ""}">${esc(v || "unknown")}</span>`;

function pathwayHtml(src, pw) {
  const st = (pw && pw.stages) || [];
  if (!st.length) return `<div class="pathway"><span class="node">${esc(src)}</span><span class="proc">direct use, no processing</span></div>`;
  return `<div class="pathway"><span class="node">${esc(st[0].from)}</span>` + st.map((s) =>
    `<span class="arrow">→</span><span class="proc">${esc(s.process)} · ${s.yield_pct}%</span><span class="arrow">→</span><span class="node">${esc(s.to)}</span>`).join("") + `</div>`;
}

function costBar(cb) {
  const tot = (cb.material || 0) + (cb.processing || 0) + (cb.transport || 0) || 1;
  const segs = [["material", "#1f7a4a", "Material"], ["processing", "#6cc597", "Processing"], ["transport", "#b7c4bd", "Transport"]];
  return `<div class="bar" role="img" aria-label="Cost breakdown">${segs.map(([k, c, l]) => `<span title="${l}: ${inr(cb[k])}" style="width:${(cb[k] || 0) / tot * 100}%;background:${c}"></span>`).join("")}</div>
  <div class="legend">${segs.map(([k, c, l]) => `<span><i style="background:${c}"></i>${l} ${inr(cb[k])}</span>`).join("")}</div>`;
}

function planCard(p, opts = {}) {
  const ex = p.explanation || {};
  const allocs = p.allocations || [];
  const best = opts.best ? " best" : "";
  const strat = {optimal_consolidated: "Optimised (multi-supplier)", single_supplier: "Single supplier", no_substitution: "Exact material only"}[p.strategy] || p.strategy;
  let actions = "";
  const canAct = ["proposed", "buyer_approved", "seller_approved"].includes(p.status);
  if (canAct && ROLE === "manufacturer" && !p.buyer_approved) actions += `<button class="btn sm" onclick="approvePlan('${p.plan_id}','buyer',this)">✓ Approve as buyer</button> <button class="btn danger sm" onclick="approvePlan('${p.plan_id}','buyer',this,false)">Decline</button>`;
  if (canAct && (ROLE === "generator" || ROLE === "collector") && allocs.some((a) => a.factory_id === ORG && !a.seller_approved)) actions += `<button class="btn sm" onclick="approvePlan('${p.plan_id}','seller',this,true,'${ORG}')">✓ Approve sale of my batch</button>`;
  if (canAct && ROLE === "admin") actions += `<button class="btn secondary sm" onclick="approvePlan('${p.plan_id}','buyer',this)">Buyer ✓ (demo)</button> <button class="btn secondary sm" onclick="approvePlan('${p.plan_id}','seller',this)">All sellers ✓ (demo)</button>`;
  return `<div class="plan${best}" id="plan-${p.plan_id}">
    <div class="head">${opts.best ? '<span class="chip ok">★ Recommended</span>' : ""}<b>${esc(strat)}</b>${chip(p.status)}
      ${ex.multi_stage ? '<span class="chip info">multi-stage pathway</span>' : ""}${ex.substitution ? '<span class="chip warn">substitution · needs approval</span>' : ""}
      ${ex.recovery_reason ? '<span class="chip warn">⚡ replacement plan</span>' : ""}<span class="spacer"></span><span class="price">${inr(p.cost_per_t)}<span class="small muted">/t delivered</span></span></div>
    <div class="row small" style="margin:8px 0"><div>Fulfils <b>${pct(p.fulfillment_pct)}</b> (${tons(p.total_output_t)})</div><div>Total <b>${inr(p.total_cost_inr)}</b></div>
      <div>${ex.virgin_price_per_t ? `vs virgin ${inr(ex.virgin_price_per_t)}/t` : ""}</div></div>
    ${ex.cost_breakdown ? costBar(ex.cost_breakdown) : ""}
    ${ex.recovery_reason ? `<div class="alert warn small">${esc(tidy(ex.recovery_reason))}. Needs approval again.</div>` : ""}
    ${(() => { const key = (a) => (a.batch?.material || "") + JSON.stringify((a.pathway?.stages || []).map((s) => s.to)), groups = uniqBy(allocs, key);
      return groups.map((g) => { const rows = allocs.filter((a) => key(a) === key(g)), show = rows.slice(0, 4);
        return `<div style="margin-top:8px;border-top:1px solid var(--line);padding-top:6px">${pathwayHtml(g.batch?.material, g.pathway)}
        <table class="small" style="margin-top:4px">${show.map((a) => `<tr><td><b>${esc(a.factory_name || a.factory_id)}</b></td><td>${tons(a.input_t)} → <b>${tons(a.output_t)}</b></td><td>${Math.round(a.distance_km)} km</td>
          <td style="text-align:right">${chip(a.quality_status)} ${a.seller_approved ? '<span class="chip ok">seller ✓</span>' : '<span class="chip">seller pending</span>'}</td></tr>`).join("")}</table>
        ${rows.length > show.length ? `<div class="small muted">+ ${rows.length - show.length} more supplier${rows.length - show.length > 1 ? "s" : ""} (${tons(rows.slice(4).reduce((s, a) => s + a.output_t, 0))})</div>` : ""}</div>`; }).join(""); })()}
    <ul class="small" style="margin:6px 0 10px 18px;padding:0">${(ex.reasons || []).map((r) => `<li>${esc(tidy(r))}</li>`).join("")}</ul>
    ${canAct && waitingText(p) ? (() => { const pend = uniqBy((p.allocations || []).filter((x) => !x.seller_approved), (x) => x.factory_id);
      return `<div class="alert info small signoff" style="margin:0 0 10px"><b>⏳ Sign-off checklist</b>
        <div class="row" style="margin-top:6px;gap:6px;flex-wrap:wrap">${p.buyer_approved ? `<span class="chip ok">✓ Buyer</span>` : `<button class="btn sm" onclick="approvePlan('${p.plan_id}','buyer',this)">✍ Buyer: ${esc(p.manufacturer?.name || "approve")}</button>`}
        ${allocs.filter((x) => x.seller_approved).map((x) => x.factory_name).filter((v, i, a) => a.indexOf(v) === i).map((n) => `<span class="chip ok">✓ ${esc(n)}</span>`).join("")}
        ${pend.map((x) => `<button class="btn secondary sm" onclick="approvePlan('${p.plan_id}','seller',this,true,'${x.factory_id}')">✍ Seller: ${esc(x.factory_name || x.factory_id)}</button>`).join("")}</div>
        <div class="tiny muted" style="margin-top:6px">Each button records that party's approval in the audit log. The load is reserved and QR passports are issued after the last one.</div></div>`; })() : ""}
    <div class="row"><div class="auto">${actions}</div><span class="spacer"></span><button class="btn secondary sm auto" onclick="explainPlan('${p.plan_id}')">🧠 Why this plan?</button><a class="btn secondary sm auto" href="/plans/${p.plan_id}">Details</a></div>
  </div>`;
}

/* ---------- presentation clean-up for engine text (also fixes plans stored before the wording change) ---------- */
function tidy(t) {
  return String(t ?? "")
    .replace(/Contamination ([\d.]+)% exceeds max ([\d.]+)%.*$/, "Contamination $1% is above the $2% limit.")
    .replace(/Moisture ([\d.]+)% exceeds max ([\d.]+)%.*$/, "Moisture $1% is above the $2% limit.")
    .replace(/Mandatory independent quality verification missing \(current: ([^)]+)\)\./, "Needs independent lab verification (currently $1).")
    .replace(/Quality evidence is (.+); buyer should inspect on delivery\./, "Quality is $1; inspect on delivery.")
    .replace(/Fulfils ([\d.]+)% of demand using (\d+) supplier batch\(es\)\./, (_, p, n) => `Covers ${Math.round(p)}% of the request from ${n} supplier${n === "1" ? "" : "s"}.`)
    .replace(/\((\d+\.\d)%\)/g, (_, v) => `(${Math.round(v)}%)`).replace(/(\d+)\.0%/g, "$1%")
    .replace(/Shortfall of ([\d.]+) t: .*$/, (_, q) => `${(+q).toFixed(1)} t short: not enough quality-approved supply yet.`)
    .replace(/Supplier is .* km away \(limit .*\)\./, "Too far for this request.")
    .replace("Uses a material substitution: requires explicit buyer approval.", "Material substitution: the buyer must approve it.")
    .replace("Includes a validated multi-stage recovery pathway.", "Uses a multi-step recovery pathway.");
}
const PROV = (p) => !p ? "—" : /groq/i.test(p) ? "AI (Groq)" : /NetworkX|OR-Tools/.test(p) ? "Optimiser" : /shortest/.test(p) ? "Route planner" : /human/.test(p) ? "Person" : /AI-estimated/.test(p) ? "AI + person" : /deterministic|rule/i.test(p) ? "Rules" : p;
const NAMES = {}; if (typeof meta === "function") setTimeout(() => meta().then((m) => { m.factories.forEach((f) => NAMES[f.factory_id] = f.name); m.manufacturers.forEach((x) => NAMES[x.manufacturer_id] = x.name); }).catch(() => {}), 0);
const WHO = (a) => { const [role, id] = String(a || "").split(":"); return id ? (NAMES[id] || id) : ({automation: "Automation", recovery_agent: "Recovery agent"}[role] || role); };
const ACT = (a) => ({pickup_at_facility: "pickup delivered", plan_auto_rejected: "plan screened out"}[a] || String(a).replace(/_/g, " "));
const SUM = (t) => String(t || "").split(/;\s*/).map(tidy).filter(Boolean).join(". ").replace(/\.\./g, ".").replace(/batches/g, "lots").replace(/\bbatch\b/g, "lot")
  .replace(/plan\(s\)/g, "plans").replace(/Parsed by groq:\S+/, "Request understood by AI").replace(/ at facility\./, " delivered to the processor.").replace(/for (C|G|F)\d{3}\b/, "");
const uniqBy = (arr, k) => { const s = new Set(); return (arr || []).filter((x) => { const v = k(x); if (s.has(v)) return false; s.add(v); return true; }); };
function caseTitle(r) { const p = r.preview || "", sol = (p.match(/IS Solution: ([^|]+)/) || [])[1], c = (p.match(/Country: ([^|]+)/) || [])[1];
  return sol ? `${sol.trim().replace(/:.*$/, "")}${c ? ` · ${c.trim()}` : ""}` : p.slice(0, 90); }

function waitingText(p) {
  const sellers = [...new Set((p.allocations || []).filter((a) => !a.seller_approved).map((a) => a.factory_name || a.factory_id))];
  const parts = []; if (!p.buyer_approved) parts.push(`buyer ${p.manufacturer?.name || ""}`.trim());
  if (sellers.length) parts.push(`seller${sellers.length > 1 ? "s" : ""} ${sellers.slice(0, 3).join(", ")}${sellers.length > 3 ? ` +${sellers.length - 3} more` : ""}`);
  return parts.length ? `Waiting for ${parts.join(" and ")}.` : "";
}
async function approvePlan(id, party, btn, approve = true, factory) {
  busy(btn, true);
  try {
    const p = await api(`/api/plans/${id}/approve`, {method: "POST", body: {party, approve, factory_id: factory || null}});
    toast(p.status === "reserved" ? "All parties approved: inventory reserved and QR passports issued." : `Recorded. ${waitingText(p)}`, "info", `/plans/${id}`);
    const el = $("#plan-" + id); if (el) el.outerHTML = planCard(p, {best: el.classList.contains("best")});
    document.dispatchEvent(new CustomEvent("plan-updated", {detail: p}));
  } catch (e) { toast(e.message, "error"); busy(btn, false); }
}

async function explainPlan(id) {
  openDrawer(`<div class="empty"><span class="spinner dark"></span></div>`);
  const [p, logs] = await Promise.all([api(`/api/plans/${id}`), api(`/api/audit?entity_id=${id}&limit=50`)]);
  const ex = p.explanation || {};
  openDrawer(`<h2>Why this plan?</h2><p class="muted small">${tons(p.demand?.quantity_t)} ${esc(p.demand?.material)}. Prices and quantities come from the optimiser, not from AI.</p>
    <h3>Decision</h3><ul>${(ex.reasons || []).map((r) => `<li>${esc(tidy(r))}</li>`).join("")}</ul>
    ${ex.cost_breakdown ? `<h3>Cost breakdown</h3>${costBar(ex.cost_breakdown)}` : ""}
    ${ex.candidates_considered ? `<p class="small muted">Best of ${ex.candidates_considered} supplier options compared.</p>` : ""}
    <h3>Recovery pathways</h3>${p.allocations.map((a) => `<div class="small"><b>${esc(a.batch_id)}</b> (${esc(a.factory_name)}) ${verChip(a.batch?.verification_status)}${pathwayHtml(a.batch?.material, a.pathway)}</div>`).join("")}
    ${(() => { const rj = uniqBy(ex.rejected_candidates, (r) => r.batch_id).filter((r) => !/km away/.test(r.reason)); return rj.length ? `<h3>Suppliers left out</h3><table><tr><th>Lot</th><th>Material</th><th>Why</th></tr>${rj.slice(0, 5).map((r) => `<tr><td>${esc(r.batch_id)}</td><td>${esc(r.material)}</td><td>${esc(tidy(r.reason))}</td></tr>`).join("")}</table>${rj.length > 5 ? `<p class="small muted">+${rj.length - 5} more</p>` : ""}` : ""; })()}
    ${(ex.references || []).length ? `<h3>Similar real-world cases</h3><ul class="small">${uniqBy(ex.references, caseTitle).slice(0, 2).map((r) => `<li>${esc(caseTitle(r))}</li>`).join("")}</ul>` : ""}
    <h3>Activity</h3><ul class="timeline">${logs.slice(0, 8).map((l) => `<li><b>${esc(ACT(l.action))}</b> · ${esc(WHO(l.actor))}<br><span class="muted">${esc(SUM(l.summary))} · ${when(l.ts)}</span></li>`).join("") || '<li class="muted">No activity yet.</li>'}</ul>`);
}

/* ---------- drag & drop ---------- */
function dropZone(el, input, onFile) {
  el.addEventListener("click", () => input.click());
  input.addEventListener("change", () => input.files[0] && onFile(input.files[0]));
  el.addEventListener("dragover", (e) => { e.preventDefault(); el.classList.add("over"); });
  el.addEventListener("dragleave", () => el.classList.remove("over"));
  el.addEventListener("drop", (e) => { e.preventDefault(); el.classList.remove("over"); e.dataTransfer.files[0] && onFile(e.dataTransfer.files[0]); });
}

/* ---------- Leaflet helpers ---------- */
// Map marker colours, brightened for the dark map theme (old colour -> new colour).
const MAP_COL = {"#26292c": "#2f3a35", "#8a5a00": "#e8901a", "#6aa889": "#3bb273", "#1f5f3a": "#1f7a4a"};
const ICON = (color, glyph) => { const c = MAP_COL[color] || color; return L.divIcon({className: "", html: `<div style="background:${c};color:#fff;border:2px solid #fff;border-radius:50%;width:26px;height:26px;display:grid;place-items:center;font-size:13px;box-shadow:0 0 0 3px ${c}33,0 6px 14px -4px ${c}">${glyph}</div>`, iconSize: [26, 26], iconAnchor: [13, 13]}); };
function baseMap(id) {
  const m = L.map(id).setView([12.85, 78.2], 8);
  L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {maxZoom: 18, attribution: "© OpenStreetMap contributors"}).addTo(m);
  return m;
}
function drawRoute(map, stops, color = "#1f7a4a", dash) {
  if (!stops || stops.length < 2) return null;
  const line = L.polyline(stops.map((s) => [s.lat, s.lon]), {color, weight: 3, opacity: .9, dashArray: dash, className: dash ? "" : "flow-route"}).addTo(map);
  stops.filter((s) => s.type === "facility").forEach((s) => L.circleMarker([s.lat, s.lon], {radius: 6, color: "#fff", weight: 2, fillColor: "#3bb273", fillOpacity: 1}).bindPopup(`<b>${esc(s.name)}</b><br>${esc(s.process)}`).addTo(map));
  return line;
}
