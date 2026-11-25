/* Sasta: the web app. Deals the hunter found, comparing one product across shops, watched products, alerts, settings. */
"use strict";
const $ = (s, el = document) => el.querySelector(s);
const view = $("#view");
const S = { min: null, sort: "new", site: "", q: "", real: false, status: null };

function h(s) { return String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c])); }
function rs(v) { return v == null ? "" : "₹" + Number(v).toLocaleString("en-IN", { maximumFractionDigits: Number(v) % 1 ? 2 : 0 }); }
function ago(t) {
  if (!t) return "never";
  const s = Date.now() / 1000 - t;
  if (s < 60) return "just now";
  if (s < 3600) return `${Math.round(s / 60)} min ago`;
  if (s < 86400) return `${Math.round(s / 3600)} hr ago`;
  return `${Math.round(s / 86400)} days ago`;
}
function inn(t) {
  const s = t - Date.now() / 1000;
  if (s <= 60) return "any moment";
  if (s < 3600) return `in ${Math.round(s / 60)} min`;
  const mins = Math.round(s / 60), hr = Math.floor(mins / 60), m = mins % 60;
  return `in ${hr} hr${m ? ` ${m} min` : ""}`;
}
function toast(msg) {
  const t = $("#toast"); t.textContent = msg; t.hidden = false;
  clearTimeout(toast.t); toast.t = setTimeout(() => { t.hidden = true; }, 2600);
}

async function api(path, body) {
  const r = await fetch("/api/" + path, body === undefined ? {} : { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
  let j = {};
  try { j = await r.json(); } catch (e) { j = { error: `The server answered ${r.status}.` }; }
  if (r.status === 401 && path !== "login") { showLogin(); throw new Error("signed out"); }
  if (!r.ok || j.error) throw new Error(j.error || `Error ${r.status}`);
  return j;
}

/* ---------------------------------------------------------------- sign in */
async function showLogin() {
  $("#tabs").hidden = true; $("#hunt").innerHTML = "";
  let me = { setup: true };
  try { me = await (await fetch("/api/me")).json(); } catch (e) {}
  const first = !me.setup;
  view.innerHTML = `<form class="login" id="lf"><div class="logo">%</div><h1>Sasta</h1>
    <p class="sub">${first ? "Deals of 40% off and better, found for you round the clock. First, choose a password for this app." : "Sign in to see your deals."}</p>
    <input type="password" id="pw" placeholder="${first ? "Choose a password (6+ characters)" : "Password"}" autocomplete="${first ? "new-password" : "current-password"}" required>
    <button class="btn hot" style="width:100%;margin-top:10px">${first ? "Start hunting" : "Sign in"}</button><div class="err" id="le"></div></form>`;
  $("#pw").focus();
  $("#lf").onsubmit = async (e) => {
    e.preventDefault();
    try { await api(first ? "setup" : "login", { password: $("#pw").value }); location.hash = "#/"; start(); }
    catch (err) { $("#le").textContent = err.message; }
  };
}

/* ---------------------------------------------------------------- the hunter's state, top right */
async function refreshStatus() {
  try {
    const s = S.status = await api("status");
    const el = $("#hunt");
    if (s.hunting) {
      el.innerHTML = `<span class="pulse"></span><b>Hunting</b> ${s.total ? `${Math.round(100 * s.done / s.total)}%` : ""}<br>${h(s.now || "")}`;
    } else {
      el.innerHTML = `<b>${s.deals}</b> deals · ${s.new_today} new today<br>next hunt ${s.next_hunt ? inn(s.next_hunt) : "soon"}`;
    }
  } catch (e) {}
}
setInterval(() => { if (!document.hidden && !$("#tabs").hidden) refreshStatus(); }, 15000);

/* ---------------------------------------------------------------- deals */
function dealCard(d) {
  const wow = S.status && d.pct >= S.status.wow_pct;
  const fresh = Date.now() / 1000 - d.first_seen < 86400;
  const badges = [];
  if (d.lowest) badges.push('<span class="badge">Lowest seen</span>');
  if (!d.real) badges.push(`<span class="badge warn">Usually ${rs(d.usual)}</span>`);
  if (fresh) badges.push('<span class="badge new">New</span>');
  return `<button class="deal" data-id="${d.id}">
    <div class="img">${d.image ? `<img loading="lazy" src="${h(d.image)}" alt="" referrerpolicy="no-referrer" onerror="this.replaceWith(Object.assign(document.createElement('div'),{className:'noimg',textContent:'%'}))">` : '<div class="noimg">%</div>'}</div>
    ${d.pct ? `<span class="off ${wow ? "wow" : ""}">${d.pct}% off</span>` : ""}
    <div class="body"><div class="title">${h(d.title)}</div>
      <div class="price"><b>${rs(d.price)}</b>${d.mrp ? `<s>${rs(d.mrp)}</s>` : ""}</div>
      ${badges.length ? `<div class="badges">${badges.join("")}</div>` : ""}
      <div class="shop">${h(d.site_name)}</div></div></button>`;
}

async function vDeals() {
  if (S.min == null) S.min = (S.status && S.status.min_pct) || 40;
  const q = new URLSearchParams({ min: S.min, sort: S.sort, site: S.site, q: S.q, real: S.real ? 1 : "", limit: 120 });
  const d = await api("deals?" + q);
  const st = S.status || {};
  const mins = [...new Set([st.min_pct || 40, 50, 60, 70, 80])].sort((a, b) => a - b);
  view.innerHTML = `
    <div class="bar"><input type="search" id="dq" placeholder="Search deals" value="${h(S.q)}">
      <select id="ds" style="width:auto;flex:none"><option value="new">Newest</option><option value="pct">Biggest % off</option><option value="price">Cheapest</option><option value="low">Nearest lowest</option></select></div>
    <div class="chips">${mins.map((m) => `<button class="chip ${S.min == m ? "on" : ""}" data-min="${m}">${m}%+</button>`).join("")}
      <button class="chip ${S.real ? "on" : ""}" id="real">Real deals only</button></div>
    ${d.sites.length > 1 ? `<div class="chips"><button class="chip ${!S.site ? "on" : ""}" data-site="">All shops</button>${d.sites.map((s) => `<button class="chip ${S.site === s.id ? "on" : ""}" data-site="${h(s.id)}">${h(s.name)}<span class="n">${s.n}</span></button>`).join("")}</div>` : ""}
    ${d.deals.length ? `<div class="deals">${d.deals.map(dealCard).join("")}</div>` : emptyDeals(st)}`;
  $("#ds").value = S.sort;
  $("#ds").onchange = (e) => { S.sort = e.target.value; vDeals(); };
  let t; $("#dq").oninput = (e) => { S.q = e.target.value; clearTimeout(t); t = setTimeout(() => vDeals().then(() => { const x = $("#dq"); x.focus(); x.setSelectionRange(x.value.length, x.value.length); }), 300); };
  view.querySelectorAll("[data-min]").forEach((b) => b.onclick = () => { S.min = +b.dataset.min; vDeals(); });
  view.querySelectorAll("[data-site]").forEach((b) => b.onclick = () => { S.site = b.dataset.site; vDeals(); });
  $("#real").onclick = () => { S.real = !S.real; vDeals(); };
  view.querySelectorAll(".deal").forEach((b) => b.onclick = () => openDeal(+b.dataset.id));
  const hn = $("#huntnow"); if (hn) hn.onclick = huntNow;
}
function emptyDeals(st) {
  if (S.q || S.site || S.real) return '<div class="empty"><div class="big">%</div>No deals match. Try fewer filters.</div>';
  return `<div class="empty"><div class="big">%</div><p>${st.hunting ? "The hunter is out looking right now. Deals appear here as they're found." : "No deals yet. The hunter searches every shop on a schedule; start one now if you like."}</p>
    ${st.hunting ? "" : '<button class="btn hot" id="huntnow">Hunt now</button>'}<p class="small">Shops not giving results? Check them in <a href="#/settings">Settings → Shops</a>.</p></div>`;
}
async function huntNow() {
  try { await api("hunt/now", {}); toast("Hunting started"); setTimeout(refreshStatus, 800); } catch (e) { toast(e.message); }
}

/* the deal sheet: picture, price history, buy, watch */
function sheet(html) {
  $("#sheet").innerHTML = `<div class="grab"></div><button class="sheet-x" id="sheetx" aria-label="Close">✕</button>${html}`; $("#sheet").hidden = false; $("#sheetbg").hidden = false;
  $("#sheetx").onclick = closeSheet;
  $("#sheet").scrollTop = 0;
}
function closeSheet() { $("#sheet").hidden = true; $("#sheetbg").hidden = true; }
$("#sheetbg").onclick = closeSheet;

function chart(hist, now) {
  const pts = (hist || []).slice();
  if (now && (!pts.length || pts[pts.length - 1][1] !== now)) pts.push([Date.now() / 1000, now]);
  if (pts.length < 2) return '<p class="muted small">Price history builds up as the hunter sees this product again.</p>';
  pts.push([Date.now() / 1000, pts[pts.length - 1][1]]);
  const W = 600, H = 130, P = 8, t0 = pts[0][0], t1 = pts[pts.length - 1][0] || t0 + 1;
  const ps = pts.map((p) => p[1]), lo = Math.min(...ps), hi = Math.max(...ps), span = hi - lo || hi * 0.1 || 1;
  const x = (t) => P + (W - 2 * P) * (t - t0) / ((t1 - t0) || 1), y = (v) => 18 + (H - 36) * (1 - (v - lo) / span);
  let d = ""; pts.forEach((p, i) => { d += (i ? `H${x(p[0]).toFixed(1)}V` : `M${x(p[0]).toFixed(1)},`) + y(p[1]).toFixed(1); });
  return `<svg class="chart" viewBox="0 0 ${W} ${H}" preserveAspectRatio="none"><path class="ar" d="${d}V${H}H${P}Z" opacity=".6"/><path class="ln" d="${d}"/>
    <text x="${P}" y="12">high ${rs(hi)}</text><text x="${P}" y="${H - 3}">low ${rs(lo)}</text><text x="${W - P}" y="${H - 3}" text-anchor="end">${new Date(t0 * 1000).toLocaleDateString("en-IN", { day: "numeric", month: "short" })} → today</text></svg>`;
}

async function openDeal(id) {
  const d = await api("deals/" + id);
  const name = (S.lastSites || {})[d.site] || d.site;
  sheet(`<div class="hero">${d.image ? `<img src="${h(d.image)}" alt="" referrerpolicy="no-referrer">` : ""}${d.pct ? `<span class="off ${S.status && d.pct >= S.status.wow_pct ? "wow" : ""}">${d.pct}% off</span>` : ""}</div>
    <h3>${h(d.title)}</h3>
    <div class="price"><b style="font-size:26px">${rs(d.price)}</b>${d.mrp ? `<s>MRP ${rs(d.mrp)}</s>` : ""}</div>
    <p class="small muted">${d.real ? (d.low && d.price <= d.low + 0.5 && d.usual ? "The lowest price Sasta has seen for this." : d.usual ? `Usually ${rs(d.usual)}: this is below its usual price.` : "First time Sasta has seen this: its price history starts now.")
      : `Careful: it usually sells around ${rs(d.usual)}, so the big "% off" comes from a high MRP.`} Found ${ago(d.first_seen)}${d.query ? ` hunting “${h(d.query)}”` : ""}, last seen ${ago(d.last_seen)}.</p>
    ${chart(d.history, d.price)}
    ${d.url ? `<a class="btn hot" style="width:100%;margin-top:12px" href="${h(d.url)}" target="_blank" rel="noopener">Open in shop</a>` : ""}
    <div class="btns" style="margin-top:8px"><button class="btn" id="dw" style="flex:1">Watch price</button><button class="btn" id="dsv" style="flex:1">${d.saved ? "Saved ✓" : "Save"}</button><button class="btn" id="dh" style="flex:1">Hide</button></div>`);
  $("#dw").onclick = async () => { try { await api("watch", { url: d.url, title: d.title }); toast("Watching its price"); } catch (e) { toast(e.message); } };
  $("#dsv").onclick = async () => { await api(`deals/${id}/${d.saved ? "unsave" : "save"}`, {}); closeSheet(); toast(d.saved ? "Removed from saved" : "Saved"); };
  $("#dh").onclick = async () => { await api(`deals/${id}/hide`, {}); closeSheet(); toast("Hidden"); route(); };
}

/* ---------------------------------------------------------------- compare one product */
async function vCompare() {
  view.innerHTML = `<h1>Compare</h1><p class="sub">One product's price on every shop, right now.</p>
    <form class="bar" id="cf"><input type="search" id="cq" placeholder="e.g. boAt Airdopes 141" value="${h(S.cq || "")}"><button class="btn hot">Search</button></form><div id="cres"></div>`;
  $("#cf").onsubmit = (e) => { e.preventDefault(); S.cq = $("#cq").value.trim(); runCompare(); };
  if (S.cres) drawCompare(S.cres);
}
async function runCompare() {
  if (!S.cq) return;
  $("#cres").innerHTML = '<div class="empty"><span class="pulse" style="display:inline-block;width:10px;height:10px;border-radius:50%;background:var(--hot);animation:pulse 1.2s infinite"></span> Asking every shop… this takes a few seconds.</div>';
  try { S.cres = await api("compare?q=" + encodeURIComponent(S.cq)); drawCompare(S.cres); }
  catch (e) { $("#cres").innerHTML = `<div class="err">${h(e.message)}</div>`; }
}
function drawCompare(r) {
  const el = $("#cres"); if (!el) return;
  const failed = Object.values(r.shops).filter((s) => !s.count);
  el.innerHTML = `${r.best.length ? `<div class="card compare-best"><h2 style="margin-top:0">Cheapest at each shop</h2>${r.best.map((p) => `
      <a class="row" href="${h(p.url)}" target="_blank" rel="noopener" style="text-decoration:none">${p.image ? `<img class="thumb" src="${h(p.image)}" alt="" referrerpolicy="no-referrer">` : ""}
      <div class="grow"><div class="t">${h(p.site_name)}</div><div class="m">${h(p.title)}</div></div>
      <div style="text-align:right"><div class="p">${rs(p.price)}</div>${p.pct ? `<div class="m">${p.pct}% off</div>` : ""}</div></a>`).join("")}</div>`
    : `<div class="empty">No shop had “${h(r.q)}”.</div>`}
    ${r.items.length > r.best.length ? `<h2>All results (${r.items.length})</h2><div class="card">${r.items.slice(0, 60).map((p) => `
      <a class="row" href="${h(p.url)}" target="_blank" rel="noopener" style="text-decoration:none"><div class="grow"><div class="t" style="font-weight:500">${h(p.title)}</div><div class="m">${h(p.site_name)}${p.pct ? ` · ${p.pct}% off` : ""}</div></div><b>${rs(p.price)}</b></a>`).join("")}</div>` : ""}
    ${failed.length ? `<p class="small muted">No results from ${failed.map((s) => `${h(s.name)}${s.error ? ` (${h(s.error)})` : ""}`).join(", ")}.</p>` : ""}`;
}

/* ---------------------------------------------------------------- watched products */
async function vWatch() {
  const d = await api("watch");
  view.innerHTML = `<h1>Watch</h1><p class="sub">Paste a product's link and Sasta checks its price for you, and tells you when it drops.</p>
    <form class="card" id="wf"><label class="f" for="wu">Product link</label><input type="url" id="wu" placeholder="In the shop's app: Share → Copy link" required>
      <label class="f" for="wt">Tell me when it's at or below (optional)</label><input type="number" id="wt" inputmode="decimal" placeholder="₹ target price">
      <button class="btn hot" style="margin-top:12px;width:100%">Watch this product</button><div class="err" id="we"></div></form>
    ${d.watch.length ? `<div class="card">${d.watch.map((w) => `<div class="row" data-w="${w.id}" style="cursor:pointer">${w.image ? `<img class="thumb" src="${h(w.image)}" alt="" referrerpolicy="no-referrer">` : '<div class="thumb"></div>'}
      <div class="grow"><div class="t">${h(w.title || w.url)}</div><div class="m">${h(w.site_name || "")}${w.target ? ` · target ${rs(w.target)}` : ""}${w.low ? ` · lowest ${rs(w.low)}` : ""}</div>
      ${w.last_error ? `<div class="m" style="color:var(--bad)">${h(w.last_error)}</div>` : `<div class="m">checked ${ago(w.last_at)}</div>`}</div>
      <div style="text-align:right"><b style="font:800 18px var(--display)">${w.price ? rs(w.price) : "–"}</b>${w.target && w.price && w.price <= w.target ? '<div class="badge">Target hit</div>' : ""}</div></div>`).join("")}</div>`
    : '<div class="empty">Nothing watched yet.</div>'}`;
  $("#wf").onsubmit = async (e) => {
    e.preventDefault(); $("#we").textContent = "Reading the product…";
    try { const r = await api("watch", { url: $("#wu").value, target: $("#wt").value }); toast(r.read ? "Watching" : "Added; the price couldn't be read yet"); vWatch(); }
    catch (err) { $("#we").textContent = err.message; }
  };
  view.querySelectorAll("[data-w]").forEach((r) => r.onclick = () => openWatch(+r.dataset.w));
}
async function openWatch(id) {
  const w = await api("watch/" + id);
  sheet(`${w.image ? `<div class="hero"><img src="${h(w.image)}" alt="" referrerpolicy="no-referrer"></div>` : ""}<h3>${h(w.title || w.url)}</h3>
    <div class="price"><b style="font-size:26px">${w.price ? rs(w.price) : "–"}</b>${w.mrp ? `<s>MRP ${rs(w.mrp)}</s>` : ""}</div>
    <p class="small muted">Lowest ${rs(w.low) || "–"} · highest ${rs(w.high) || "–"} · checked ${ago(w.last_at)}${w.last_error ? ` · <span style="color:var(--bad)">${h(w.last_error)}</span>` : ""}</p>
    ${chart(w.history, w.price)}
    <label class="f" for="wt2">Tell me when it's at or below</label><div class="bar" style="margin:0"><input type="number" id="wt2" inputmode="decimal" value="${w.target || ""}" placeholder="₹"><button class="btn" id="wts">Save</button></div>
    <div class="btns" style="margin-top:12px"><a class="btn hot" style="flex:1" href="${h(w.url)}" target="_blank" rel="noopener">Open in shop</a><button class="btn" id="wc">Check now</button><button class="btn" id="wd">Stop watching</button></div>`);
  $("#wts").onclick = async () => { await api("watch/" + id, { target: $("#wt2").value }); toast("Saved"); };
  $("#wc").onclick = async () => { $("#wc").disabled = true; try { await api(`watch/${id}/check`, {}); openWatch(id); } catch (e) { toast(e.message); $("#wc").disabled = false; } };
  $("#wd").onclick = async () => { await api(`watch/${id}/delete`, {}); closeSheet(); vWatch(); };
}

/* ---------------------------------------------------------------- alerts */
async function vAlerts() {
  const [a, n] = await Promise.all([api("alerts"), api("notices")]);
  const st = S.status || {};
  view.innerHTML = `<h1>Alerts</h1><p class="sub">You're told about every deal of <b>${st.wow_pct || 70}% off or more</b>. Add words here to also hear about deals on things you want.</p>
    <form class="card" id="af"><label class="f" for="aw">Words to look for</label><input type="text" id="aw" placeholder="e.g. air fryer, iphone 15, nike shoes" required>
      <div class="grid2"><div><label class="f" for="ap">Max price (optional)</label><input type="number" id="ap" inputmode="decimal" placeholder="₹"></div>
      <div><label class="f" for="ac">At least % off</label><input type="number" id="ac" inputmode="numeric" placeholder="${st.min_pct || 40}"></div></div>
      <button class="btn hot" style="margin-top:12px;width:100%">Add alert</button><div class="err" id="ae"></div></form>
    ${a.alerts.length ? `<div class="card">${a.alerts.map((x) => `<div class="row"><div class="grow"><div class="t">${h(x.words)}</div>
      <div class="m">${x.max_price ? `up to ${rs(x.max_price)} · ` : ""}${x.min_pct || st.min_pct || 40}%+ off · <a href="#/" data-q="${h(x.words)}">${x.matches} deal${x.matches === 1 ? "" : "s"} now</a></div></div>
      <label class="switch"><input type="checkbox" data-at="${x.id}" ${x.enabled ? "checked" : ""}><span></span></label><button class="btn sm" data-ad="${x.id}" aria-label="Delete">✕</button></div>`).join("")}</div>` : ""}
    ${!st.notify ? `<div class="card" style="background:var(--warn-soft)"><b>Alerts aren't reaching your phone yet.</b> <span class="small">Set up Telegram or ntfy in <a href="#/settings">Settings</a>; until then they're listed below.</span></div>` : ""}
    <h2>Sent to you</h2>${n.notices.length ? `<div class="card">${n.notices.map((x) => `<div class="row"><div class="grow"><div class="t" style="white-space:pre-line;font-weight:500">${h(x.text)}</div><div class="m">${ago(x.t)}</div></div>${x.url ? `<a class="btn sm" href="${h(x.url)}" target="_blank" rel="noopener">Open</a>` : ""}</div>`).join("")}</div>` : '<div class="empty">Nothing yet.</div>'}`;
  $("#af").onsubmit = async (e) => {
    e.preventDefault();
    try { await api("alerts", { words: $("#aw").value, max_price: $("#ap").value, min_pct: $("#ac").value }); toast("Alert added"); vAlerts(); }
    catch (err) { $("#ae").textContent = err.message; }
  };
  view.querySelectorAll("[data-at]").forEach((c) => c.onchange = () => api(`alerts/${c.dataset.at}/toggle`, {}));
  view.querySelectorAll("[data-ad]").forEach((b) => b.onclick = async () => { await api(`alerts/${b.dataset.ad}/delete`, {}); vAlerts(); });
  view.querySelectorAll("[data-q]").forEach((l) => l.onclick = () => { S.q = l.dataset.q; S.site = ""; });
}

/* ---------------------------------------------------------------- settings */
function dotFor(x) {
  if (!x.enabled) return "";
  if (x.last_error) return "bad";
  if (x.last_ok) return "ok";
  return "wait";
}
async function vSettings() {
  const [s, si, hu, fe] = await Promise.all([api("settings"), api("sites"), api("hunts"), api("feeds")]);
  S.lastSites = Object.fromEntries(si.sites.map((x) => [x.id, x.name]));
  const kinds = hu.kinds;
  view.innerHTML = `<h1>Settings</h1>
    <h2>What counts as a deal</h2>
    <form class="card" id="rf"><div class="grid2"><div><label class="f" for="mp">A deal is at least</label><input type="number" id="mp" value="${s.min_pct}" min="5" max="95"><div class="hint">% off</div></div>
      <div><label class="f" for="wp">Always alert me at</label><input type="number" id="wp" value="${s.wow_pct}" min="10" max="99"><div class="hint">% off or more (if it's a real deal)</div></div></div>
      <button class="btn hot" style="margin-top:12px">Save</button></form>

    <h2>Alerts to your phone</h2>
    <form class="card" id="nf"><p class="small muted" style="margin-top:0"><b>Telegram:</b> message <b>@BotFather</b>, send /newbot, and paste the token it gives. Then send any message to your new bot, and message <b>@userinfobot</b> to get your chat ID.</p>
      <label class="f" for="tt">Telegram bot token</label><input type="text" id="tt" value="${h(s.telegram_token)}" placeholder="123456:ABC…" autocomplete="off">
      <label class="f" for="tc">Your Telegram chat ID</label><input type="text" id="tc" value="${h(s.telegram_chat)}" placeholder="e.g. 123456789">
      <label class="f" for="nu">Or ntfy topic address (optional)</label><input type="url" id="nu" value="${h(s.ntfy_url)}" placeholder="https://ntfy.sh/your-secret-topic">
      <div class="hint">ntfy is a free app that shows phone notifications: install it, subscribe to a topic name only you know, and paste its address here.</div>
      <div class="btns" style="margin-top:12px"><button class="btn hot">Save</button><button class="btn" type="button" id="nt">Send a test</button></div><div id="nm"></div></form>

    <h2>Shops <span class="muted small">(${si.sites.filter((x) => x.enabled).length} on)</span></h2>
    <div class="card">${si.sites.map((x) => `<div class="row"><span class="dot ${dotFor(x)}"></span><div class="grow"><div class="t">${h(x.name)} <span class="muted small">${h(kinds[x.kind] || "Added by you")}</span></div>
      <div class="m">${!x.enabled ? "Off" : x.last_error ? `<span style="color:var(--bad)">${h(x.last_error)}</span>` : x.last_ok ? `Working · ${x.last_count} products read ${ago(x.last_ok)} · ${x.deals} deals` : "Not tried yet"}${x.note ? `<br>${h(x.note)}` : ""}</div></div>
      <button class="btn sm" data-test="${h(x.id)}">Test</button><label class="switch"><input type="checkbox" data-site="${h(x.id)}" ${x.enabled ? "checked" : ""}><span></span></label>
      ${x.builtin ? "" : `<button class="btn sm" data-sdel="${h(x.id)}" aria-label="Remove">✕</button>`}</div>`).join("")}</div>
    <details class="card"><summary style="font-weight:600;cursor:pointer">Add another shop or app</summary>
      <form id="sf"><p class="small muted">Search for anything on the shop's website, copy the address from the browser, and put <b>{q}</b> where your search words are.</p>
      <label class="f" for="sn">Shop name</label><input type="text" id="sn" placeholder="e.g. Nykaa" required>
      <label class="f" for="su">Search address</label><input type="url" id="su" placeholder="https://www.nykaa.com/search/result/?q={q}" required>
      <button class="btn hot" style="margin-top:12px">Add and test</button><div class="err" id="se"></div></form></details>

    <h2>What to hunt for</h2>
    <div class="card"><p class="small muted" style="margin-top:0">Every hunt searches each shop for these, sorted by discount where the shop allows. Add what you'd buy.</p>
      <div class="chips" style="flex-wrap:wrap">${hu.hunts.map((x) => `<span class="chip ${x.enabled ? "" : "muted"}" style="cursor:default">${h(x.query)}<span class="n">${x.kinds ? h(x.kinds.split(",").map((k) => kinds[k]).join(", ")) : "all shops"}</span>
        <button class="btn link" data-hdel="${x.id}" aria-label="Remove ${h(x.query)}" style="padding:0 0 0 6px">✕</button></span>`).join("")}</div>
      <form id="hf" class="bar" style="flex-wrap:wrap"><input type="text" id="hq" placeholder="Add: e.g. running shoes" style="flex:1;min-width:180px">
        <select id="hk" style="width:auto"><option value="">All shops</option>${Object.entries(kinds).map(([k, v]) => `<option value="${k}">${v}</option>`).join("")}</select><button class="btn">Add</button></form></div>

    <h2>Deal feeds</h2>
    <div class="card"><p class="small muted" style="margin-top:0">Deal communities post loot deals within minutes. Sasta reads their feeds and keeps the ones ${s.min_pct}%+ off.</p>
      ${fe.feeds.map((x) => `<div class="row"><span class="dot ${dotFor(x)}"></span><div class="grow"><div class="t">${h(x.name)}</div><div class="m">${x.last_error ? `<span style="color:var(--bad)">${h(x.last_error)}</span>` : x.last_ok ? `Working · ${x.last_count} posts read ${ago(x.last_ok)}` : "Not read yet"}</div></div>
        <button class="btn sm" data-ftest="${x.id}">Test</button><label class="switch"><input type="checkbox" data-feed="${x.id}" ${x.enabled ? "checked" : ""}><span></span></label><button class="btn sm" data-fdel="${x.id}" aria-label="Remove">✕</button></div>`).join("")}
      <form id="ff"><div class="grid2"><input type="text" id="fn" placeholder="Name" required><input type="url" id="fu" placeholder="Feed address (RSS)" required></div><button class="btn" style="margin-top:8px">Add feed</button><div class="err" id="fe"></div></form></div>

    <h2>Timing</h2>
    <form class="card" id="tf"><div class="grid2">
      <div><label class="f" for="he">Hunt every</label><input type="number" id="he" value="${s.hunt_every}"><div class="hint">minutes (30 – 1440)</div></div>
      <div><label class="f" for="fev">Read feeds every</label><input type="number" id="fev" value="${s.feed_every}"><div class="hint">minutes</div></div>
      <div><label class="f" for="we2">Check watched every</label><input type="number" id="we2" value="${s.watch_every}"><div class="hint">minutes</div></div>
      <div><label class="f" for="gp">Wait between pages</label><input type="number" id="gp" value="${s.gap}"><div class="hint">seconds, per shop (be gentle)</div></div>
      <div><label class="f" for="kd">Forget deals after</label><input type="number" id="kd" value="${s.keep_days}"><div class="hint">days unseen (saved ones stay)</div></div></div>
      <div class="btns" style="margin-top:12px"><button class="btn hot">Save</button><button class="btn" type="button" id="hn">Hunt now</button><button class="btn" type="button" id="fn2">Read feeds now</button></div></form>

    <h2>Password</h2>
    <form class="card bar" id="pf"><input type="password" id="np" placeholder="New password" autocomplete="new-password"><button class="btn">Change</button></form>
    <p class="small muted">Sasta ${h((S.status || {}).version || "")} · <a href="#" id="lo">Sign out</a></p>`;

  const num = (id) => $(id).value;
  $("#rf").onsubmit = async (e) => { e.preventDefault(); try { await api("settings", { min_pct: num("#mp"), wow_pct: num("#wp") }); S.min = null; await refreshStatus(); toast("Saved"); } catch (err) { toast(err.message); } };
  $("#nf").onsubmit = async (e) => { e.preventDefault(); try { await api("settings", { telegram_token: $("#tt").value, telegram_chat: $("#tc").value, ntfy_url: $("#nu").value }); refreshStatus(); toast("Saved"); } catch (err) { toast(err.message); } };
  $("#nt").onclick = async () => {
    $("#nm").innerHTML = "";
    try { await api("settings", { telegram_token: $("#tt").value, telegram_chat: $("#tc").value, ntfy_url: $("#nu").value }); const r = await api("notify/test", {}); $("#nm").innerHTML = r.ok ? '<div class="okmsg">Sent. Check your phone.</div>' : `<div class="err">${h(r.error)}</div>`; }
    catch (err) { $("#nm").innerHTML = `<div class="err">${h(err.message)}</div>`; }
  };
  view.querySelectorAll("[data-site]").forEach((c) => c.onchange = () => api("sites/" + c.dataset.site, { enabled: c.checked }).then(() => toast(c.checked ? "On" : "Off")));
  view.querySelectorAll("[data-sdel]").forEach((b) => b.onclick = async () => { await api(`sites/${b.dataset.sdel}/delete`, {}); vSettings(); });
  view.querySelectorAll("[data-test]").forEach((b) => b.onclick = () => testShop(b.dataset.test));
  $("#sf").onsubmit = async (e) => { e.preventDefault(); try { const r = await api("sites", { name: $("#sn").value, search_url: $("#su").value }); await vSettings(); testShop(r.id); } catch (err) { $("#se").textContent = err.message; } };
  view.querySelectorAll("[data-hdel]").forEach((b) => b.onclick = async () => { await api(`hunts/${b.dataset.hdel}/delete`, {}); vSettings(); });
  $("#hf").onsubmit = async (e) => { e.preventDefault(); try { await api("hunts", { query: $("#hq").value, kinds: $("#hk").value }); vSettings(); } catch (err) { toast(err.message); } };
  view.querySelectorAll("[data-feed]").forEach((c) => c.onchange = () => api(`feeds/${c.dataset.feed}/toggle`, {}));
  view.querySelectorAll("[data-fdel]").forEach((b) => b.onclick = async () => { await api(`feeds/${b.dataset.fdel}/delete`, {}); vSettings(); });
  view.querySelectorAll("[data-ftest]").forEach((b) => b.onclick = () => testFeed(+b.dataset.ftest));
  $("#ff").onsubmit = async (e) => { e.preventDefault(); try { await api("feeds", { name: $("#fn").value, url: $("#fu").value }); vSettings(); } catch (err) { $("#fe").textContent = err.message; } };
  $("#tf").onsubmit = async (e) => { e.preventDefault(); try { await api("settings", { hunt_every: num("#he"), feed_every: num("#fev"), watch_every: num("#we2"), gap: num("#gp"), keep_days: num("#kd") }); refreshStatus(); toast("Saved"); } catch (err) { toast(err.message); } };
  $("#hn").onclick = huntNow;
  $("#fn2").onclick = async () => { await api("feeds/now", {}); toast("Reading the feeds"); };
  $("#pf").onsubmit = async (e) => { e.preventDefault(); try { await api("settings", { password: $("#np").value }); toast("Password changed: sign in again"); setTimeout(showLogin, 1200); } catch (err) { toast(err.message); } };
  $("#lo").onclick = async (e) => { e.preventDefault(); await fetch("/api/logout"); showLogin(); };
}

function testList(items) {
  return items.map((p) => `<div class="row">${p.image ? `<img class="thumb" src="${h(p.image)}" alt="" referrerpolicy="no-referrer">` : ""}<div class="grow"><div class="t" style="font-weight:500;white-space:normal">${h(p.title)}</div>
    <div class="m">${rs(p.price)}${p.mrp ? ` · MRP ${rs(p.mrp)}` : ""}${p.pct ? ` · <b style="color:var(--hot)">${p.pct}% off</b>` : ""}</div></div></div>`).join("");
}
async function testShop(id) {
  const name = (S.lastSites || {})[id] || id;
  sheet(`<h3>Testing ${h(name)}</h3><form class="bar" id="tsf"><input type="text" id="tsq" value="earbuds"><button class="btn hot">Test</button></form><div id="tso"><p class="muted">Searching ${h(name)} for “earbuds”…</p></div>`);
  const run = async () => {
    $("#tso").innerHTML = `<p class="muted">Searching ${h(name)}…</p>`;
    try {
      const r = await api(`sites/${id}/test`, { q: $("#tsq").value });
      $("#tso").innerHTML = r.items.length ? `<p class="okmsg">Working: read ${r.items.length} products in ${r.secs}s, ${r.deals} of them deals.</p><div class="testout">${testList(r.items)}</div>`
        : `<p class="err">${h(r.error || "Nothing read.")}</p><p class="small muted">Send a screenshot of this to get the shop fixed.${r.url ? ` Address tried: ${h(r.url)}` : ""}</p>`;
    } catch (e) { $("#tso").innerHTML = `<p class="err">${h(e.message)}</p>`; }
  };
  $("#tsf").onsubmit = (e) => { e.preventDefault(); run(); };
  run();
}
async function testFeed(id) {
  sheet('<h3>Testing the feed</h3><div id="tfo"><p class="muted">Reading…</p></div>');
  try {
    const r = await api(`feeds/${id}/test`, {});
    $("#tfo").innerHTML = r.ok ? `<p class="okmsg">Working: ${r.items.length} posts with a price, ${r.deals} of them deals.</p><div class="testout">${testList(r.items)}</div>` : `<p class="err">${h(r.error)}</p>`;
  } catch (e) { $("#tfo").innerHTML = `<p class="err">${h(e.message)}</p>`; }
}

/* ---------------------------------------------------------------- routing */
async function route() {
  closeSheet();
  const p = (location.hash.replace(/^#\/?/, "") || "").split("/")[0];
  document.querySelectorAll(".tabs a").forEach((a) => a.classList.toggle("on", a.dataset.t === (p || "deals")));
  try {
    if (p === "compare") await vCompare();
    else if (p === "watch") await vWatch();
    else if (p === "alerts") await vAlerts();
    else if (p === "settings") await vSettings();
    else await vDeals();
  } catch (e) { if (e.message !== "signed out") view.innerHTML = `<div class="empty">${h(e.message)}</div>`; }
  window.scrollTo(0, 0);
}
window.addEventListener("hashchange", route);
document.addEventListener("keydown", (e) => { if (e.key === "Escape") closeSheet(); });

async function start() {
  try {
    const me = await (await fetch("/api/me")).json();
    if (!me.logged) return showLogin();
  } catch (e) { view.innerHTML = '<div class="empty">Can\'t reach Sasta. Is the server running?</div>'; return; }
  $("#tabs").hidden = false;
  await refreshStatus();
  try { S.lastSites = Object.fromEntries((await api("sites")).sites.map((x) => [x.id, x.name])); } catch (e) {}
  route();
}
if ("serviceWorker" in navigator) navigator.serviceWorker.register("/sw.js").catch(() => {});
start();
