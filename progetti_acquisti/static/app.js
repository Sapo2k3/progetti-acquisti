"use strict";

const STATUS_LABELS = {
  da_cercare: "Da cercare",
  trovato: "Trovato",
  nel_carrello: "Nel carrello",
  acquistato: "Acquistato",
};
const SETTING_LABELS = {
  weight_rating: "Peso valutazione",
  weight_price: "Peso prezzo",
  weight_availability: "Peso disponibilità",
  prime_bonus: "Bonus Prime (punti)",
  bayes_prior_rating: "Media a priori (★)",
  bayes_min_reviews: "Recensioni del priore (m)",
  unavailable_penalty: "Moltiplicatore se non disponibile",
  max_results: "Candidati per componente (5-10)",
};

const state = { projects: [], currentId: null, view: null, status: null, editingId: null };

// ---------- utilità ----------
const $ = (sel) => document.querySelector(sel);
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) =>
  ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const eur = (x) => x == null ? "—" : x.toLocaleString("it-IT", { style: "currency", currency: "EUR" });
const num = (x) => x == null ? "—" : x.toLocaleString("it-IT");
const scoreClass = (s) => s >= 70 ? "hi" : s >= 50 ? "mid" : "lo";

async function api(path, opts = {}) {
  const res = await fetch(path, {
    headers: { "Content-Type": "application/json" },
    ...opts,
    body: opts.body !== undefined ? JSON.stringify(opts.body) : undefined,
  });
  if (!res.ok) {
    let msg = `Errore ${res.status}`;
    try {
      const data = await res.json();
      msg = typeof data.detail === "string" ? data.detail : (data.detail?.[0]?.msg || msg);
    } catch { /* ignora */ }
    throw new Error(msg);
  }
  return res.json();
}

function toast(msg, isError = false) {
  const t = $("#toast");
  t.textContent = msg;
  t.className = "toast" + (isError ? " err" : "");
  clearTimeout(toast._t);
  toast._t = setTimeout(() => t.classList.add("hidden"), isError ? 6000 : 3000);
}

async function withLoading(text, fn) {
  $("#loading-text").textContent = text;
  $("#loading").classList.remove("hidden");
  try { return await fn(); }
  catch (e) { toast(e.message, true); }
  finally { $("#loading").classList.add("hidden"); }
}

// ---------- caricamento ----------
async function loadStatus() {
  state.status = await api("/api/status");
  const b = $("#provider-badge");
  if (state.status.demo) {
    b.textContent = "Modalità DEMO: dati fittizi (configura .env per Amazon PA-API)";
    b.className = "badge demo";
  } else {
    b.textContent = `Amazon PA-API · ${state.status.marketplace}`;
    b.className = "badge";
  }
}

async function loadProjects() {
  state.projects = await api("/api/projects");
  renderProjectList();
}

async function openProject(id) {
  state.currentId = id;
  location.hash = `p${id}`;
  try {
    state.view = await api(`/api/projects/${id}`);
  } catch (e) {
    state.currentId = null; state.view = null;
    toast(e.message, true);
  }
  renderProjectList();
  renderMain();
}

function setView(view) {
  state.view = view;
  renderMain();
  loadProjects();
}

// ---------- render ----------
function renderProjectList() {
  $("#project-list").innerHTML = state.projects.map((p) => `
    <li data-id="${p.id}" class="${p.id === state.currentId ? "active" : ""}">
      ${esc(p.name)}
      <small>${p.component_count} componenti${p.budget != null ? " · budget " + eur(p.budget) : ""}</small>
    </li>`).join("") || `<li class="hint">Nessun progetto</li>`;
}

function renderMain() {
  const main = $("#main");
  if (!state.view) {
    main.innerHTML = `<div class="empty"><h2>Benvenuto</h2><p>Crea o seleziona un progetto a sinistra.</p></div>`;
    return;
  }
  const { project: p, components, plan, cart } = state.view;
  main.innerHTML = `
    <section class="card project-head">
      <div>
        <h1>${esc(p.name)}</h1>
        ${p.description ? `<p class="desc">${esc(p.description)}</p>` : ""}
        ${p.notes ? `<div class="notes">📝 ${esc(p.notes)}</div>` : ""}
      </div>
      <div class="tools">
        <button id="btn-edit-project">Modifica</button>
        <button id="btn-delete-project" class="danger">Elimina</button>
      </div>
    </section>

    <section class="card">${renderPlanBar(p, plan, cart)}</section>

    <section class="card add-box">
      <label style="display:block">
        <strong>Aggiungi componenti</strong> <span class="hint">(uno per riga)</span>
        <textarea id="new-components" rows="3" placeholder="saldatore a stagno&#10;3 viti M4 da 20 mm&#10;kit Arduino Uno"></textarea>
      </label>
      <div style="display:flex; flex-direction:column; gap:6px">
        <button id="btn-add-components" class="primary">Aggiungi e cerca</button>
        <button id="btn-search-all" ${components.length ? "" : "disabled"}>Cerca mancanti</button>
      </div>
      <p class="hint">La quantità si indica all'inizio ("3 viti…") o alla fine ("… x3"). I risultati restano in cache per ${state.status?.cache_hours ?? 24} h.</p>
    </section>

    <section id="components">${components.map((c) => renderComponent(c, plan)).join("") ||
      `<p class="hint">Nessun componente: aggiungine qualcuno qui sopra.</p>`}</section>

    ${renderCart(components, cart)}
  `;
}

function renderPlanBar(p, plan, cart) {
  const diff = plan.difference;
  const msgs = [...plan.messages];
  const okMsg = (m) => m.startsWith("Il budget è sufficiente");
  return `
    <div class="planbar">
      <div class="segmented" role="group" aria-label="Modalità di selezione">
        <button data-mode="best" class="${p.mode === "best" ? "on" : ""}">Migliore qualità/prezzo</button>
        <button data-mode="budget" class="${p.mode === "budget" ? "on" : ""}">Budget</button>
      </div>
      <div class="budget-input">
        <label for="budget-inline">Budget</label>
        <input id="budget-inline" type="number" min="0" step="0.01" value="${p.budget ?? ""}" placeholder="nessuno">
        <span>€</span>
      </div>
      <div class="totals">
        <div class="metric"><small>Totale stimato</small><strong>${eur(plan.total)}</strong></div>
        <div class="metric"><small>Budget</small><strong>${eur(plan.budget)}</strong></div>
        <div class="metric"><small>Differenza</small>
          <strong class="${diff == null ? "" : diff >= 0 ? "pos" : "neg"}">${diff == null ? "—" : (diff >= 0 ? "+" : "") + eur(diff)}</strong></div>
        <div class="metric"><small>Articoli</small><strong>${cart.count}</strong></div>
      </div>
    </div>
    ${msgs.length ? `<ul class="messages">${msgs.map((m) => `<li class="${okMsg(m) ? "ok" : ""}">${esc(m)}</li>`).join("")}</ul>` : ""}
  `;
}

function badges(c) {
  const out = [];
  if (c.is_prime) out.push(`<span class="badge prime">Prime</span>`);
  if (c.available === false) out.push(`<span class="badge bad">Non disponibile</span>`);
  else if (c.availability_text) out.push(`<span class="hint">${esc(c.availability_text)}</span>`);
  if (c.is_demo) out.push(`<span class="badge demo">DEMO</span>`);
  return out.join(" ");
}

function renderComponent(c, plan) {
  const chosen = c.candidates.find((x) => x.id === c.selected_candidate_id);
  const excludedByBudget = plan.excluded_for_budget.includes(c.query) && !c.excluded;
  const statusOpts = Object.entries(STATUS_LABELS).map(([k, v]) =>
    `<option value="${k}" ${k === c.status ? "selected" : ""}>${v}</option>`).join("");

  let body;
  if (chosen) {
    body = `
      <div class="chosen">
        ${chosen.image_url ? `<img class="thumb" src="${esc(chosen.image_url)}" alt="">` : `<div class="thumb">${c.quantity}×</div>`}
        <div>
          <div class="title"><a href="${esc(chosen.url)}" target="_blank" rel="noopener">${esc(chosen.title)}</a></div>
          <div class="why"><span class="score ${scoreClass(chosen.score)}">${num(chosen.score)}</span> ${esc(chosen.explanation)}</div>
          <div class="meta">${badges(chosen)} ${chosen.asin && !chosen.is_demo ? `<span class="hint">ASIN ${esc(chosen.asin)}</span>` : ""}
            ${c.locked_candidate_id ? `<span class="badge">Scelto a mano</span> <button class="small" data-act="unlock" data-id="${c.id}">Torna ad automatico</button>` : ""}</div>
        </div>
        <div class="price-col">
          <strong>${eur(c.line_total)}</strong>
          <small>${c.quantity} × ${eur(chosen.price)}</small>
        </div>
      </div>`;
  } else if (c.excluded) {
    body = `<div class="none">Escluso dalla lista.</div>`;
  } else if (excludedByBudget) {
    body = `<div class="none">⚠️ Escluso dall'ottimizzazione: non rientra nel budget.</div>`;
  } else if (c.status === "acquistato") {
    body = `<div class="none">Già acquistato.</div>`;
  } else if (c.searched_at && !c.candidates.length) {
    body = `<div class="none">Nessun risultato: prova a riformulare la ricerca.</div>`;
  } else if (!c.candidates.length) {
    body = `<div class="none">Non ancora cercato.</div>`;
  } else {
    body = `<div class="none">Nessun candidato con prezzo disponibile.</div>`;
  }

  const alts = c.candidates.length ? `
    <details class="alts">
      <summary>Mostra tutti i candidati (${c.candidates.length})</summary>
      <table class="cands">
        <thead><tr><th>Score</th><th>Prodotto</th><th>Valutazione</th><th class="num">Prezzo</th><th>Consegna</th><th></th></tr></thead>
        <tbody>${c.candidates.map((x) => `
          <tr class="${x.id === c.selected_candidate_id ? "sel" : ""}">
            <td><span class="score ${scoreClass(x.score)}">${num(x.score)}</span></td>
            <td><a href="${esc(x.url)}" target="_blank" rel="noopener">${esc(x.title)}</a>
              <div class="why">${esc(x.explanation)}</div></td>
            <td>${x.rating != null ? num(x.rating) + "★" : "—"}<div class="hint">${num(x.review_count ?? 0)} rec.</div></td>
            <td class="num">${eur(x.price)}</td>
            <td>${badges(x)}</td>
            <td>${x.id === c.selected_candidate_id ? "✓ scelto"
              : `<button class="small" data-act="pick" data-id="${c.id}" data-cand="${x.id}" ${x.price ? "" : "disabled"}>Scegli</button>`}</td>
          </tr>`).join("")}
        </tbody>
      </table>
    </details>` : "";

  return `
    <article class="comp ${c.excluded ? "excluded" : ""}" data-comp="${c.id}">
      <div class="comp-head">
        <span class="q" title="Clic per modificare la ricerca" data-act="rename" data-id="${c.id}">${esc(c.query)}</span>
        <label class="inline">Q.tà <input class="qty" type="number" min="1" value="${c.quantity}" data-act="qty" data-id="${c.id}"></label>
        <select class="status status-${c.status}" data-act="status" data-id="${c.id}">${statusOpts}</select>
        <label class="inline"><input type="checkbox" data-act="exclude" data-id="${c.id}" ${c.excluded ? "checked" : ""}> Escludi</label>
        <button class="small" data-act="research" data-id="${c.id}">Ricerca</button>
        <button class="small danger" data-act="delete" data-id="${c.id}">Elimina</button>
      </div>
      ${c.last_error ? `<div class="comp-error">⚠️ ${esc(c.last_error)}</div>` : ""}
      ${body}
      ${alts}
    </article>`;
}

function renderCart(components, cart) {
  const rows = components.filter((c) => c.selected_candidate_id && !c.excluded && c.status !== "acquistato");
  if (!rows.length) return "";
  const hasDemo = rows.some((c) => c.candidates.find((x) => x.id === c.selected_candidate_id)?.is_demo);
  return `
    <section class="card">
      <h2 style="margin-top:0">Carrello</h2>
      <ul class="cart-list">${rows.map((c) => {
        const x = c.candidates.find((k) => k.id === c.selected_candidate_id);
        return `<li><span class="t">${esc(x.title)}</span><span>${c.quantity} × ${eur(x.price)}</span>
          <strong>${eur(c.line_total)}</strong>
          <a href="${esc(c.cart_url)}" target="_blank" rel="noopener">${x.is_demo ? "Cerca su Amazon" : "Aggiungi singolo"}</a></li>`;
      }).join("")}</ul>
      <div class="cart-actions">
        <strong>Totale: ${eur(cart.total)}</strong>
        <button id="btn-cart" class="primary" ${hasDemo && rows.every((c) => c.candidates.find((x) => x.id === c.selected_candidate_id)?.is_demo) ? "disabled" : ""}>Aggiungi al carrello Amazon</button>
        <span class="hint">L'app si ferma al carrello: l'acquisto finale è sempre manuale su Amazon.</span>
      </div>
      ${hasDemo ? `<p class="hint">I prodotti DEMO sono fittizi e non possono essere aggiunti al carrello: usa i link "Cerca su Amazon".</p>` : ""}
      <div id="cart-links" class="cart-links"></div>
    </section>`;
}

// ---------- azioni ----------
function openProjectDialog(project) {
  state.editingId = project ? project.id : null;
  const f = $("#form-project");
  $("#dlg-project-title").textContent = project ? "Modifica progetto" : "Nuovo progetto";
  f.name.value = project?.name ?? "";
  f.description.value = project?.description ?? "";
  f.budget.value = project?.budget ?? "";
  f.notes.value = project?.notes ?? "";
  $("#dlg-project").showModal();
}

$("#dlg-project").addEventListener("close", async () => {
  if ($("#dlg-project").returnValue !== "ok") return;
  const f = $("#form-project");
  const budget = f.budget.value === "" ? null : Number(f.budget.value);
  const body = { name: f.name.value.trim(), description: f.description.value, notes: f.notes.value, budget };
  try {
    if (state.editingId) {
      if (budget === null) body.clear_budget = true;
      setView(await api(`/api/projects/${state.editingId}`, { method: "PUT", body }));
      toast("Progetto aggiornato");
    } else {
      const p = await api("/api/projects", { method: "POST", body });
      await loadProjects();
      await openProject(p.id);
      toast("Progetto creato");
    }
  } catch (e) { toast(e.message, true); }
});

$("#btn-new-project").addEventListener("click", () => openProjectDialog(null));
$("#project-list").addEventListener("click", (e) => {
  const li = e.target.closest("li[data-id]");
  if (li) openProject(Number(li.dataset.id));
});

const pid = () => state.view.project.id;

async function handleClick(e) {
  const t = e.target.closest("button, [data-act='rename']");
  if (!t || !state.view) return;

  if (t.id === "btn-edit-project") return openProjectDialog(state.view.project);
  if (t.id === "btn-delete-project") {
    if (!confirm(`Eliminare il progetto "${state.view.project.name}" e tutti i suoi componenti?`)) return;
    await api(`/api/projects/${pid()}`, { method: "DELETE" });
    state.view = null; state.currentId = null; location.hash = "";
    await loadProjects(); renderMain(); toast("Progetto eliminato");
    return;
  }
  if (t.dataset.mode) {
    return setView(await api(`/api/projects/${pid()}`, { method: "PUT", body: { mode: t.dataset.mode } }));
  }
  if (t.id === "btn-add-components") {
    const text = $("#new-components").value.trim();
    if (!text) return toast("Scrivi almeno un componente", true);
    const v = await withLoading("Ricerca su Amazon in corso…", () =>
      api(`/api/projects/${pid()}/components`, { method: "POST", body: { text } }));
    if (v) setView(v);
    return;
  }
  if (t.id === "btn-search-all") {
    const v = await withLoading("Ricerca dei componenti mancanti…", () =>
      api(`/api/projects/${pid()}/search`, { method: "POST" }));
    if (v) setView(v);
    return;
  }
  if (t.id === "btn-cart") return addToCart();

  const id = Number(t.dataset.id);
  switch (t.dataset.act) {
    case "research": {
      const v = await withLoading("Nuova ricerca (ignora la cache)…", () =>
        api(`/api/components/${id}/search?force=true`, { method: "POST" }));
      if (v) setView(v);
      break;
    }
    case "delete":
      if (confirm("Eliminare questo componente?"))
        setView(await api(`/api/components/${id}`, { method: "DELETE" }));
      break;
    case "pick":
      setView(await api(`/api/components/${id}/select`, { method: "POST", body: { candidate_id: Number(t.dataset.cand) } }));
      toast("Candidato sostituito");
      break;
    case "unlock":
      setView(await api(`/api/components/${id}/select`, { method: "POST", body: { candidate_id: null } }));
      break;
    case "rename": {
      const comp = state.view.components.find((c) => c.id === id);
      const q = prompt("Nuovo testo di ricerca:", comp.query);
      if (q && q.trim() && q.trim() !== comp.query) {
        const v = await withLoading("Ricerca in corso…", () =>
          api(`/api/components/${id}`, { method: "PUT", body: { query: q.trim() } }));
        if (v) setView(v);
      }
      break;
    }
  }
}
$("#main").addEventListener("click", (e) => handleClick(e).catch((err) => toast(err.message, true)));

$("#main").addEventListener("change", async (e) => {
  const t = e.target;
  if (!state.view) return;
  try {
    if (t.id === "budget-inline") {
      const body = t.value === "" ? { clear_budget: true } : { budget: Number(t.value) };
      return setView(await api(`/api/projects/${pid()}`, { method: "PUT", body }));
    }
    const id = Number(t.dataset.id);
    if (t.dataset.act === "qty" && Number(t.value) >= 1)
      setView(await api(`/api/components/${id}`, { method: "PUT", body: { quantity: Number(t.value) } }));
    if (t.dataset.act === "status")
      setView(await api(`/api/components/${id}`, { method: "PUT", body: { status: t.value } }));
    if (t.dataset.act === "exclude")
      setView(await api(`/api/components/${id}`, { method: "PUT", body: { excluded: t.checked } }));
  } catch (err) { toast(err.message, true); }
});

async function addToCart() {
  const res = await withLoading("Preparazione del carrello…", () =>
    api(`/api/projects/${pid()}/cart`, { method: "POST" }));
  if (!res) return;
  setView(res.view);
  const { urls, summary } = res.cart;
  const box = $("#cart-links");
  if (!urls.length) {
    toast("Nessun articolo reale da aggiungere (solo prodotti DEMO).", true);
    return;
  }
  // Il primo link si apre subito; gli altri sono cliccabili (i browser bloccano più popup).
  window.open(urls[0], "_blank", "noopener");
  if (box) {
    box.innerHTML = `<p>Su Amazon conferma l'aggiunta al carrello (${summary.pieces} pezzi, ${eur(summary.total)}).</p>` +
      (urls.length > 1 ? urls.map((u, i) => `<a href="${esc(u)}" target="_blank" rel="noopener">Apri blocco ${i + 1} di ${urls.length}</a>`).join(" · ") : "");
  }
  toast("Carrello Amazon aperto in una nuova scheda");
}

// ---------- impostazioni ----------
async function openSettings() {
  const { values } = await api("/api/settings");
  $("#settings-fields").innerHTML = Object.entries(SETTING_LABELS).map(([k, label]) => `
    <label>${label}<input name="${k}" type="number" step="0.01" min="0" value="${values[k]}"></label>`).join("");
  $("#dlg-settings").showModal();
}

$("#btn-settings").addEventListener("click", () => openSettings().catch((e) => toast(e.message, true)));
$("#dlg-settings").addEventListener("close", async () => {
  if ($("#dlg-settings").returnValue !== "ok") return;
  const body = {};
  for (const input of $("#settings-fields").querySelectorAll("input")) body[input.name] = Number(input.value);
  try {
    await api("/api/settings", { method: "PUT", body });
    toast("Impostazioni salvate, score ricalcolati");
    if (state.currentId) openProject(state.currentId);
  } catch (e) { toast(e.message, true); }
});
$("#btn-reset-settings").addEventListener("click", async () => {
  const { defaults } = await api("/api/settings");
  for (const input of $("#settings-fields").querySelectorAll("input")) input.value = defaults[input.name];
});
$("#btn-clear-cache").addEventListener("click", async () => {
  const r = await api("/api/cache/clear", { method: "POST" });
  toast(`Cache svuotata (${r.removed} ricerche)`);
});

// ---------- avvio ----------
(async function init() {
  try {
    await loadStatus();
    await loadProjects();
    const m = location.hash.match(/^#p(\d+)$/);
    if (m) await openProject(Number(m[1]));
  } catch (e) { toast("Impossibile contattare il server: " + e.message, true); }
})();
