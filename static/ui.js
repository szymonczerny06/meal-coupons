// panel demo - zwykly JS, bez frameworkow
let S = null;          // ostatni stan z /api/state
let histAsset = null;  // kupon ktorego historie pokazujemy

const $ = (id) => document.getElementById(id);
const short = (s) => (s ? s.slice(0, 8) : "-");

async function api(path, body) {
  const opts = body ? { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) } : {};
  const r = await fetch(path, opts);
  return r.json();
}

function log(res, what) {
  const div = document.createElement("div");
  const time = new Date().toLocaleTimeString();
  div.innerHTML = `${time} <b>${what}</b> → <span class="${res.result}">${res.result}</span>` +
    (res.reason ? ` (${res.reason})` : "") + (res.node ? ` [węzeł ${res.node}]` : "") +
    (res.op_id ? ` <span class="mono">op ${short(res.op_id)}</span>` : "");
  $("log").prepend(div);
  refresh();
}

function labelOf(id) {
  for (const [k, v] of Object.entries(S.labels)) if (v === id) return k;
  return "";
}

function fillSelect(sel, values, keep = true) {
  const old = sel.value;
  sel.innerHTML = values.map(([v, t]) => `<option value="${v}">${t}</option>`).join("");
  if (keep && values.some(([v]) => v === old)) sel.value = old;
}

function renderNodes() {
  $("nodes").innerHTML = Object.entries(S.nodes).map(([n, st]) => {
    const peers = Object.entries(st.peers).map(([p, s]) => `${p.split("//")[1].split(":")[0]}: ${s}`).join("<br>");
    return `<div class="node">Węzeł ${n} <b class="${st.up ? "up" : "down"}">${st.up ? "UP" : "DOWN"}</b>
      ${st.up ? `ops=${st.ops}` : ""}<br><small>${peers}</small><br>
      <button onclick="dock('${n}','stop')">stop</button><button onclick="dock('${n}','start')">start</button>
      <button onclick="dock('${n}','partition')">odetnij</button><button onclick="dock('${n}','heal')">połącz</button></div>`;
  }).join("");
}

function renderAssets() {
  const ids = new Set();
  Object.values(S.nodes).forEach((n) => Object.keys(n.assets).forEach((id) => ids.add(id)));
  const nodeNames = Object.keys(S.nodes);
  let html = `<tr><th>Kupon</th><th>uuid</th><th>Posiłek</th>${nodeNames.map((n) => `<th>Węzeł ${n}</th>`).join("")}</tr>`;
  for (const id of ids) {
    const cells = nodeNames.map((n) => S.nodes[n].assets[id]);
    const views = cells.filter((c) => c).map((c) => c.owner_name + c.status);
    const any = cells.find((c) => c);
    const diff = new Set(views).size > 1 || views.length < nodeNames.filter((n) => S.nodes[n].up).length;
    html += `<tr class="click ${diff ? "diff" : ""}" onclick="showHistory('${id}')">
      <td><b>${labelOf(id)}</b></td><td class="mono">${short(id)}</td><td>${any.meal}${any.price ? ", " + any.price + " zł" : ""}</td>
      ${cells.map((c) => (c ? `<td>${c.owner_name} <span class="${c.status}">${c.status}</span></td>` : "<td>-</td>")).join("")}</tr>`;
  }
  $("assets").innerHTML = html;

  const opts = [...ids].map((id) => [id, (labelOf(id) || "") + " " + short(id)]);
  fillSelect($("opAsset"), opts);
}

function renderUsers() {
  $("users").textContent = S.users.length ? "portfele (wallets/): " + S.users.join(", ") : "brak użytkowników";
  document.querySelectorAll(".userSel").forEach((sel) => fillSelect(sel, S.users.map((u) => [u, u])));
  document.querySelectorAll(".nodeSel").forEach((sel) => fillSelect(sel, Object.keys(S.nodes).map((n) => [n.toLowerCase(), n])));
}

function renderSaved() {
  const nodeOpts = Object.keys(S.nodes).map((n) => `<option value="${n.toLowerCase()}">${n}</option>`).join("");
  $("saved").innerHTML = S.saved.length === 0 ? "<tr><td>brak - użyj pola 'Zapisz operację jako'</td></tr>" :
    S.saved.map((f) => `<tr><td><input type="checkbox" class="raceChk" value="${f}" style="width:auto"></td>
      <td class="mono">${f}</td><td><select id="node_${f}">${nodeOpts}</select></td>
      <td><button onclick="resend('${f}')">wyślij</button><button onclick="opStatus('${f}')">status</button></td></tr>`).join("");
}

async function refresh() {
  // nie przerysowujemy zapisanych operacji co 2 s, bo resetuje zaznaczenia
  const savedBefore = S ? S.saved.join() : null;
  S = await api("/api/state");
  renderNodes();
  renderUsers();
  renderAssets();
  if (savedBefore !== S.saved.join()) renderSaved();
  if (histAsset) showHistory(histAsset, false);
}

async function addUser() {
  const name = $("newUser").value;
  log(await api("/api/user", { name }), `rejestracja ${name}`);
  $("newUser").value = "";
}

async function issue() {
  const body = { to: $("issueTo").value, label: $("issueLabel").value, meal: $("issueMeal").value, price: $("issuePrice").value };
  log(await api("/api/issue", body), `ISSUE ${body.label} → ${body.to}`);
}

async function doOp() {
  const body = {
    type: $("opType").value, asset: $("opAsset").value, from: $("opFrom").value, to: $("opTo").value,
    node: $("opNode").value, mode: $("opMode").value, sign_as: $("opSignAs").value,
    save: $("opSave").value, dry_run: $("opDry").checked,
  };
  const desc = body.type === "REDEEM" ? `REDEEM ${labelOf(body.asset)} przez ${body.from}` : `TRANSFER ${labelOf(body.asset)} ${body.from} → ${body.to}`;
  const extra = body.mode === "nosign" ? " (bez podpisu)" : body.mode === "signas" ? ` (podpis: ${body.sign_as})` : "";
  log(await api("/api/transfer", body), desc + extra);
  $("opSave").value = "";
}

async function resend(f) {
  const node = $("node_" + f).value;
  const res = await api("/api/submit", { items: [{ file: f, node }] });
  log(res[0], `ponowne wysłanie ${f}`);
}

async function raceSelected() {
  const items = [...document.querySelectorAll(".raceChk:checked")].map((c) => ({ file: c.value, node: $("node_" + c.value).value }));
  if (items.length < 2) return alert("zaznacz co najmniej 2 operacje i wybierz różne węzły");
  const res = await api("/api/submit", { items });
  res.forEach((r) => log(r, `wyścig: ${r.file}`));
}

async function opStatus(f) {
  const r = await api("/api/opstatus?file=" + encodeURIComponent(f));
  const parts = Object.entries(r.status).map(([n, s]) => `${n}: <span class="${s}">${s}</span>`).join(", ");
  const div = document.createElement("div");
  div.innerHTML = `${new Date().toLocaleTimeString()} <b>status ${f}</b> → ${parts}`;
  $("log").prepend(div);
}

async function showHistory(id, scroll = true) {
  histAsset = id;
  // historia z pierwszego dzialajacego wezla
  const node = (Object.keys(S.nodes).find((n) => S.nodes[n].up) || "A").toLowerCase();
  const h = await api(`/api/history?asset=${id}&node=${node}`);
  $("histTitle").textContent = `${labelOf(id)} ${id} (węzeł ${node.toUpperCase()})`;
  $("history").innerHTML = "<tr><th>#</th><th>Typ</th><th>Od</th><th>Do</th><th>op_id</th></tr>" +
    h.map((e) => `<tr><td>${e.no}</td><td>${e.type}</td><td>${e.from_name || "-"}</td><td>${e.to_name || "-"}</td><td class="mono">${e.op_id}</td></tr>`).join("");
  if (scroll) $("history").scrollIntoView({ behavior: "smooth" });
}

async function dock(n, action) {
  log(await api("/api/docker", { node: n, action }), `docker: ${action} ${n}`);
}

refresh();
setInterval(refresh, 2000);
