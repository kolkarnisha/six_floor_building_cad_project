/* Frontend for the Building CAD Generator. Plain ES module, no build step. */
const $ = (s, r = document) => r.querySelector(s);
const $$ = (s, r = document) => [...r.querySelectorAll(s)];
const PAGE = document.body.dataset.page;

const state = {
  projectId: Number(document.body.dataset.project) || Number(localStorage.getItem("projectId")) || null,
  clientId: (crypto.randomUUID ? crypto.randomUUID() : String(Date.now()) + Math.random().toString(16).slice(2)).slice(0, 36),
  project: null,
};
const DEFAULTS = { project_name: "Six Floor Residential Building", length: 30000, breadth: 18000, floors: 6,
  floor_height: 3050, roof_height: 1000, corridor_width: 3000, outer_wall: 230, inner_wall: 115, entrance_width: 2000,
  balcony_depth: 1500, stair_width: 3000, stair_depth: 5000, lift_width: 2000, lift_depth: 2000,
  setback_front: 10000, setback_rear: 3000, setback_side: 3000, parking_bays: 6 };

/* ---------- helpers -------------------------------------------------------------- */
const esc = (s) => String(s).replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const fmtSize = (n) => (n < 1024 ? n + " B" : n < 1048576 ? (n / 1024).toFixed(1) + " KB" : (n / 1048576).toFixed(1) + " MB");

async function api(path, opts = {}) {
  const res = await fetch(path, { headers: opts.body && !(opts.body instanceof FormData) ? { "Content-Type": "application/json" } : {}, ...opts });
  let data = null;
  try { data = await res.json(); } catch { /* not json */ }
  if (!res.ok) {
    const d = data && (data.detail || data.message);
    throw new Error(typeof d === "string" ? d : `Request failed (${res.status})`);
  }
  return data;
}

function note(el, text, kind = "") {
  if (!el) return;
  el.innerHTML = text ? `<div class="msg-box ${kind}">${text}</div>` : "";
}

/* ---------- theme + lightbox ------------------------------------------------------- */
function initTheme() {
  const btn = $("#theme-toggle");
  const apply = () => {
    const dark = document.documentElement.dataset.theme === "dark";
    btn.textContent = dark ? "Light mode" : "Dark mode";
    btn.setAttribute("aria-pressed", String(dark));
  };
  btn.addEventListener("click", () => {
    const next = document.documentElement.dataset.theme === "dark" ? "light" : "dark";
    document.documentElement.dataset.theme = next;
    localStorage.setItem("theme", next);
    apply();
  });
  apply();
}
function initLightbox() {
  const box = $("#lightbox");
  document.addEventListener("click", (e) => {
    const img = e.target.closest(".gallery img, .previews img");
    if (img) { $("img", box).src = img.src; box.classList.add("show"); }
    else if (e.target.closest("#lightbox")) box.classList.remove("show");
  });
  document.addEventListener("keydown", (e) => { if (e.key === "Escape") box.classList.remove("show"); });
}

/* ---------- progress (WebSocket) --------------------------------------------------- */
let ws, pingTimer, hideTimer;
function showProgress(pct, msg, kind = "") {
  const el = $("#progress");
  if (!el) return;
  clearTimeout(hideTimer);
  el.className = "show " + kind;
  $(".fill", el).style.width = pct + "%";
  $(".text", el).textContent = msg;
  $(".pct", el).textContent = pct + "%";
  if (kind) hideTimer = setTimeout(() => el.classList.remove("show"), 4000);
}
function connectSocket() {
  if (PAGE !== "app") return;
  const url = `${location.protocol === "https:" ? "wss" : "ws"}://${location.host}/progress?client_id=${state.clientId}`;
  ws = new WebSocket(url);
  ws.onmessage = (ev) => {
    const m = JSON.parse(ev.data);
    if (m.type === "progress") showProgress(m.percent, m.message);
    else if (m.type === "done") showProgress(100, m.message, "done");
    else if (m.type === "error") showProgress(0, m.message, "err");
  };
  ws.onopen = () => { clearInterval(pingTimer); pingTimer = setInterval(() => ws.readyState === 1 && ws.send("ping"), 20000); };
  ws.onclose = () => { clearInterval(pingTimer); setTimeout(connectSocket, 2500); };
}

/* ---------- dimensions + live sketch ---------------------------------------------- */
function readDims() {
  const out = {};
  $$("#dims-form input").forEach((i) => { out[i.name] = i.type === "number" ? Number(i.value) : i.value; });
  return out;
}
function writeDims(d) {
  $$("#dims-form input").forEach((i) => { if (d[i.name] !== undefined) i.value = d[i.name]; });
  drawSketch();
}
function drawSketch() {
  const box = $("#schematic");
  if (!box) return;
  const d = readDims();
  const W = 520, H = 250, m = 24;
  const L = d.length || 30000, B = d.breadth || 18000;
  const totalH = d.floors * d.floor_height, ph = d.roof_height;
  // elevation (left) and plan (right) share one scale so the proportions read correctly
  const s = Math.min(230 / L, 190 / (totalH + ph));
  const ew = L * s, eh = totalH * s, p = ph * s;
  const ex = m, ey = H - m - eh;
  let svg = `<svg viewBox="0 0 ${W + 140} ${H}" role="img" aria-label="Sketch of the building">`;
  svg += `<line class="ln" x1="${ex - 10}" y1="${ey + eh}" x2="${ex + ew + 10}" y2="${ey + eh}"/>`;
  svg += `<rect class="ln" x="${ex}" y="${ey}" width="${ew}" height="${eh}"/><rect class="ln" x="${ex - 2}" y="${ey - p}" width="${ew + 4}" height="${p}"/>`;
  const bays = Math.max(4, Math.round(L / 3700));
  for (let f = 0; f < d.floors; f++) {
    const y = ey + eh - (f + 1) * d.floor_height * s;
    if (f < d.floors - 1) svg += `<line class="th" x1="${ex}" x2="${ex + ew}" y1="${y}" y2="${y}"/>`;
    for (let b = 0; b < bays; b++) {
      const bx = ex + ((b + 0.5) / bays) * ew - 5;
      svg += `<rect class="gl" x="${bx}" y="${y + d.floor_height * s * 0.3}" width="10" height="${d.floor_height * s * 0.4}"/>`;
    }
  }
  svg += `<text x="${ex + ew + 8}" y="${ey + eh / 2}">${(totalH / 1000).toFixed(2)} m</text>`;
  svg += `<text x="${ex}" y="${H - 6}">${(L / 1000).toFixed(1)} m</text>`;
  // plan
  const ps = Math.min(250 / L, 190 / B), pw = L * ps, ph2 = B * ps;
  const px = W - pw + 130, py = m + (190 - ph2) / 2 + 10;
  const cw = (d.corridor_width / B) * ph2;
  const cy = py + (ph2 - cw) / 2;
  svg += `<rect class="ln" x="${px}" y="${py}" width="${pw}" height="${ph2}"/>`;
  svg += `<rect class="th" x="${px}" y="${cy}" width="${pw}" height="${cw}"/>`;
  const sx = px + pw / 2 - ((d.stair_width + d.lift_width) / 2) * ps;
  svg += `<rect class="gl" x="${sx}" y="${cy - d.stair_depth * ps}" width="${d.stair_width * ps}" height="${d.stair_depth * ps}"/>`;
  svg += `<rect class="gl" x="${sx + d.stair_width * ps}" y="${cy - d.lift_depth * ps}" width="${d.lift_width * ps}" height="${d.lift_depth * ps}"/>`;
  svg += `<text x="${px}" y="${py + ph2 + 14}">plan ${(L / 1000).toFixed(1)} x ${(B / 1000).toFixed(1)} m</text></svg>`;
  box.innerHTML = svg;
  $("#titleblock").innerHTML = `<div>Footprint<b>${((L * B) / 1e6).toFixed(0)} m&sup2;</b></div><div>Height<b>${(totalH / 1000).toFixed(2)} m</b></div>
    <div>Floors<b>G + ${d.floors - 1}</b></div><div>Walls<b>${d.outer_wall} / ${d.inner_wall}</b></div>`;
}

/* ---------- jobs ------------------------------------------------------------------- */
const ENDPOINT = { plans: "/generate-dxf", dxf: "/generate-dxf", elevations: "/generate-elevation", "3d": "/generate-3d", all: "/generate-all" };
let busy = false;
async function runJob(kind) {
  if (busy) return;
  busy = true;
  const buttons = $$("[data-run], #btn-all");
  buttons.forEach((b) => (b.disabled = true));
  const msg = $("#form-msg");
  note(msg, "");
  showProgress(1, "Starting...");
  try {
    const res = await api(ENDPOINT[kind], {
      method: "POST",
      body: JSON.stringify({ project_id: state.projectId, client_id: state.clientId, dimensions: readDims(),
        use_detected_plan: !!$("#use-detected")?.checked }),
    });
    state.projectId = res.project_id;
    localStorage.setItem("projectId", res.project_id);
    showProgress(100, res.message, "done");
    note(msg, esc(res.message) + ` &middot; project #${res.project_id}`);
    await loadProject();
  } catch (e) {
    showProgress(0, e.message, "err");
    note(msg, esc(e.message), "err");
  } finally {
    busy = false;
    buttons.forEach((b) => (b.disabled = false));
  }
}

/* ---------- rendering project data ------------------------------------------------ */
async function loadProject() {
  if (!state.projectId) return renderProject(null);
  try { state.project = await api(`/api/projects/${state.projectId}`); }
  catch { state.project = null; }
  renderProject(state.project);
}
const byName = (files, re) => files.filter((f) => re.test(f.filename));
const figures = (files) => files.map((f) => `<figure><img loading="lazy" src="${f.url}?v=${f.size_bytes}" alt="${esc(f.label)}"><figcaption>${esc(f.label)} &middot; <a href="/download-file/${f.id}">download</a></figcaption></figure>`).join("");

function renderProject(p) {
  const files = p ? p.files : [];
  const q = (id) => $(id);
  if (q("#project-summary")) {
    q("#project-summary").innerHTML = p
      ? `<p><b>#${p.id} ${esc(p.name)}</b> <span class="status">${esc(p.status)}</span><br>${(p.length_mm / 1000).toFixed(1)} m x ${(p.breadth_mm / 1000).toFixed(1)} m &middot; ${p.floors} floors &middot; ${files.length} files</p><div class="row"><a class="btn ghost" href="/preview?project_id=${p.id}">Open preview</a></div>`
      : "<p>No project yet. Generate something to create one.</p>";
  }
  const plansRe = /^(site_layout|ground_floor_plan|typical_floor_plan|front_elevation|rear_elevation|left_elevation|right_elevation|section_AA)\.png$/;
  if (q("#gallery-cad")) q("#gallery-cad").innerHTML = figures(files.filter((f) => f.kind === "image" && plansRe.test(f.filename)));
  if (q("#gallery-dxf")) q("#gallery-dxf").innerHTML = figures(byName(files, /^dxf_preview\.png$/));
  if (q("#dxf-sheets")) {
    const sheets = files.filter((f) => f.kind === "dxf-sheet");
    q("#dxf-sheets").innerHTML = sheets.length ? `<table><tbody>${sheets.map((f) => `<tr><td>${esc(f.label)}</td><td>${fmtSize(f.size_bytes)}</td><td><a href="/download-file/${f.id}">download</a></td></tr>`).join("")}</tbody></table>` : "<p>No sheets yet.</p>";
  }
  if (q("#gallery-3d")) q("#gallery-3d").innerHTML = figures(files.filter((f) => /^3d_.*\.png$/.test(f.filename)));
  const pid = p ? `?project_id=${p.id}` : "";
  const setLink = (id, href, on) => { const a = q(id); if (a) { a.href = on ? href : "#"; a.style.opacity = on ? 1 : 0.45; a.style.pointerEvents = on ? "auto" : "none"; } };
  const has = (re) => files.some((f) => re.test(f.filename));
  setLink("#dl-dxf", "/download-dxf" + pid, has(/^building\.dxf$/));
  setLink("#dl-dxf2010", "/download-dxf" + pid + (pid ? "&" : "?") + "name=building_R2010.dxf", has(/^building_R2010\.dxf$/));
  setLink("#dl-obj", "/download-obj" + pid, has(/\.obj$/));
  setLink("#dl-stl", "/download-stl" + pid, has(/\.stl$/));
  setLink("#dl-glb", "/download-glb" + pid, has(/\.glb$/));
  setLink("#dl-zip", "/download-zip" + pid, has(/\.zip$/));
  if (q("#file-table")) {
    q("#file-table").innerHTML = files.length
      ? `<table><thead><tr><th>File</th><th>Type</th><th>Size</th><th></th></tr></thead><tbody>${files.filter((f) => f.kind !== "zip").map((f) => `<tr><td>${esc(f.label)}<br><span class="unit">${esc(f.filename)}</span></td><td><span class="kind">${esc(f.kind)}</span></td><td>${fmtSize(f.size_bytes)}</td><td><a href="/download-file/${f.id}">download</a></td></tr>`).join("")}</tbody></table>`
      : "<p>Nothing generated yet.</p>";
  }
  const glb = files.find((f) => f.kind === "glb");
  if (glb && q("#viewer")) loadViewer(q("#viewer"), glb.url + "?v=" + glb.size_bytes, q("#viewer-msg"));
}

async function loadProjectList() {
  const box = $("#project-list");
  if (!box) return;
  const list = await api("/api/projects").catch(() => []);
  box.innerHTML = list.length
    ? `<table><tbody>${list.map((p) => `<tr><td>#${p.id} ${esc(p.name)}</td><td><span class="status">${esc(p.status)}</span></td><td>${p.files.length} files</td><td><button class="btn ghost" data-open="${p.id}" type="button">Open</button></td></tr>`).join("")}</tbody></table>`
    : "<p>No projects yet.</p>";
}

/* ---------- uploads ---------------------------------------------------------------- */
function initUploads() {
  $$(".drop").forEach((zone) => {
    const input = $("input", zone);
    const pick = () => input.click();
    zone.addEventListener("click", pick);
    zone.addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); pick(); } });
    ["dragenter", "dragover"].forEach((ev) => zone.addEventListener(ev, (e) => { e.preventDefault(); zone.classList.add("over"); }));
    ["dragleave", "drop"].forEach((ev) => zone.addEventListener(ev, (e) => { e.preventDefault(); zone.classList.remove("over"); }));
    zone.addEventListener("drop", (e) => e.dataTransfer.files[0] && upload(e.dataTransfer.files[0], zone.dataset.type));
    input.addEventListener("change", () => input.files[0] && upload(input.files[0], zone.dataset.type));
  });
}
async function upload(file, type) {
  const msg = $("#upload-msg");
  const d = readDims();
  const fd = new FormData();
  fd.append("file", file);
  fd.append("plan_type", type);
  fd.append("length", d.length);
  fd.append("breadth", d.breadth);
  if (state.projectId) fd.append("project_id", state.projectId);
  showProgress(30, "Uploading and analysing the image...");
  note(msg, "Analysing " + esc(file.name) + "...");
  try {
    const r = await api("/upload-plan", { method: "POST", body: fd });
    state.projectId = r.project_id;
    localStorage.setItem("projectId", r.project_id);
    const s = r.detection;
    const warn = (s.warnings || []).map((w) => `<br>${esc(w)}`).join("");
    note(msg, `Found ${s.walls} wall segments, ${s.doors} doors, ${s.windows} windows, ${s.rooms} rooms.${warn}`, (s.warnings || []).length ? "warn" : "");
    $("#upload-previews").insertAdjacentHTML("afterbegin",
      `<figure><img src="${r.url}" alt="Uploaded"><figcaption>Uploaded: ${esc(file.name)}</figcaption></figure>` +
      (r.overlay_url ? `<figure><img src="${r.overlay_url}?t=${Date.now()}" alt="Detection overlay"><figcaption>Detected: walls red, doors orange, windows blue${r.dxf_url ? ` &middot; <a href="${r.dxf_url}">DXF</a>` : ""}</figcaption></figure>` : ""));
    showProgress(100, "Upload processed", "done");
    await loadProject();
  } catch (e) {
    note(msg, esc(e.message), "err");
    showProgress(0, e.message, "err");
  }
}

/* ---------- 3D viewer (three.js, loaded on demand) ------------------------------- */
let viewerUrl = null, stopViewer = null;
async function loadViewer(container, url, msgEl) {
  if (viewerUrl === url) return;
  viewerUrl = url;
  if (stopViewer) stopViewer();
  try {
    const THREE = await import("three");
    const { OrbitControls } = await import("three/addons/controls/OrbitControls.js");
    const { GLTFLoader } = await import("three/addons/loaders/GLTFLoader.js");
    const w = () => container.clientWidth, h = () => container.clientHeight;
    const renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true });
    renderer.setPixelRatio(Math.min(devicePixelRatio, 2));
    renderer.setSize(w(), h());
    $$("canvas", container).forEach((c) => c.remove());
    container.prepend(renderer.domElement);
    const scene = new THREE.Scene();
    const camera = new THREE.PerspectiveCamera(40, w() / h(), 0.1, 500);
    scene.add(new THREE.HemisphereLight(0xffffff, 0x8899aa, 1.5));
    const sun = new THREE.DirectionalLight(0xffffff, 2.2);
    sun.position.set(30, 50, 20);
    scene.add(sun);
    const controls = new OrbitControls(camera, renderer.domElement);
    controls.enableDamping = true;
    new GLTFLoader().load(url, (gltf) => {
      scene.add(gltf.scene);
      const box = new THREE.Box3().setFromObject(gltf.scene);
      const c = box.getCenter(new THREE.Vector3()), size = box.getSize(new THREE.Vector3()).length();
      controls.target.copy(new THREE.Vector3(c.x, c.y * 0.8, c.z));
      camera.position.set(c.x + size * 0.55, c.y + size * 0.4, c.z + size * 0.75);
      note(msgEl, "");
    }, undefined, () => note(msgEl, "Could not load the GLB file.", "err"));
    let raf;
    const loop = () => { raf = requestAnimationFrame(loop); controls.update(); renderer.render(scene, camera); };
    loop();
    const onResize = () => { renderer.setSize(w(), h()); camera.aspect = w() / h(); camera.updateProjectionMatrix(); };
    addEventListener("resize", onResize);
    stopViewer = () => { cancelAnimationFrame(raf); removeEventListener("resize", onResize); renderer.dispose(); };
  } catch (err) {
    viewerUrl = null;
    note(msgEl, "The interactive viewer needs internet access to load three.js from a CDN. The rendered 3D views below and the GLB/OBJ/STL downloads still work.", "warn");
  }
}

/* ---------- index page router ---------------------------------------------------- */
function route() {
  const id = (location.hash || "#dashboard").slice(1);
  const page = $("#page-" + id) ? id : "dashboard";
  $$(".page").forEach((s) => s.classList.toggle("active", s.id === "page-" + page));
  $$("[data-nav]").forEach((a) => a.classList.toggle("active", a.dataset.nav === page));
  if (page === "downloads") loadProjectList();
  if (page === "model3d" && state.project) renderProject(state.project);
}

function initApp() {
  $("#dims-form").addEventListener("input", drawSketch);
  $("#btn-all").addEventListener("click", () => runJob("all"));
  $("#btn-reset").addEventListener("click", () => writeDims(DEFAULTS));
  document.addEventListener("click", (e) => {
    const run = e.target.closest("[data-run]");
    if (run) runJob(run.dataset.run);
    const open = e.target.closest("[data-open]");
    if (open) { state.projectId = Number(open.dataset.open); localStorage.setItem("projectId", state.projectId);
      loadProject().then(() => { const d = state.project?.dimensions; if (d) writeDims(d); location.hash = "#dashboard"; }); }
  });
  initUploads();
  addEventListener("hashchange", route);
  $("#nav-preview").href = "/preview" + (state.projectId ? `?project_id=${state.projectId}` : "");
  route();
  drawSketch();
  connectSocket();
  loadProject().then(() => { const d = state.project?.dimensions; if (d && Object.keys(d).length) writeDims(d); });
}

/* ---------- preview page ---------------------------------------------------------- */
const TABS = [
  ["Floor plans", (f) => f.filter((x) => /^(ground|typical)_floor_plan\.png$/.test(x.filename))],
  ["Site", (f) => f.filter((x) => x.filename === "site_layout.png")],
  ["Elevations", (f) => f.filter((x) => /_elevation\.png$/.test(x.filename))],
  ["Section", (f) => f.filter((x) => x.filename === "section_AA.png")],
  ["DXF", (f) => f.filter((x) => x.filename === "dxf_preview.png")],
  ["3D renders", (f) => f.filter((x) => /^3d_.*\.png$/.test(x.filename))],
  ["3D viewer", null],
  ["Detected plan", (f) => f.filter((x) => /detection\.png$/.test(x.filename))],
];
async function initPreview() {
  const sel = $("#pv-project");
  const list = await api("/api/projects").catch(() => []);
  sel.innerHTML = list.map((p) => `<option value="${p.id}">#${p.id} ${esc(p.name)} (${esc(p.status)})</option>`).join("") || '<option value="">No projects yet</option>';
  if (state.projectId && list.some((p) => p.id === state.projectId)) sel.value = state.projectId;
  else if (list[0]) state.projectId = list[0].id;
  const tabs = $("#pv-tabs"), body = $("#pv-body");
  let current = 0;
  const draw = async () => {
    if (!sel.value) { body.innerHTML = '<div class="sheet"><p>Nothing to preview yet. <a href="/#dashboard">Generate a project</a> first.</p></div>'; return; }
    state.projectId = Number(sel.value);
    localStorage.setItem("projectId", state.projectId);
    const p = await api(`/api/projects/${sel.value}`);
    const files = p.files;
    tabs.innerHTML = TABS.map((t, i) => `<button type="button" role="tab" class="${i === current ? "on" : ""}" data-i="${i}">${t[0]}</button>`).join("");
    const [name, pick] = TABS[current];
    if (!pick) {
      const glb = files.find((f) => f.kind === "glb");
      body.innerHTML = `<div class="sheet"><div id="viewer"><div class="hint">Drag to orbit &middot; scroll to zoom</div></div><div id="viewer-msg"></div></div>`;
      viewerUrl = null;
      if (glb) loadViewer($("#viewer"), glb.url + "?v=" + glb.size_bytes, $("#viewer-msg"));
      else note($("#viewer-msg"), "No 3D model yet. Run Generate 3D first.", "warn");
    } else {
      const sel2 = pick(files);
      body.innerHTML = sel2.length ? `<div class="gallery ${sel2.length === 1 ? "one" : ""}">${figures(sel2)}</div>` : `<div class="sheet"><p>No ${name.toLowerCase()} for this project yet.</p></div>`;
    }
  };
  tabs.addEventListener("click", (e) => { const b = e.target.closest("button"); if (b) { current = Number(b.dataset.i); draw(); } });
  sel.addEventListener("change", draw);
  draw();
}

/* ---------- boot ------------------------------------------------------------------ */
initTheme();
initLightbox();
if (PAGE === "app") initApp();
else if (PAGE === "preview") initPreview();
