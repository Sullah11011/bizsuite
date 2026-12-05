// BizSuite web dashboard — plain JavaScript, no build step.
"use strict";

const state = { token: null, orgs: [], org: null, me: null };
try { state.token = localStorage.getItem("bizsuite_token"); } catch (_) { /* storage unavailable */ }

const $ = (sel, root = document) => root.querySelector(sel);
const esc = (v) => String(v ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const money = (cents) => `${state.org?.currency || ""} ${(cents / 100).toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
const toCents = (v) => Math.round(parseFloat(v || "0") * 100);
const fmtDT = (iso) => new Date(iso).toLocaleString(undefined, { dateStyle: "medium", timeStyle: "short" });
const badge = (s) => `<span class="badge ${esc(s)}">${esc(s.replace("_", " "))}</span>`;

function toast(msg, bad = false) {
  const t = $("#toast");
  t.textContent = msg;
  t.className = "toast" + (bad ? " bad" : "");
  clearTimeout(toast._t);
  toast._t = setTimeout(() => t.classList.add("hidden"), 3500);
}

async function api(path, { method = "GET", body, raw = false } = {}) {
  const res = await fetch(path, {
    method,
    headers: { "Content-Type": "application/json", ...(state.token ? { Authorization: `Bearer ${state.token}` } : {}) },
    body: body ? JSON.stringify(body) : undefined,
  });
  if (res.status === 401 && state.token) { logout(); throw new Error("Please sign in again"); }
  if (!res.ok) {
    let detail = res.statusText;
    try {
      const j = await res.json();
      detail = Array.isArray(j.detail) ? j.detail.map((d) => `${d.loc?.slice(-1)[0]}: ${d.msg}`).join("; ") : j.detail;
    } catch (_) { /* not json */ }
    throw new Error(detail);
  }
  if (raw) return res.text();
  return res.status === 204 ? null : res.json();
}
const orgApi = (path, opts) => api(`/api/orgs/${state.org.id}${path}`, opts);

function formData(form) {
  const data = Object.fromEntries(new FormData(form).entries());
  for (const [k, v] of Object.entries(data)) if (v === "") delete data[k];
  return data;
}

/* ---------------- auth ---------------- */
function setToken(token) {
  state.token = token;
  try { token ? localStorage.setItem("bizsuite_token", token) : localStorage.removeItem("bizsuite_token"); } catch (_) {}
}
function logout() { setToken(null); location.hash = ""; boot(); }

document.querySelectorAll("[data-auth-tab]").forEach((b) => b.addEventListener("click", () => {
  document.querySelectorAll("[data-auth-tab]").forEach((x) => x.classList.toggle("active", x === b));
  $("#login-form").classList.toggle("hidden", b.dataset.authTab !== "login");
  $("#signup-form").classList.toggle("hidden", b.dataset.authTab !== "signup");
  $("#auth-error").textContent = "";
}));

for (const [id, path] of [["#login-form", "/api/auth/login"], ["#signup-form", "/api/auth/signup"]]) {
  $(id).addEventListener("submit", async (e) => {
    e.preventDefault();
    try {
      const { access_token } = await api(path, { method: "POST", body: formData(e.target) });
      setToken(access_token);
      boot();
    } catch (err) { $("#auth-error").textContent = err.message; }
  });
}
$("#logout").addEventListener("click", logout);

/* ---------------- shell ---------------- */
async function boot() {
  if (!state.token) {
    $("#auth").classList.remove("hidden");
    $("#app").classList.add("hidden");
    return;
  }
  try {
    [state.me, state.orgs] = await Promise.all([api("/api/auth/me"), api("/api/orgs")]);
  } catch (_) { return; }
  let saved = null;
  try { saved = Number(localStorage.getItem("bizsuite_org")); } catch (_) {}
  state.org = state.orgs.find((o) => o.id === saved) || state.orgs[0];
  $("#auth").classList.add("hidden");
  $("#app").classList.remove("hidden");
  $("#me-name").textContent = state.me.name;
  const sw = $("#org-switch");
  sw.innerHTML = state.orgs.map((o) => `<option value="${o.id}">${esc(o.name)}</option>`).join("") +
    `<option value="new">+ New workspace…</option>`;
  sw.value = state.org?.id;
  route();
}

$("#org-switch").addEventListener("change", async (e) => {
  if (e.target.value === "new") {
    const name = prompt("Name of the new business workspace");
    if (name) {
      const org = await api("/api/orgs", { method: "POST", body: { name, currency: state.org?.currency || "USD" } });
      try { localStorage.setItem("bizsuite_org", org.id); } catch (_) {}
    }
    return boot();
  }
  try { localStorage.setItem("bizsuite_org", e.target.value); } catch (_) {}
  state.org = state.orgs.find((o) => o.id === Number(e.target.value));
  route();
});

const views = {};
window.addEventListener("hashchange", route);
async function route() {
  if (!state.org) return;
  const name = (location.hash.slice(1) || "dashboard").split("/")[0];
  document.querySelectorAll(".sidebar nav a").forEach((a) => a.classList.toggle("active", a.getAttribute("href") === `#${name}`));
  const view = $("#view");
  view.innerHTML = `<p class="muted">Loading…</p>`;
  try { await (views[name] || views.dashboard)(view); } catch (err) { view.innerHTML = `<p class="error">${esc(err.message)}</p>`; }
}

function dialog(html, onSubmit) {
  const d = document.createElement("dialog");
  d.innerHTML = `<form method="dialog">${html}<div class="row" style="margin-top:8px">
    <button type="button" class="ghost" data-close>Cancel</button><button class="primary" type="submit">Save</button></div>
    <p class="error"></p></form>`;
  document.body.appendChild(d);
  d.querySelector("[data-close]").onclick = () => d.close();
  d.addEventListener("close", () => d.remove());
  d.querySelector("form").addEventListener("submit", async (e) => {
    e.preventDefault();
    try { await onSubmit(e.target); d.close(); route(); }
    catch (err) { d.querySelector(".error").textContent = err.message; }
  });
  d.showModal();
  return d;
}

/* ---------------- dashboard ---------------- */
views.dashboard = async (el) => {
  const d = await orgApi("/dashboard");
  const max = Math.max(1, ...d.revenue_by_month.map((m) => m.revenue_cents));
  el.innerHTML = `
    <div class="head"><h2>${esc(state.org.name)}</h2><span class="muted">${esc(state.org.industry)} · ${esc(state.org.plan)} plan</span></div>
    <div class="cards">
      <div class="card"><div class="k">Revenue this month</div><div class="v">${money(d.revenue_this_month_cents)}</div></div>
      <div class="card"><div class="k">Outstanding</div><div class="v">${money(d.outstanding_cents)}</div></div>
      <div class="card"><div class="k">Overdue (${d.overdue_invoices})</div><div class="v" style="color:var(--bad)">${money(d.overdue_cents)}</div></div>
      <div class="card"><div class="k">Customers</div><div class="v">${d.customers}</div><div class="muted">+${d.new_customers_this_month} this month</div></div>
    </div>
    <div class="row">
      <div class="panel"><h3>Revenue by month</h3><div class="bars">
        ${d.revenue_by_month.map((m) => `<div class="bar" title="${money(m.revenue_cents)}">
          <div style="height:${(m.revenue_cents / max) * 100}%"></div>${esc(m.month.slice(5))}</div>`).join("")}
      </div></div>
      <div class="panel"><h3>Upcoming appointments</h3>
        ${d.upcoming_appointments.length ? `<table>${d.upcoming_appointments.map((a) =>
          `<tr><td>${fmtDT(a.starts_at)}</td><td>${esc(a.title)}</td><td class="muted">${esc(a.customer || "")}</td></tr>`).join("")}</table>`
          : `<p class="muted">Nothing booked. <a href="#appointments">Add an appointment</a></p>`}
      </div>
    </div>`;
};

/* ---------------- customers ---------------- */
const customerFields = (c = {}) => `
  <h3>${c.id ? "Edit" : "New"} customer</h3>
  <label>Name<input name="name" required value="${esc(c.name)}"></label>
  <div class="row"><label>Email<input name="email" value="${esc(c.email)}"></label><label>Phone<input name="phone" value="${esc(c.phone)}"></label></div>
  <label>Company<input name="company" value="${esc(c.company)}"></label>
  <label>Address<textarea name="address">${esc(c.address)}</textarea></label>
  <label>Notes<textarea name="notes">${esc(c.notes)}</textarea></label>`;

views.customers = async (el) => {
  const q = new URLSearchParams(location.hash.split("?")[1] || "").get("q") || "";
  const rows = await orgApi(`/customers?q=${encodeURIComponent(q)}`);
  el.innerHTML = `
    <div class="head"><h2>Customers</h2>
      <div class="row"><input id="cq" placeholder="Search name, email, phone…" value="${esc(q)}"><button class="primary" id="add">+ Customer</button></div></div>
    <div class="panel"><table><tr><th>Name</th><th>Company</th><th>Email</th><th>Phone</th><th></th></tr>
      ${rows.map((c) => `<tr><td>${esc(c.name)}</td><td>${esc(c.company)}</td><td>${esc(c.email)}</td><td>${esc(c.phone)}</td>
        <td class="r"><button class="link" data-edit="${c.id}">Edit</button></td></tr>`).join("") || `<tr><td colspan=5 class="muted">No customers yet.</td></tr>`}
    </table></div>`;
  $("#cq").addEventListener("change", (e) => { location.hash = `customers?q=${encodeURIComponent(e.target.value)}`; });
  $("#add").onclick = () => dialog(customerFields(), (f) => orgApi("/customers", { method: "POST", body: formData(f) }).then(() => toast("Customer added")));
  el.querySelectorAll("[data-edit]").forEach((b) => b.onclick = () => {
    const c = rows.find((r) => r.id === Number(b.dataset.edit));
    dialog(customerFields(c), (f) => orgApi(`/customers/${c.id}`, { method: "PUT", body: { ...c, ...formData(f) } }).then(() => toast("Saved")));
  });
};

/* ---------------- catalog ---------------- */
views.catalog = async (el) => {
  const rows = await orgApi("/items");
  el.innerHTML = `
    <div class="head"><h2>Products &amp; services</h2><button class="primary" id="add">+ Item</button></div>
    <div class="panel"><table><tr><th>Name</th><th>Type</th><th>SKU</th><th class="r">Price</th><th class="r">Stock</th><th></th></tr>
      ${rows.map((i) => `<tr><td>${esc(i.name)}</td><td>${esc(i.kind)}</td><td>${esc(i.sku)}</td><td class="r">${money(i.price_cents)}</td>
        <td class="r">${i.stock ?? "—"}</td><td class="r"><button class="link danger" data-archive="${i.id}">Archive</button></td></tr>`).join("")
        || `<tr><td colspan=6 class="muted">Add what you sell — products or services.</td></tr>`}
    </table></div>`;
  $("#add").onclick = () => dialog(`
    <h3>New item</h3><label>Name<input name="name" required></label>
    <div class="row"><label>Type<select name="kind"><option value="service">Service</option><option value="product">Product</option></select></label>
      <label>Price<input name="price" type="number" step="0.01" min="0" required></label></div>
    <div class="row"><label>SKU<input name="sku"></label><label>Stock (products, optional)<input name="stock" type="number" min="0"></label></div>
    <label>Description<textarea name="description"></textarea></label>`, (f) => {
      const d = formData(f);
      return orgApi("/items", { method: "POST", body: { name: d.name, kind: d.kind, sku: d.sku || "", description: d.description || "",
        price_cents: toCents(d.price), stock: d.stock === undefined ? null : Number(d.stock) } }).then(() => toast("Item added"));
    });
  el.querySelectorAll("[data-archive]").forEach((b) => b.onclick = async () => {
    await orgApi(`/items/${b.dataset.archive}`, { method: "DELETE" }); toast("Archived"); route();
  });
};

/* ---------------- invoices ---------------- */
views.invoices = async (el) => {
  const [rows, customers, items] = await Promise.all([orgApi("/invoices"), orgApi("/customers?limit=500"), orgApi("/items")]);
  el.innerHTML = `
    <div class="head"><h2>Invoices</h2><button class="primary" id="add">+ Invoice</button></div>
    <div class="panel"><table><tr><th>Number</th><th>Customer</th><th>Due</th><th>Status</th><th class="r">Total</th><th class="r">Balance</th><th></th></tr>
      ${rows.map((i) => `<tr><td>${esc(i.number)}</td><td>${esc(i.customer_name)}</td><td>${esc(i.due_date)}</td><td>${badge(i.status)}</td>
        <td class="r">${money(i.total_cents)}</td><td class="r">${money(i.balance_cents)}</td>
        <td class="r">
          ${i.status === "draft" ? `<button class="link" data-send="${i.id}">Mark sent</button> · ` : ""}
          ${["draft", "sent", "overdue"].includes(i.status) ? `<button class="link" data-pay="${i.id}">Record payment</button> · ` : ""}
          <button class="link" data-print="${i.id}">Print</button></td></tr>`).join("")
        || `<tr><td colspan=7 class="muted">No invoices yet.</td></tr>`}
    </table></div>`;

  $("#add").onclick = () => {
    if (!customers.length) return toast("Add a customer first", true);
    const itemOpts = `<option value="">Custom line…</option>` + items.map((i) => `<option value="${i.id}">${esc(i.name)} — ${money(i.price_cents)}</option>`).join("");
    const lineHtml = () => `<div class="row line"><label>Item<select name="item">${itemOpts}</select></label>
      <label>Description<input name="desc"></label><label>Qty<input name="qty" type="number" min="1" value="1"></label>
      <label>Unit price<input name="price" type="number" step="0.01" min="0" placeholder="from item"></label></div>`;
    const d = dialog(`<h3>New invoice</h3>
      <div class="row"><label>Customer<select name="customer_id">${customers.map((c) => `<option value="${c.id}">${esc(c.name)}</option>`).join("")}</select></label>
      <label>Due in (days)<input name="due_in_days" type="number" min="0" value="14"></label>
      <label>Tax %<input name="tax_rate" type="number" step="0.01" min="0" value="${state.org.tax_rate}"></label></div>
      <div class="lines">${lineHtml()}</div><button type="button" class="ghost" id="addline">+ Line</button>
      <label>Notes<textarea name="notes" placeholder="Payment details, thank-you note…"></textarea></label>`,
    (f) => {
      const lines = [...f.querySelectorAll(".line")].map((l) => {
        const item = l.querySelector("[name=item]").value, price = l.querySelector("[name=price]").value;
        return { item_id: item ? Number(item) : null, description: l.querySelector("[name=desc]").value,
          quantity: Number(l.querySelector("[name=qty]").value || 1), unit_price_cents: price === "" ? null : toCents(price) };
      });
      const v = formData(f);
      return orgApi("/invoices", { method: "POST", body: { customer_id: Number(v.customer_id), due_in_days: Number(v.due_in_days || 14),
        tax_rate: v.tax_rate === undefined ? null : Number(v.tax_rate), notes: v.notes || "", lines } }).then((inv) => toast(`Created ${inv.number}`));
    });
    d.querySelector("#addline").onclick = () => d.querySelector(".lines").insertAdjacentHTML("beforeend", lineHtml());
  };
  el.querySelectorAll("[data-send]").forEach((b) => b.onclick = async () => {
    await orgApi(`/invoices/${b.dataset.send}/send`, { method: "POST" }); toast("Marked as sent"); route();
  });
  el.querySelectorAll("[data-pay]").forEach((b) => b.onclick = () => {
    const inv = rows.find((r) => r.id === Number(b.dataset.pay));
    dialog(`<h3>Payment for ${esc(inv.number)}</h3><p class="muted">Balance due: ${money(inv.balance_cents)}</p>
      <div class="row"><label>Amount<input name="amount" type="number" step="0.01" min="0.01" value="${(inv.balance_cents / 100).toFixed(2)}" required></label>
      <label>Method<select name="method"><option>cash</option><option>bank transfer</option><option>card</option><option>mobile wallet</option><option>cheque</option></select></label></div>
      <label>Reference<input name="reference"></label>`,
    (f) => { const v = formData(f); return orgApi(`/invoices/${inv.id}/payments`, { method: "POST",
      body: { amount_cents: toCents(v.amount), method: v.method, reference: v.reference || "" } }).then(() => toast("Payment recorded")); });
  });
  el.querySelectorAll("[data-print]").forEach((b) => b.onclick = async () => {
    const html = await orgApi(`/invoices/${b.dataset.print}/print`, { raw: true });
    const url = URL.createObjectURL(new Blob([html], { type: "text/html" }));
    window.open(url, "_blank");
  });
};

/* ---------------- appointments ---------------- */
views.appointments = async (el) => {
  const start = new Date(); start.setHours(0, 0, 0, 0);
  const [rows, customers, members] = await Promise.all([
    orgApi(`/appointments?start=${encodeURIComponent(start.toISOString().slice(0, 19))}`), orgApi("/customers?limit=500"), orgApi("/members")]);
  const cName = (id) => customers.find((c) => c.id === id)?.name || "";
  const mName = (id) => members.find((m) => m.user_id === id)?.name || "";
  el.innerHTML = `
    <div class="head"><h2>Appointments</h2><button class="primary" id="add">+ Appointment</button></div>
    <div class="panel"><table><tr><th>When</th><th>What</th><th>Customer</th><th>Staff</th><th>Status</th><th></th></tr>
      ${rows.map((a) => `<tr><td>${fmtDT(a.starts_at)}</td><td>${esc(a.title)}</td><td>${esc(cName(a.customer_id))}</td><td>${esc(mName(a.staff_user_id))}</td>
        <td>${badge(a.status)}</td><td class="r">${a.status === "scheduled" ? `<button class="link" data-st="${a.id}:completed">Done</button> ·
        <button class="link" data-st="${a.id}:no_show">No-show</button> · <button class="link danger" data-st="${a.id}:cancelled">Cancel</button>` : ""}</td></tr>`).join("")
        || `<tr><td colspan=6 class="muted">No upcoming appointments.</td></tr>`}
    </table></div>`;
  $("#add").onclick = () => dialog(`<h3>New appointment</h3>
    <label>Title<input name="title" required placeholder="Consultation, haircut, site visit…"></label>
    <div class="row"><label>Starts<input name="starts_at" type="datetime-local" required></label><label>Duration (min)<input name="minutes" type="number" min="5" value="30"></label></div>
    <div class="row"><label>Customer<select name="customer_id"><option value="">—</option>${customers.map((c) => `<option value="${c.id}">${esc(c.name)}</option>`).join("")}</select></label>
    <label>Staff<select name="staff_user_id"><option value="">—</option>${members.map((m) => `<option value="${m.user_id}">${esc(m.name)}</option>`).join("")}</select></label></div>
    <label>Notes<textarea name="notes"></textarea></label>`, (f) => {
      const v = formData(f);
      const s = new Date(v.starts_at), e = new Date(s.getTime() + Number(v.minutes || 30) * 60000);
      const local = (d) => new Date(d.getTime() - d.getTimezoneOffset() * 60000).toISOString().slice(0, 19);
      return orgApi("/appointments", { method: "POST", body: { title: v.title, starts_at: local(s), ends_at: local(e), notes: v.notes || "",
        customer_id: v.customer_id ? Number(v.customer_id) : null, staff_user_id: v.staff_user_id ? Number(v.staff_user_id) : null } }).then(() => toast("Booked"));
    });
  el.querySelectorAll("[data-st]").forEach((b) => b.onclick = async () => {
    const [id, status] = b.dataset.st.split(":");
    await orgApi(`/appointments/${id}/status`, { method: "POST", body: { status } }); route();
  });
};

/* ---------------- team ---------------- */
views.team = async (el) => {
  const [members, activity] = await Promise.all([orgApi("/members"), orgApi("/activity?limit=20")]);
  el.innerHTML = `
    <div class="head"><h2>Team</h2>${state.org.role !== "member" ? `<button class="primary" id="add">+ Add member</button>` : ""}</div>
    <div class="panel"><table><tr><th>Name</th><th>Email</th><th>Role</th><th></th></tr>
      ${members.map((m) => `<tr><td>${esc(m.name)}</td><td>${esc(m.email)}</td><td>${badge(m.role)}</td>
        <td class="r">${m.user_id !== state.me.id && state.org.role !== "member" ? `<button class="link danger" data-rm="${m.user_id}">Remove</button>` : ""}</td></tr>`).join("")}
    </table></div>
    <div class="panel"><h3>Recent activity</h3><table>${activity.map((a) =>
      `<tr><td class="muted">${fmtDT(a.at + "Z")}</td><td>${esc(a.who || "")}</td><td>${esc(a.action)}</td></tr>`).join("")}</table></div>`;
  $("#add")?.addEventListener("click", () => dialog(`<h3>Add a team member</h3>
    <p class="muted">They need a BizSuite account first (they can sign up with their email).</p>
    <label>Email<input name="email" type="email" required></label>
    <label>Role<select name="role"><option value="member">Member</option><option value="admin">Admin</option><option value="owner">Owner</option></select></label>`,
    (f) => orgApi("/members", { method: "POST", body: formData(f) }).then(() => toast("Member added"))));
  el.querySelectorAll("[data-rm]").forEach((b) => b.onclick = async () => {
    await orgApi(`/members/${b.dataset.rm}`, { method: "DELETE" }); toast("Removed"); route();
  });
};

/* ---------------- settings & plan ---------------- */
views.settings = async (el) => {
  const p = await orgApi("/plan");
  const o = state.org;
  const lim = (v) => (v === null ? "Unlimited" : v);
  el.innerHTML = `
    <div class="head"><h2>Settings &amp; plan</h2></div>
    <form class="panel" id="settings">
      <div class="row"><label>Business name<input name="name" value="${esc(o.name)}"></label><label>Industry<input name="industry" value="${esc(o.industry)}"></label></div>
      <div class="row"><label>Currency<input name="currency" maxlength="3" value="${esc(o.currency)}"></label>
        <label>Default tax %<input name="tax_rate" type="number" step="0.01" min="0" value="${o.tax_rate}"></label>
        <label>Invoice prefix<input name="invoice_prefix" value="${esc(o.invoice_prefix)}"></label></div>
      <button class="primary" style="width:auto">Save settings</button>
    </form>
    <h3>Plan</h3>
    <p class="muted">Usage: ${p.usage.members} members · ${p.usage.customers} customers · ${p.usage.invoices_per_month} invoices this month</p>
    <div class="plans">${Object.entries(p.plans).map(([key, pl]) => `
      <div class="card plan ${key === p.plan ? "current" : ""}"><div class="k">${esc(pl.label)}</div><div class="v">$${pl.price_usd}<small class="muted">/mo</small></div>
      <p class="muted">${lim(pl.members)} members<br>${lim(pl.customers)} customers<br>${lim(pl.invoices_per_month)} invoices / month</p>
      ${key === p.plan ? "<b>Current plan</b>" : `<button class="ghost" data-plan="${key}">Switch to ${esc(pl.label)}</button>`}</div>`).join("")}</div>`;
  $("#settings").addEventListener("submit", async (e) => {
    e.preventDefault();
    const v = formData(e.target);
    if (v.tax_rate !== undefined) v.tax_rate = Number(v.tax_rate);
    try { Object.assign(state.org, await orgApi("", { method: "PATCH", body: v })); toast("Settings saved"); boot(); }
    catch (err) { toast(err.message, true); }
  });
  el.querySelectorAll("[data-plan]").forEach((b) => b.onclick = async () => {
    try { await orgApi("/plan", { method: "POST", body: { plan: b.dataset.plan } }); state.org.plan = b.dataset.plan; toast("Plan updated"); route(); }
    catch (err) { toast(err.message, true); }
  });
};

boot();
