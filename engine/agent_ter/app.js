/* Ügynök-tér: élő, stilizált 3D nézet az OpenOutreach ügynökeiről.
   Az adatokat a helyi szerver adja (élő adatfolyam + adatbázis), ez az oldal csak megjeleníti. */
(() => {
"use strict";
const $ = (s, r = document) => r.querySelector(s);
const REDUCED = matchMedia("(prefers-reduced-motion: reduce)").matches;
const esc = (s) => String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
const short = (s, n = 110) => (s && s.length > n ? s.slice(0, n - 1).trimEnd() + "…" : s || "");
const clamp = (v, a, b) => Math.max(a, Math.min(b, v));

async function post(path, body) {
  const r = await fetch(path, { method: "POST", headers: { "Content-Type": "application/json", "X-Agent-Ter": "1" }, body: JSON.stringify(body || {}) });
  return r.json();
}

/* ================= magyar szövegek ================= */
const HU_TERMS = { owner: "tulajdonos", founder: "alapító", "co-founder": "társalapító", cofounder: "társalapító", manager: "vezető",
  director: "igazgató", managing: "ügyvezető", marketing: "marketing", head: "vezető", ceo: "vezérigazgató", restaurant: "étterem",
  salon: "szalon", eshop: "webshop", "e-shop": "webshop", shop: "bolt", hotel: "szálloda", cafe: "kávézó", bar: "bár",
  retail: "kiskereskedelem", wellness: "wellness", fitness: "fitnesz", clinic: "rendelő", taxi: "taxi", slovakia: "Szlovákia",
  job_title: "beosztás", company: "ágazat", location: "hely", seniority: "szint", tag: "ágazat", place: "hely", title: "beosztás" };
const huTerms = (s) => String(s || "").replace(/[A-Za-z_][A-Za-z_\-]*/g, (w) => HU_TERMS[w.toLowerCase()] || w);

/* A szerver Claude-dal fordít. Amíg a fordítás nem érkezik meg, az eredeti szöveg látszik, utána azonnal cserélődik. */
const TR = new Map(), trWanted = new Set(), trInflight = new Set();
let trTimer = 0;
function hu(t) {
  if (!t) return "";
  const v = TR.get(t);
  if (v !== undefined) return v;
  if (t.length >= 3 && !trWanted.has(t) && !trInflight.has(t)) { trWanted.add(t); if (!trTimer) trTimer = setTimeout(flushTr, 30); }
  return t;
}
/* Az újonnan kért szövegek külön kéréssel mennek el (az élő események nem várnak a sorban álló nagy csomagra). */
async function flushTr() {
  trTimer = 0;
  const batch = [...trWanted].slice(-24);          // a legutóbb kért szövegek előre
  if (!batch.length) return;
  batch.forEach((t) => { trWanted.delete(t); trInflight.add(t); });
  if (trWanted.size) trTimer = setTimeout(flushTr, 30);
  let failed = new Set(), waiting = new Set(), r = null;
  try {
    r = await post("/api/translate", { texts: batch });
    failed = new Set(r.failed || []); waiting = new Set(r.pending || []);
    batch.forEach((t, i) => { if (!failed.has(i) && !waiting.has(i) && r.out && r.out[i]) TR.set(t, r.out[i]); });
  } catch (_) { batch.forEach((_, i) => failed.add(i)); }
  batch.forEach((t, i) => {
    trInflight.delete(t);
    if (waiting.has(i)) {                         // a fordítást Claude Code (én) készítem a feladatsorból: később újra megnézzük
      const w = (trWaits.get(t) || 0) + 1; trWaits.set(t, w);
      if (w < 400) setTimeout(() => { if (!TR.has(t)) { trWanted.add(t); if (!trTimer) trTimer = setTimeout(flushTr, 30); } }, 7000);
      return;
    }
    if (!failed.has(i)) return;
    const n = (trTries.get(t) || 0) + 1; trTries.set(t, n);
    if (n <= 5) setTimeout(() => { if (!TR.has(t)) { trWanted.add(t); if (!trTimer) trTimer = setTimeout(flushTr, 30); } }, 2500 * n);   // később újra próbálja
    else TR.set(t, t);                                                                              // végleg feladja: az eredeti marad
  });
  onTranslated();
}
const trTries = new Map(), trWaits = new Map();
const dynamic = new Set();           // minden elem, amelynek a szövegét fordítás után újra ki kell számolni
let trRaf = 0;
function onTranslated() {
  if (trRaf) return;
  trRaf = requestAnimationFrame(() => { trRaf = 0; dynamic.forEach((fn) => { try { fn(); } catch (_) {} }); renderLists(true); });
}

/* ================= ügynökök a térben ================= */
const STATIONS = [
  { id: "db",     name: "ADATBÁZIS",    role: "BetterContact",       x: -18.9, z: -0.8, color: 0x8ea2d6 },
  { id: "finder", name: "KERESŐ",       role: "leadeket keres",      x: -13.5, z: 1.2,  color: 0x3aa0ff },
  { id: "qual",   name: "MINŐSÍTŐ",     role: "eldönti, ki illik",   x: -8.1,  z: -0.8, color: 0x9b6bff },
  { id: "enrich", name: "EMAIL-KERESŐ", role: "címet keres",         x: -2.7,  z: 1.2,  color: 0xffc83a },
  { id: "agy",    name: "AGY",          role: "elemez, utasít, ellenőriz", x: 2.7, z: -0.8, color: 0x62f0ff },
  { id: "writer", name: "ÍRÓ",          role: "megírja a levelet",   x: 8.1,   z: -5.0, color: 0xff7a1a },
  { id: "sender", name: "KÜLDŐ",        role: "kiküldi a levelet",   x: 13.5,  z: 0.4,  color: 0x2fd6a8 },
  { id: "inbox",  name: "VÁLASZOK",     role: "posta, beérkező levelek", x: 18.9, z: -1.4, color: 0xff5fa2 },
];
const BIN = { id: "bin", name: "ELUTASÍTVA", role: "nem illik", x: -10.8, z: 6.8, color: 0xff4d5e };
const BASKET = { id: "basket", name: "KOSÁR", role: "elfogadott leadek", x: -5.4, z: 6.8, color: 0xffa24a };
const NOMAIL = { id: "nomail", name: "NINCS EMAIL", role: "nem érhető el", x: 0, z: 6.8, color: 0x9aa6c4 };
const ASKS = { id: "asks", name: "KÉRDÉSEK", role: "rád várnak", x: 9.0, z: 13.4, color: 0x62f0ff };
const AGY2 = { id: "agy2", name: "AGY 2", role: "beszélget veled (Telegram)", x: 4.0, z: 13.4, color: 0x9dffb0 };
const REPLYW = { id: "replyw", name: "VÁLASZÍRÓ", role: "megírja a válaszokat", x: 8.1, z: 5.2, color: 0xff8fb8 };
const ALL = STATIONS.concat([BIN, BASKET, NOMAIL, ASKS, REPLYW, AGY2]);
const SPAN = Math.max(...STATIONS.map((s) => Math.abs(s.x))) + 4.2;      // fél szélesség a kamera illesztéséhez
const hex = (n) => "#" + n.toString(16).padStart(6, "0");
const byId = {};
ALL.forEach((s) => (byId[s.id] = s));

/* ================= three.js ================= */
const canvas = $("#gl");
let renderer = null;
try {
  renderer = new THREE.WebGLRenderer({ canvas, antialias: true, alpha: true, powerPreference: "high-performance" });
} catch (e) {
  $("#banner").hidden = false;
  $("#banner").textContent = "A böngésző nem tudja megjeleníteni a 3D jelenetet. A napló és a listák így is működnek.";
}
const scene = new THREE.Scene();
scene.fog = new THREE.Fog(0x070d1f, 30, 80);
const camera = new THREE.PerspectiveCamera(32, 1, 0.1, 300);
let pixelRatio = Math.min(devicePixelRatio || 1, 2);
if (renderer) {
  renderer.setPixelRatio(pixelRatio);
  renderer.shadowMap.enabled = true;
  renderer.shadowMap.type = THREE.PCFSoftShadowMap;
  canvas.addEventListener("webglcontextlost", (e) => { e.preventDefault(); });
  canvas.addEventListener("webglcontextrestored", () => location.reload());
}
scene.add(new THREE.HemisphereLight(0xa9c1ff, 0x151f45, 0.8));
const sun = new THREE.DirectionalLight(0xffffff, 0.95);
sun.position.set(-9, 17, 11);
sun.castShadow = true;
sun.shadow.mapSize.set(1536, 1536);
Object.assign(sun.shadow.camera, { left: -32, right: 32, top: 14, bottom: -14, near: 1, far: 60 });
sun.shadow.camera.updateProjectionMatrix();
sun.shadow.bias = -0.0005;
scene.add(sun);
const rim = new THREE.DirectionalLight(0x6f8cff, 0.55);
rim.position.set(8, 6, -12);
scene.add(rim);

function canvasTex(w, h, draw) {
  const c = document.createElement("canvas"); c.width = w; c.height = h;
  draw(c.getContext("2d"), w, h);
  const t = new THREE.CanvasTexture(c); t.anisotropy = 4; return t;
}
const glowTex = canvasTex(128, 128, (g, w, h) => {
  const r = g.createRadialGradient(w / 2, h / 2, 0, w / 2, h / 2, w / 2);
  r.addColorStop(0, "rgba(255,255,255,1)"); r.addColorStop(0.25, "rgba(255,255,255,.45)"); r.addColorStop(1, "rgba(255,255,255,0)");
  g.fillStyle = r; g.fillRect(0, 0, w, h);
});
const floorTex = canvasTex(1024, 1024, (g) => {
  const bg = g.createRadialGradient(512, 512, 0, 512, 512, 512);
  bg.addColorStop(0, "#18295a"); bg.addColorStop(0.55, "#0f1b40"); bg.addColorStop(1, "#070d1f");
  g.fillStyle = bg; g.fillRect(0, 0, 1024, 1024);
  g.strokeStyle = "rgba(125,155,255,.17)"; g.lineWidth = 1.5;
  for (let i = 0; i <= 40; i++) { const p = (i * 1024) / 40; g.beginPath(); g.moveTo(p, 0); g.lineTo(p, 1024); g.moveTo(0, p); g.lineTo(1024, p); g.stroke(); }
  const m = g.createRadialGradient(512, 512, 120, 512, 512, 512);
  m.addColorStop(0, "rgba(7,13,31,0)"); m.addColorStop(1, "rgba(7,13,31,1)");
  g.fillStyle = m; g.fillRect(0, 0, 1024, 1024);
});
const floor = new THREE.Mesh(new THREE.PlaneGeometry(70, 70), new THREE.MeshStandardMaterial({ map: floorTex, roughness: 0.95, metalness: 0.05 }));
floor.rotation.x = -Math.PI / 2; floor.receiveShadow = true;
scene.add(floor);

const mat = (color, em = 0, extra = {}) =>
  new THREE.MeshStandardMaterial(Object.assign({ color, roughness: 0.5, metalness: 0.15, emissive: color, emissiveIntensity: em }, extra));
const glowMat = (color, op = 1) => new THREE.SpriteMaterial({ map: glowTex, color, blending: THREE.AdditiveBlending, depthWrite: false, transparent: true, opacity: op });

/* ---- IRODA: hátsó fal nagy ablakokkal (éjszakai város), padlólámpa-sáv, növények ---- */
{
  let seed = 7;
  const rnd = () => (seed = (seed * 16807) % 2147483647) / 2147483647;
  const wallTex = canvasTex(2048, 512, (g, w, h) => {
    const bg = g.createLinearGradient(0, 0, 0, h); bg.addColorStop(0, "#0e1c44"); bg.addColorStop(1, "#091129");
    g.fillStyle = bg; g.fillRect(0, 0, w, h);
    const n = 7, gap = 34, ww = (w - (n + 1) * gap) / n, y0 = 46, hh = 340;
    for (let i = 0; i < n; i++) {
      const x = gap + i * (ww + gap);
      const sky = g.createLinearGradient(0, y0, 0, y0 + hh); sky.addColorStop(0, "#1a2a68"); sky.addColorStop(0.7, "#40409a"); sky.addColorStop(1, "#7a4f9e");
      g.fillStyle = sky; g.fillRect(x, y0, ww, hh);
      for (let s = 0; s < 22; s++) { g.fillStyle = `rgba(255,255,255,${0.25 + rnd() * 0.5})`; g.fillRect(x + rnd() * ww, y0 + rnd() * hh * 0.45, 2, 2); }
      let bx = x;
      while (bx < x + ww) {
        const bw = 26 + rnd() * 40, bh = 70 + rnd() * 170;
        g.fillStyle = "#0a1230"; g.fillRect(bx, y0 + hh - bh, Math.min(bw, x + ww - bx), bh);
        for (let wy = y0 + hh - bh + 10; wy < y0 + hh - 8; wy += 16) for (let wx = bx + 6; wx < Math.min(bx + bw, x + ww) - 8; wx += 12) {
          if (rnd() < 0.42) { g.fillStyle = rnd() < 0.7 ? "rgba(255,206,110,.85)" : "rgba(150,200,255,.8)"; g.fillRect(wx, wy, 5, 8); }
        }
        bx += bw + 2;
      }
      g.strokeStyle = "rgba(160,190,255,.4)"; g.lineWidth = 7; g.strokeRect(x, y0, ww, hh);
      g.lineWidth = 3; g.beginPath(); g.moveTo(x + ww / 2, y0); g.lineTo(x + ww / 2, y0 + hh); g.moveTo(x, y0 + hh * 0.62); g.lineTo(x + ww, y0 + hh * 0.62); g.stroke();
    }
    g.fillStyle = "rgba(120,150,255,.16)"; g.fillRect(0, h - 70, w, 70);
    g.fillStyle = "rgba(120,150,255,.5)"; g.fillRect(0, h - 72, w, 3);
  });
  const wall = new THREE.Mesh(new THREE.PlaneGeometry(88, 22), new THREE.MeshBasicMaterial({ map: wallTex }));
  wall.position.set(0, 10.6, -11.5);
  scene.add(wall);
  /* fényes padlólécsík a fal alján */
  const strip = new THREE.Mesh(new THREE.BoxGeometry(88, 0.12, 0.2), new THREE.MeshBasicMaterial({ color: 0x5f84ff }));
  strip.position.set(0, 0.12, -11.3); scene.add(strip);
  /* növények */
  const leafM = new THREE.MeshStandardMaterial({ color: 0x2fa36b, roughness: 0.8, flatShading: true });
  const potM = new THREE.MeshStandardMaterial({ color: 0x2a3a78, roughness: 0.7 });
  [[-21.5, -7.5], [-8.7, -7.2], [2.9, -7.6], [14.6, -7.2], [22.4, -7.5], [-14.4, 8], [20.5, 7.5]].forEach(([px, pz]) => {
    const g = new THREE.Group(); g.position.set(px, 0, pz);
    const pot = new THREE.Mesh(new THREE.CylinderGeometry(0.7, 0.5, 0.9, 10), potM); pot.position.y = 0.45; pot.castShadow = true; g.add(pot);
    for (let i = 0; i < 6; i++) {
      const l = new THREE.Mesh(new THREE.ConeGeometry(0.28, 1.9 + (i % 3) * 0.45, 5), leafM);
      const a = (i / 6) * Math.PI * 2; l.position.set(Math.cos(a) * 0.32, 1.7, Math.sin(a) * 0.32); l.rotation.set(Math.sin(a) * 0.35, 0, -Math.cos(a) * 0.35); l.castShadow = true; g.add(l);
    }
    scene.add(g);
  });
}

/* futószalag: sötét cső + rajta futó fényes szaggatott jelzés */
let flowTex = null;
{
  const pts = STATIONS.slice(0, 5).map((s) => new THREE.Vector3(s.x, 0.07, s.z));
  const curve = new THREE.CatmullRomCurve3(pts, false, "catmullrom", 0.5);
  scene.add(new THREE.Mesh(new THREE.TubeGeometry(curve, 160, 0.1, 8, false), new THREE.MeshBasicMaterial({ color: 0x1f2f66 })));
  flowTex = canvasTex(128, 16, (g, w, h) => {
    const gr = g.createLinearGradient(0, 0, w * 0.5, 0);
    gr.addColorStop(0, "rgba(120,170,255,0)"); gr.addColorStop(1, "rgba(160,200,255,1)");
    g.fillStyle = gr; g.fillRect(0, 0, w * 0.5, h);
  });
  flowTex.wrapS = THREE.RepeatWrapping; flowTex.repeat.set(46, 1);
  scene.add(new THREE.Mesh(new THREE.TubeGeometry(curve, 160, 0.115, 8, false),
    new THREE.MeshBasicMaterial({ map: flowTex, transparent: true, blending: THREE.AdditiveBlending, depthWrite: false, opacity: 0.85 })));
}

/* mellékszalagok: Agy ↔ Válaszíró (tervet ad, ellenőriz), Válaszok → Válaszíró, Agy → Kérdések */
let flowTex2 = null;
{
  flowTex2 = canvasTex(128, 16, (g, w, h) => {
    const gr = g.createLinearGradient(0, 0, w * 0.5, 0);
    gr.addColorStop(0, "rgba(255,255,255,0)"); gr.addColorStop(1, "rgba(255,255,255,1)");
    g.fillStyle = gr; g.fillRect(0, 0, w * 0.5, h);
  });
  flowTex2.wrapS = THREE.RepeatWrapping; flowTex2.repeat.set(14, 1);
  const link = (a, b, col, via) => {
    const p = byId[a], q = byId[b];
    const mid = via ? new THREE.Vector3(via[0], 0.07, via[1]) : new THREE.Vector3((p.x + q.x) / 2, 0.07, (p.z + q.z) / 2);
    const curve = new THREE.CatmullRomCurve3([new THREE.Vector3(p.x, 0.07, p.z), mid, new THREE.Vector3(q.x, 0.07, q.z)]);
    scene.add(new THREE.Mesh(new THREE.TubeGeometry(curve, 60, 0.17, 8, false), new THREE.MeshBasicMaterial({ color: 0x2a3d85 })));
    scene.add(new THREE.Mesh(new THREE.TubeGeometry(curve, 60, 0.19, 8, false),
      new THREE.MeshBasicMaterial({ map: flowTex2, color: col, transparent: true, blending: THREE.AdditiveBlending, depthWrite: false, opacity: 0.9 })));
  };
  // Agy a központ: az email-kereső után felágazás az íróhoz (fel) és a válaszíróhoz (le), a végén mindkettő a küldőbe fut össze, onnan a postára, a posta vissza az Agyra
  link("agy", "writer", 0xff9a50, [4.9, -3.2]); link("agy", "replyw", 0xff9ac8, [4.9, 2.6]);
  link("writer", "sender", 0x2fd6a8, [11.7, -2.9]); link("replyw", "sender", 0xff9ac8, [11.7, 3.0]);
  link("sender", "inbox", 0x2fd6a8, [16.2, 0.2]); link("inbox", "agy", 0x62f0ff, [10.8, -8.6]); 
}

/* lebegő por */
const dust = (() => {
  const N = 170, pos = new Float32Array(N * 3), col = new Float32Array(N * 3);
  for (let i = 0; i < N; i++) {
    pos[i * 3] = (Math.random() - 0.5) * 52; pos[i * 3 + 1] = Math.random() * 8 + 0.3; pos[i * 3 + 2] = (Math.random() - 0.5) * 18;
    const c = new THREE.Color().setHSL(0.58 + Math.random() * 0.12, 0.8, 0.7); col.set([c.r, c.g, c.b], i * 3);
  }
  const g = new THREE.BufferGeometry();
  g.setAttribute("position", new THREE.BufferAttribute(pos, 3)); g.setAttribute("color", new THREE.BufferAttribute(col, 3));
  const p = new THREE.Points(g, new THREE.PointsMaterial({ map: glowTex, size: 0.32, vertexColors: true, transparent: true, opacity: 0.55, blending: THREE.AdditiveBlending, depthWrite: false }));
  scene.add(p); return { p, pos, N };
})();

/* szikrák (találat, döntés, nyomvonal) */
const SPARKS = [];
for (let i = 0; i < 180; i++) {
  const sp = new THREE.Sprite(glowMat(0xffffff, 0)); sp.visible = false; scene.add(sp);
  SPARKS.push({ sp, vx: 0, vy: 0, vz: 0, life: 0, max: 1, size: 0.3, g: 0, on: false });
}
let sparkCursor = 0;
function spark(p, color, n = 8, speed = 2.5, size = 0.35, life = 0.8, gravity = 3) {
  if (REDUCED) n = Math.min(n, 2);
  for (let i = 0; i < n; i++) {
    const s = SPARKS[sparkCursor++ % SPARKS.length];
    s.on = true; s.sp.visible = true; s.sp.material.color.setHex(color);
    s.sp.position.copy(p);
    const a = Math.random() * Math.PI * 2, e = Math.random() * Math.PI - Math.PI / 2, v = speed * (0.4 + Math.random() * 0.8);
    s.vx = Math.cos(a) * Math.cos(e) * v; s.vy = Math.sin(e) * v * 0.9 + speed * 0.3; s.vz = Math.sin(a) * Math.cos(e) * v;
    s.life = s.max = life * (0.7 + Math.random() * 0.6); s.size = size * (0.6 + Math.random() * 0.8); s.g = gravity;
  }
}

/* szöveges címke-sprite (lead neve a tokenen) */
function labelSprite(text, color) {
  const tex = canvasTex(384, 72, (g) => {
    g.font = "700 30px 'Segoe UI', sans-serif";
    const t = text.length > 22 ? text.slice(0, 21) + "…" : text;
    const w = Math.min(372, g.measureText(t).width + 30), x = (384 - w) / 2, y = 6, h = 60, r = 20;
    g.fillStyle = "rgba(8,14,32,.9)"; g.strokeStyle = color; g.lineWidth = 3;
    g.beginPath(); g.moveTo(x + r, y); g.arcTo(x + w, y, x + w, y + h, r); g.arcTo(x + w, y + h, x, y + h, r); g.arcTo(x, y + h, x, y, r); g.arcTo(x, y, x + w, y, r); g.closePath(); g.fill(); g.stroke();
    g.fillStyle = "#eaf0ff"; g.textAlign = "center"; g.textBaseline = "middle"; g.fillText(t, 192, 37);
  });
  const sp = new THREE.Sprite(new THREE.SpriteMaterial({ map: tex, depthTest: false, transparent: true }));
  sp.scale.set(3.3, 0.62, 1); sp.renderOrder = 20; return sp;
}

/* ================= ügynök-modellek ================= */
function latheProfile(r, h, n = 10) {
  const s = Math.max(0, h - 2 * r), pts = [new THREE.Vector2(0.001, 0)];
  for (let i = 0; i <= n; i++) { const a = -Math.PI / 2 + (i / n) * (Math.PI / 2); pts.push(new THREE.Vector2(Math.cos(a) * r, r + Math.sin(a) * r)); }
  pts.push(new THREE.Vector2(r, r + s));
  for (let i = 1; i <= n; i++) { const a = (i / n) * (Math.PI / 2); pts.push(new THREE.Vector2(Math.cos(a) * r, r + s + Math.sin(a) * r)); }
  return pts;
}
const capsule = (r, h, seg = 28) => new THREE.LatheGeometry(latheProfile(r, h), seg);
const agents = {};

function makeRobot(color) {
  const g = new THREE.Group(), P = {};
  const base = new THREE.Mesh(new THREE.CylinderGeometry(1.3, 1.45, 0.22, 40), mat(0x16224d, 0, { metalness: 0.5, roughness: 0.4 }));
  base.position.y = 0.11; g.add(base);
  const ringE = new THREE.Mesh(new THREE.TorusGeometry(1.37, 0.04, 8, 64), mat(color, 1.1)); ringE.rotation.x = Math.PI / 2; ringE.position.y = 0.23; g.add(ringE);
  P.ringE = ringE;
  const body = new THREE.Mesh(capsule(0.62, 1.5), mat(color, 0.1, { roughness: 0.4, metalness: 0.25 }));
  body.position.y = 0.25; g.add(body); P.body = body;
  /* irodista külső: ing-gallér, nyakkendő, névkitűző */
  const tieColor = new THREE.Color(color).multiplyScalar(0.55);
  const collar = new THREE.Mesh(new THREE.TorusGeometry(0.55, 0.07, 8, 28), mat(0xf4f7ff, 0, { roughness: 0.6 })); collar.rotation.x = Math.PI / 2; collar.position.y = 1.6; g.add(collar);
  const tie = new THREE.Mesh(new THREE.ConeGeometry(0.16, 0.62, 4), mat(tieColor.getHex(), 0.25)); tie.rotation.x = Math.PI; tie.position.set(0, 1.18, 0.62); tie.scale.z = 0.35; g.add(tie);
  const knot = new THREE.Mesh(new THREE.SphereGeometry(0.1, 12, 8), mat(tieColor.getHex(), 0.25)); knot.position.set(0, 1.52, 0.6); knot.scale.set(1, 0.8, 0.6); g.add(knot);
  const chest = new THREE.Mesh(new THREE.CircleGeometry(0.1, 20), new THREE.MeshBasicMaterial({ color: 0xffffff }));
  chest.position.set(-0.34, 1.2, 0.58); chest.rotation.y = -0.4; g.add(chest); P.chest = chest;
  const head = new THREE.Group(); head.position.y = 2.2;
  const skull = new THREE.Mesh(new THREE.SphereGeometry(0.62, 32, 22), mat(0xe9efff, 0, { roughness: 0.3, metalness: 0.1 })); skull.scale.set(1.08, 0.9, 0.98); head.add(skull);
  const visor = new THREE.Mesh(new THREE.SphereGeometry(0.5, 28, 18), mat(0x0a1130, 0, { roughness: 0.15, metalness: 0.6 })); visor.scale.set(0.9, 0.62, 0.55); visor.position.set(0, 0.03, 0.36); head.add(visor);
  const eyeM = new THREE.MeshBasicMaterial({ color });
  const e1 = new THREE.Mesh(new THREE.SphereGeometry(0.085, 14, 10), eyeM); e1.scale.set(1, 1.5, 0.5); e1.position.set(-0.2, 0.05, 0.62);
  const e2 = e1.clone(); e2.position.x = 0.2; head.add(e1, e2); P.eyes = [e1, e2];
  const glassM = mat(0xdfe8ff, 0.35, { roughness: 0.3 });                        // szemüveg
  [-0.2, 0.2].forEach((gx) => { const r = new THREE.Mesh(new THREE.TorusGeometry(0.15, 0.02, 8, 24), glassM); r.position.set(gx, 0.05, 0.66); head.add(r); });
  const bridge = new THREE.Mesh(new THREE.CylinderGeometry(0.015, 0.015, 0.12, 6), glassM); bridge.rotation.z = Math.PI / 2; bridge.position.set(0, 0.07, 0.66); head.add(bridge);
  [-1, 1].forEach((s) => { const ear = new THREE.Mesh(new THREE.CylinderGeometry(0.17, 0.17, 0.14, 18), mat(color, 0.5)); ear.rotation.z = Math.PI / 2; ear.position.set(s * 0.66, 0, 0); head.add(ear); });
  const ant = new THREE.Mesh(new THREE.CylinderGeometry(0.03, 0.03, 0.42, 6), mat(0xcfd9f5)); ant.position.y = 0.72; head.add(ant);
  const bulb = new THREE.Mesh(new THREE.SphereGeometry(0.1, 14, 10), new THREE.MeshBasicMaterial({ color })); bulb.position.y = 0.97; head.add(bulb); P.bulb = bulb;
  g.add(head); P.head = head;
  P.arms = [-1, 1].map((s) => {
    const a = new THREE.Group(); a.position.set(s * 0.78, 1.55, 0);
    const geo = capsule(0.15, 0.9, 14); geo.translate(0, -0.9, 0);
    a.add(new THREE.Mesh(geo, mat(0xcfd9f5, 0, { roughness: 0.35 }))); g.add(a); a.userData.side = s; return a;
  });
  return { g, P };
}

function drawHolo(A) {
  const c = A.P.holoCtx; if (!c) return;
  const w = 256, h = 160, now = performance.now(), work = A.work > 0.3, st = A.holoState || { kind: "idle" };
  if (!st.t) st.t = now;
  c.clearRect(0, 0, w, h);
  c.fillStyle = "rgba(10,16,40,.78)"; c.fillRect(0, 0, w, h);
  const col = st.kind === "found" ? "#35d07f" : st.kind === "none" ? "#ff6a7a" : "#ffc83a";
  c.strokeStyle = col; c.lineWidth = 3; c.strokeRect(2, 2, w - 4, h - 4);
  c.fillStyle = col; c.font = "700 15px 'Segoe UI', sans-serif"; c.textAlign = "left"; c.textBaseline = "alphabetic";
  c.fillText("EMAIL-KERESŐ", 12, 24);
  c.fillStyle = "rgba(255,255,255,.18)"; c.fillRect(12, 32, w - 24, 2);
  c.fillStyle = "#eaf0ff"; c.font = "600 17px 'Segoe UI', sans-serif";
  const name = (st.name || "").slice(0, 24);
  if (st.kind === "found") {
    c.fillText(name, 12, 62);
    c.fillStyle = "#35d07f"; c.font = "800 34px 'Segoe UI', sans-serif"; c.fillText("✓", 12, 112);
    c.fillStyle = "#eaf0ff"; c.font = "600 14px 'Segoe UI', sans-serif";
    const em = st.email || ""; c.fillText(em.length > 26 ? em.slice(0, 25) + "…" : em, 52, 104);
    c.fillStyle = "#8ea0c9"; c.font = "12px 'Segoe UI', sans-serif"; c.fillText("megtaláltam, mehet az író", 52, 126);
  } else if (st.kind === "none") {
    c.fillText(name, 12, 62);
    c.fillStyle = "#ff6a7a"; c.font = "800 34px 'Segoe UI', sans-serif"; c.fillText("✗", 12, 112);
    c.fillStyle = "#eaf0ff"; c.font = "600 14px 'Segoe UI', sans-serif"; c.fillText("nincs email cím", 52, 104);
    c.fillStyle = "#8ea0c9"; c.font = "12px 'Segoe UI', sans-serif"; c.fillText("a NINCS EMAIL kukába kerül", 52, 126);
  } else if (work) {
    if (name) c.fillText(name, 12, 62);
    c.fillStyle = "#8ea0c9"; c.font = "13px 'Segoe UI', sans-serif";
    c.fillText("címet keresek" + ".".repeat(1 + (Math.floor(now / 380) % 3)), 12, 92);
    const px = 12 + ((now / 700) % 1) * (w - 24);                      // pásztázó sáv
    const g = c.createLinearGradient(px - 28, 0, px + 28, 0); g.addColorStop(0, "rgba(255,200,60,0)"); g.addColorStop(0.5, "rgba(255,200,60,.85)"); g.addColorStop(1, "rgba(255,200,60,0)");
    c.fillStyle = g; c.fillRect(px - 28, 104, 56, 8);
    c.fillStyle = "rgba(255,255,255,.12)"; c.fillRect(12, 104, w - 24, 8);
    c.fillStyle = g; c.fillRect(px - 28, 104, 56, 8);
  } else {
    c.fillStyle = "#8ea0c9"; c.font = "14px 'Segoe UI', sans-serif";
    c.fillText(window.__searchRunning ? "a lead-keresés után indul" : "nincs kosárban lead / nincs keresés", 12, 70);
  }
  A.P.holoTex.needsUpdate = true;
}

function glowDisc(color, size) {
  const m = new THREE.Mesh(new THREE.CircleGeometry(size, 40), new THREE.MeshBasicMaterial({ map: glowTex, color, transparent: true, blending: THREE.AdditiveBlending, depthWrite: false, opacity: 0.5 }));
  m.rotation.x = -Math.PI / 2; m.position.y = 0.03; return m;
}

function buildAgent(st) {
  const A = { st, pos: new THREE.Vector3(st.x, 0, st.z), work: 0, pulse: 0, workUntil: 0, P: {}, id: st.id };
  const g = new THREE.Group();
  const disc = glowDisc(st.color, 3.6); g.add(disc); A.disc = disc;
  const ring = new THREE.Mesh(new THREE.RingGeometry(1.5, 1.82, 64), new THREE.MeshBasicMaterial({ color: st.color, transparent: true, opacity: 0, side: THREE.DoubleSide, blending: THREE.AdditiveBlending, depthWrite: false }));
  ring.rotation.x = -Math.PI / 2; ring.position.y = 0.06; g.add(ring); A.ring = ring;
  let body = new THREE.Group();
  if (st.id === "db") {
    for (let i = 0; i < 3; i++) {
      const d = new THREE.Mesh(new THREE.CylinderGeometry(1.25 - i * 0.1, 1.25 - i * 0.1, 0.55, 28), mat(0x5d6f9e, 0.08, { metalness: 0.55, roughness: 0.35 }));
      d.position.y = 0.5 + i * 0.72; body.add(d);
      const band = new THREE.Mesh(new THREE.TorusGeometry(1.26 - i * 0.1, 0.035, 8, 40), mat(st.color, 1.2)); band.rotation.x = Math.PI / 2; band.position.y = 0.5 + i * 0.72 + 0.12; body.add(band);
    }
    const orbit = new THREE.Group(); orbit.position.y = 3.1;
    for (let i = 0; i < 7; i++) { const c = new THREE.Mesh(new THREE.BoxGeometry(0.26, 0.26, 0.26), mat(0xaec3ff, 0.9)); const a = (i / 7) * Math.PI * 2; c.position.set(Math.cos(a) * 1.35, Math.sin(i) * 0.18, Math.sin(a) * 1.35); orbit.add(c); }
    body.add(orbit); A.P.orbit = orbit;
  } else if (st.id === "inbox") {
    const post = new THREE.Mesh(new THREE.CylinderGeometry(0.12, 0.16, 1.6, 10), mat(0x6b7aa3)); post.position.y = 0.9; body.add(post);
    const box = new THREE.Mesh(new THREE.BoxGeometry(2.1, 1.1, 1.3), mat(st.color, 0.15)); box.position.y = 2.1; body.add(box);
    const arch = new THREE.Mesh(new THREE.CylinderGeometry(0.65, 0.65, 2.1, 20, 1, false, 0, Math.PI), mat(st.color, 0.15)); arch.rotation.z = Math.PI / 2; arch.rotation.y = Math.PI / 2; arch.position.y = 2.65; body.add(arch);
    const slot = new THREE.Mesh(new THREE.BoxGeometry(1.3, 0.06, 0.05), new THREE.MeshBasicMaterial({ color: 0x1a0a14 })); slot.position.set(0, 2.2, 0.66); body.add(slot);
    const flag = new THREE.Group(); flag.position.set(1.1, 2.3, 0);
    const pole = new THREE.Mesh(new THREE.BoxGeometry(0.08, 0.95, 0.08), mat(0xdfe8ff)); pole.position.y = 0.47; flag.add(pole);
    const cloth = new THREE.Mesh(new THREE.BoxGeometry(0.55, 0.32, 0.06), mat(0xffd1e5, 0.7)); cloth.position.set(0.28, 0.8, 0); flag.add(cloth);
    flag.rotation.z = -1.35; body.add(flag); A.P.flag = flag;
    const pb = new THREE.Mesh(new THREE.CylinderGeometry(1.3, 1.45, 0.22, 40), mat(0x16224d, 0, { metalness: 0.5, roughness: 0.4 })); pb.position.y = 0.11; body.add(pb);
  } else if (st.id === "basket") {
    const wick = mat(0xc98a4a, 0.1, { side: THREE.DoubleSide, roughness: 0.95, metalness: 0 });
    const bk = new THREE.Mesh(new THREE.CylinderGeometry(1.05, 0.8, 0.95, 28, 1, true), wick); bk.position.y = 0.55; body.add(bk);
    [0.25, 0.55, 0.85].forEach((y, i) => { const r = new THREE.Mesh(new THREE.TorusGeometry(0.88 + i * 0.07, 0.025, 6, 32), mat(0x8a5a2a)); r.rotation.x = Math.PI / 2; r.position.y = y + 0.1; body.add(r); });
    const bottom = new THREE.Mesh(new THREE.CircleGeometry(0.8, 28), mat(0x8a5a2a)); bottom.rotation.x = -Math.PI / 2; bottom.position.y = 0.08; body.add(bottom);
    const rimT = new THREE.Mesh(new THREE.TorusGeometry(1.05, 0.06, 8, 36), mat(st.color, 0.9)); rimT.rotation.x = Math.PI / 2; rimT.position.y = 1.02; body.add(rimT);
    const handle = new THREE.Mesh(new THREE.TorusGeometry(1.0, 0.05, 8, 28, Math.PI), mat(0x8a5a2a)); handle.position.y = 1.0; body.add(handle);
    A.P.cubes = [];
    for (let i = 0; i < 14; i++) {
      const c = new THREE.Mesh(new THREE.BoxGeometry(0.34, 0.34, 0.34), mat(0x7fe3a6, 0.55));
      const a = (i % 7) / 7 * Math.PI * 2 + (i > 6 ? 0.4 : 0), r = i > 6 ? 0.28 : 0.55;
      c.position.set(Math.cos(a) * r, 0.72 + (i > 6 ? 0.34 : 0), Math.sin(a) * r); c.rotation.set(0.2 * i, 0.5 * i, 0); c.visible = false; body.add(c); A.P.cubes.push(c);
    }
  } else if (st.id === "bin" || st.id === "nomail" || st.id === "asks") {
    const b = new THREE.Mesh(new THREE.CylinderGeometry(1.0, 0.76, 1.3, 24, 1, true), mat(st.color, 0.22, { side: THREE.DoubleSide, transparent: true, opacity: 0.85 })); b.position.y = 0.65; body.add(b);
    const rimT = new THREE.Mesh(new THREE.TorusGeometry(1.0, 0.045, 8, 40), mat(st.color, 1.2)); rimT.rotation.x = Math.PI / 2; rimT.position.y = 1.3; body.add(rimT);
    const bottom = new THREE.Mesh(new THREE.CircleGeometry(0.76, 24), mat(0x3a1620)); bottom.rotation.x = -Math.PI / 2; bottom.position.y = 0.04; body.add(bottom);
  } else {
    const { g: rg, P } = makeRobot(st.color); body = rg; A.P = P;
    if (st.id === "finder") {
      const hold = new THREE.Group(); hold.position.y = 1.7;
      const mag = new THREE.Group(); mag.position.set(1.75, 0, 0);
      mag.add(new THREE.Mesh(new THREE.TorusGeometry(0.46, 0.07, 10, 28), mat(0xdfe8ff, 0.2)));
      mag.add(new THREE.Mesh(new THREE.CircleGeometry(0.44, 24), new THREE.MeshBasicMaterial({ color: st.color, transparent: true, opacity: 0.3, side: THREE.DoubleSide })));
      const hd = new THREE.Mesh(new THREE.CylinderGeometry(0.065, 0.065, 0.62, 8), mat(0xdfe8ff)); hd.position.set(0.32, -0.55, 0); hd.rotation.z = -0.6; mag.add(hd);
      hold.add(mag); body.add(hold); A.P.mag = hold;
      const radar = new THREE.Mesh(new THREE.TorusGeometry(0.95, 0.03, 8, 40), mat(st.color, 1)); radar.rotation.x = Math.PI / 2; radar.position.y = 3.35; body.add(radar); A.P.radar = radar;
    } else if (st.id === "qual") {
      const sc = new THREE.Group(); sc.position.y = 3.55;
      const post = new THREE.Mesh(new THREE.CylinderGeometry(0.05, 0.05, 0.75, 8), mat(0xdfe8ff)); post.position.y = -0.37; sc.add(post);
      const beam = new THREE.Group();
      beam.add(new THREE.Mesh(new THREE.BoxGeometry(2.4, 0.08, 0.08), mat(0xdfe8ff)));
      [-1, 1].forEach((s) => {
        const pan = new THREE.Mesh(new THREE.CylinderGeometry(0.42, 0.42, 0.07, 20), mat(st.color, 0.5)); pan.position.set(s * 1.15, -0.55, 0); beam.add(pan);
        const geo = new THREE.BufferGeometry().setFromPoints([new THREE.Vector3(s * 1.15, 0, 0), new THREE.Vector3(s * 1.15, -0.55, 0)]);
        beam.add(new THREE.Line(geo, new THREE.LineBasicMaterial({ color: 0xaab8e0 })));
      });
      sc.add(beam); body.add(sc); A.P.beam = beam; A.P.tilt = 0; A.P.tiltTarget = 0;
    } else if (st.id === "enrich") {
      /* holografikus kereső-kijelző: csak valódi adatot mutat (a lead nevét, a talált címet), kitalált címet soha */
      const hc = document.createElement("canvas"); hc.width = 256; hc.height = 160;
      const htex = new THREE.CanvasTexture(hc); htex.anisotropy = 4;
      const holo = new THREE.Mesh(new THREE.PlaneGeometry(2.2, 1.375), new THREE.MeshBasicMaterial({ map: htex, transparent: true, side: THREE.DoubleSide, depthWrite: false }));
      holo.position.set(2.1, 2.5, 0.3); holo.rotation.y = -0.4; body.add(holo);
      A.P.holo = holo; A.P.holoCtx = hc.getContext("2d"); A.P.holoTex = htex;
      const base = new THREE.Mesh(new THREE.CylinderGeometry(0.22, 0.3, 0.12, 16), mat(0xffc83a, 0.8)); base.position.set(2.0, 1.35, 0.25); body.add(base);
      const beam = new THREE.Mesh(new THREE.ConeGeometry(0.34, 0.9, 16, 1, true), new THREE.MeshBasicMaterial({ color: 0xffc83a, transparent: true, opacity: 0.18, blending: THREE.AdditiveBlending, depthWrite: false, side: THREE.DoubleSide }));
      beam.position.set(2.0, 1.85, 0.25); body.add(beam);
      const at = labelSprite("@", "#ffc83a"); at.scale.set(1.4, 0.55, 1); at.position.y = 3.7; body.add(at); A.P.at = at;
      const key = new THREE.Mesh(new THREE.TorusGeometry(0.3, 0.075, 8, 16), mat(0xffc83a, 0.7)); key.position.set(1.5, 1.8, 0); body.add(key); A.P.key = key;
    } else if (st.id === "writer" || st.id === "replyw") {
      const desk = new THREE.Mesh(new THREE.BoxGeometry(2.3, 0.14, 1.3), mat(0x3a4a7a, 0, { metalness: 0.3 })); desk.position.set(0, 1.12, 1.35); body.add(desk);
      const legs = new THREE.Mesh(new THREE.BoxGeometry(2.0, 1.0, 1.0), mat(0x24315e)); legs.position.set(0, 0.55, 1.35); body.add(legs);
      const paper = new THREE.Mesh(new THREE.PlaneGeometry(1.05, 0.8), new THREE.MeshBasicMaterial({ color: 0xffffff, side: THREE.DoubleSide })); paper.rotation.x = -Math.PI / 2; paper.position.set(0, 1.2, 1.35); body.add(paper);
      A.P.lines = [0, 1, 2, 3].map((i) => { const l = new THREE.Mesh(new THREE.PlaneGeometry(0.8, 0.03), new THREE.MeshBasicMaterial({ color: 0xff7a1a })); l.rotation.x = -Math.PI / 2; l.position.set(0, 1.21, 1.18 + i * 0.12); l.scale.x = 0.001; body.add(l); return l; });
      const pen = new THREE.Mesh(new THREE.CylinderGeometry(0.03, 0.03, 0.62, 6), mat(st.color, 0.8)); pen.position.set(0, 1.5, 1.35); pen.rotation.z = 0.5; body.add(pen); A.P.pen = pen;
    } else if (st.id === "agy") {
      /* az Agy: glória a feje fölött, és egy lebegő ellenőrző lap, amelyen a döntése látszik (✓ jóváhagyva, ↻ újra, ? kérdez) */
      const board = new THREE.Group(); board.position.set(1.95, 2.6, 0.45);
      board.add(new THREE.Mesh(new THREE.BoxGeometry(1.3, 1.65, 0.08), mat(0xf4f7ff, 0.12)));
      const mark = new THREE.Mesh(new THREE.PlaneGeometry(1.0, 1.0), new THREE.MeshBasicMaterial({ transparent: true, depthWrite: false })); mark.position.z = 0.06; board.add(mark);
      [-0.45, -0.62].forEach((y, i) => { const l = new THREE.Mesh(new THREE.PlaneGeometry(0.9 - i * 0.3, 0.05), new THREE.MeshBasicMaterial({ color: 0x9aa9d6 })); l.position.set(-0.0 - i * 0.15, y - 0.12, 0.05); board.add(l); });
      body.add(board); A.P.board = board; A.P.mark = mark;
      const halo = new THREE.Mesh(new THREE.TorusGeometry(0.72, 0.045, 8, 48), mat(st.color, 1.2)); halo.rotation.x = Math.PI / 2; halo.position.y = 3.4; body.add(halo); A.P.halo = halo;
    } else if (st.id === "sender") {
      /* levélágyú az ügynök MELLETT, állványon (nem lóg bele a fejébe): a cső ferdén felfelé néz */
      const dir = new THREE.Vector3(Math.sin(0.95), Math.cos(0.95), 0).normalize();           // a cső iránya
      const centre = new THREE.Vector3(2.75, 1.55, 0.1), len = 1.5;
      const launcher = new THREE.Group(); launcher.position.copy(centre);
      const tube = new THREE.Mesh(new THREE.CylinderGeometry(0.26, 0.36, len, 18), mat(0x1f8f78, 0.25, { metalness: 0.4 })); tube.rotation.z = -0.95; launcher.add(tube);
      const band = new THREE.Mesh(new THREE.TorusGeometry(0.31, 0.035, 8, 24), mat(0x0e5a49, 0.2)); band.position.copy(dir.clone().multiplyScalar(-0.2)); band.quaternion.setFromUnitVectors(new THREE.Vector3(0, 0, 1), dir); launcher.add(band);
      const mouth = new THREE.Mesh(new THREE.TorusGeometry(0.27, 0.045, 8, 24), mat(st.color, 1.3)); mouth.position.copy(dir.clone().multiplyScalar(len / 2)); mouth.quaternion.setFromUnitVectors(new THREE.Vector3(0, 0, 1), dir); launcher.add(mouth);
      const base = new THREE.Mesh(new THREE.CylinderGeometry(0.55, 0.65, 0.2, 20), mat(0x16224d, 0, { metalness: 0.5, roughness: 0.4 })); base.position.set(2.45, 0.1, 0.1); body.add(base);
      const leg = new THREE.Mesh(new THREE.CylinderGeometry(0.1, 0.14, 1.0, 10), mat(0x24315e)); leg.position.set(2.5, 0.65, 0.1); body.add(leg);
      body.add(launcher); A.P.tube = launcher;
      A.mouthWorld = centre.clone().add(dir.clone().multiplyScalar(len / 2));          // innen indul a levél
    }
  }
  g.add(body);
  /* munkaállomás: monitor az asztalnál az ügynök mögött (a kijelző akkor világít jobban, ha dolgozik) */
  if (A.P.head) {
    const mon = new THREE.Group(); mon.position.set(0, 0, -2.3);
    const frame = new THREE.Mesh(new THREE.BoxGeometry(2.7, 1.55, 0.12), mat(0x0e1738, 0, { metalness: 0.5, roughness: 0.4 })); frame.position.y = 2.35; mon.add(frame);
    const stand = new THREE.Mesh(new THREE.CylinderGeometry(0.1, 0.2, 0.9, 8), mat(0x0e1738)); stand.position.y = 1.2; mon.add(stand);
    const foot = new THREE.Mesh(new THREE.CylinderGeometry(0.6, 0.65, 0.08, 20), mat(0x0e1738)); foot.position.y = 0.72; mon.add(foot);
    const desk = new THREE.Mesh(new THREE.BoxGeometry(3.4, 0.14, 1.5), mat(0x22306b, 0, { metalness: 0.2 })); desk.position.set(0, 0.66, 0.1); mon.add(desk);
    const legs = new THREE.Mesh(new THREE.BoxGeometry(3.0, 0.66, 1.2), mat(0x141d46)); legs.position.set(0, 0.33, 0.1); mon.add(legs);
    const tex = canvasTex(256, 140, (c, w, h) => {
      c.fillStyle = "#050a1c"; c.fillRect(0, 0, w, h);
      let sd = st.x * 13 + 5; const r = () => (sd = (sd * 16807) % 2147483647) / 2147483647;
      for (let y = 12; y < h - 8; y += 14) { const len = 40 + r() * (w - 90); c.fillStyle = hex(st.color); c.globalAlpha = 0.35 + r() * 0.5; c.fillRect(14, y, len, 5); }
      c.globalAlpha = 1;
    });
    A.screen = new THREE.Mesh(new THREE.PlaneGeometry(2.5, 1.35), new THREE.MeshBasicMaterial({ map: tex, color: 0x555555 }));
    A.screen.position.set(0, 2.35, 0.07); mon.add(A.screen);
    body.parent.add(mon);
  }
  /* függőlámpa fénykúppal az állomás fölött */
  if (st.id !== "bin" && st.id !== "nomail" && st.id !== "asks") {
    const lamp = new THREE.Group(); lamp.position.y = 8.4;
    lamp.add(new THREE.Mesh(new THREE.CylinderGeometry(0.03, 0.03, 4, 6), mat(0x35457f)));
    lamp.children[0].position.y = 2;
    const shade = new THREE.Mesh(new THREE.ConeGeometry(1.0, 0.7, 24, 1, true), mat(0x1b2a63, 0.15, { side: THREE.DoubleSide })); shade.position.y = -0.1; lamp.add(shade);
    const bulbL = new THREE.Mesh(new THREE.SphereGeometry(0.22, 12, 8), new THREE.MeshBasicMaterial({ color: st.color })); bulbL.position.y = -0.35; lamp.add(bulbL);
    const beam = new THREE.Mesh(new THREE.ConeGeometry(2.6, 8.2, 36, 1, true), new THREE.MeshBasicMaterial({ color: st.color, transparent: true, opacity: 0.05, blending: THREE.AdditiveBlending, depthWrite: false, side: THREE.DoubleSide }));
    beam.position.y = -4.4; lamp.add(beam);   // 180 fokkal megfordítva: a csúcsa a lámpánál, az alja (a tölcsér szája) a padlón
    A.lampBeam = beam; g.add(lamp);
  }
  g.traverse((o) => { if (o.isMesh && o.material && o.material.isMeshStandardMaterial) { o.castShadow = true; } });
  g.position.copy(A.pos); g.scale.setScalar(1.12);
  scene.add(g);
  A.group = g;
  A.light = new THREE.PointLight(st.color, 0, 9, 2); A.light.position.set(st.x, 3, st.z + 1.2); scene.add(A.light);
  agents[st.id] = A;
  return A;
}
ALL.forEach(buildAgent);
setTimeout(() => { try { agyMark('idle'); } catch (_) {} }, 0);

/* ================= buborékok, feliratok ================= */
const bubblesEl = $("#bubbles");
const ui = {};
ALL.forEach((s, i) => {
  const b = document.createElement("div");
  b.className = "bub"; b.style.setProperty("--c", hex(s.color));
  b.innerHTML = `<div class="in"><b>${s.name}</b><span></span><i class="ln"></i></div>`;
  bubblesEl.appendChild(b);
  const l = document.createElement("div");
  l.className = "slabel"; l.style.setProperty("--c", hex(s.color));
  l.innerHTML = `<b>${s.name}</b><i>${s.role}</i>`;
  bubblesEl.appendChild(l);
  ui[s.id] = { b, l, inn: b.querySelector(".in"), span: b.querySelector("span"), ln: b.querySelector(".ln"), lab: l.querySelector("i"),
    hideAt: 0, typing: null, fn: null, w: 226, h: 60, x: 0, y: 0, init: false, order: i };
});
function measureBubble(u) { u.w = u.b.offsetWidth || 226; u.h = u.inn.offsetHeight || 60; }

function say(id, what, ms = 5200, typed = false) {
  const u = ui[id]; if (!u) return;
  u.fn = typeof what === "function" ? what : null;
  let text = String(u.fn ? u.fn() : what || "");
  if (text.length > 190) text = text.slice(0, 188) + "…";
  u.span.textContent = text; measureBubble(u);
  u.b.classList.add("on");
  u.hideAt = performance.now() + ms;
  if (typed && !REDUCED) { u.typing = { text, t0: performance.now(), dur: clamp(300 + text.length * 16, 400, 1500) }; u.span.textContent = ""; }
  else u.typing = null;
}
dynamic.add(() => {
  for (const id in ui) { const u = ui[id]; if (u.fn && u.b.classList.contains("on") && !u.typing) { let t = String(u.fn()); if (t.length > 190) t = t.slice(0, 188) + "…"; u.span.textContent = t; measureBubble(u); } }
});
function setWork(id, seconds, text) {
  const A = agents[id]; if (!A) return;
  A.workUntil = Math.max(A.workUntil, performance.now() + seconds * 1000);
  if (text) ui[id].lab.textContent = text;
}
function pulseAgent(id, color) {
  const A = agents[id]; if (!A) return;
  A.pulse = 1;
  spark(new THREE.Vector3(A.st.x, 2.6, A.st.z), color || A.st.color, 10, 2.6, 0.38, 0.9, 2);
}

/* ================= napló ================= */
const feedEl = $("#feed"), feedRows = [];
const clock = () => new Date().toLocaleTimeString("hu-HU", { hour12: false });
function feed(id, what, fresh = true) {
  const s = byId[id] || { name: id.toUpperCase(), color: 0xffffff };
  const row = document.createElement("div");
  row.className = "row" + (fresh ? " fresh" : ""); row.style.setProperty("--c", hex(s.color));
  const t = document.createElement("time"); t.textContent = clock();
  const d = document.createElement("div");
  const w = document.createElement("div"); w.className = "who"; w.textContent = s.name;
  const msg = document.createElement("div");
  const fn = typeof what === "function" ? what : null;
  msg.textContent = fn ? fn() : what;
  if (fn) { const upd = () => { if (row.isConnected) msg.textContent = fn(); else dynamic.delete(upd); }; dynamic.add(upd); }
  d.append(w, msg); row.append(t, d);
  feedEl.prepend(row); feedRows.push(row);
  while (feedRows.length > 250) feedRows.shift().remove();
}
function toast(text) {
  const t = $("#toast"); t.textContent = text; t.classList.add("on");
  clearTimeout(toast.h); toast.h = setTimeout(() => t.classList.remove("on"), 3200);
}
function termsText(t) {
  if (!t || typeof t !== "object") return huTerms(t);
  const p = [];
  if (t.title && t.title.length) p.push(Array.isArray(t.title) ? t.title.join(" ") : t.title);
  if (t.tag) p.push(t.tag); if (t.place) p.push(t.place); if (t.seniority) p.push(t.seniority);
  return huTerms(p.join(" · "));
}

/* ================= kártyák: kit talált, mit ír ================= */
const leadCard = $("#leadCard"), mailCard = $("#mailCard");
let leadCardFn = null, mailTyping = null, mailCardData = null;
const initials = (n) => (n || "?").split(/\s+/).filter(Boolean).slice(0, 2).map((w) => w[0].toUpperCase()).join("");
function showLead(l, verdict) {
  const col = verdict === "no" ? "#ff4d5e" : verdict === "ok" ? "#35d07f" : "#3aa0ff";
  const label = verdict === "no" ? "ELUTASÍTVA" : verdict === "ok" ? "MEGFELEL" : "TALÁLAT";
  leadCardFn = () => `<button class="sc-x" aria-label="Bezárás" title="Bezárás">&times;</button><div class="sc-h" style="--c:${col}"><div class="sc-av">${esc(initials(l.name))}</div><div class="sc-t"><b>${esc(l.name)}</b><span>${esc(hu(l.title))}${l.company ? " · " + esc(l.company) : ""}</span></div><div class="sc-k">${label}</div></div>${l.reason ? `<p>${esc(hu(l.reason))}</p>` : ""}`;
  leadCard.innerHTML = leadCardFn();
  leadCard.classList.remove("pop"); void leadCard.offsetWidth; leadCard.classList.add("show", "pop");
}
dynamic.add(() => { if (leadCardFn && leadCard.classList.contains("show")) leadCard.innerHTML = leadCardFn(); });
/* a kártyák jobb felső sarkában lévő × bezárja őket */
$("#spot").addEventListener("click", (e) => {
  const x = e.target.closest(".sc-x"); if (!x) return;
  const card = x.closest(".sc"); card.classList.remove("show", "pop");
  if (card === leadCard) leadCardFn = null;
  if (card === mailCard) { mailTyping = null; mailCardData = null; }
});
function showMail(kind, m) {
  const label = kind === "draft" ? "TERVEZET, ÍRÁS KÖZBEN" : kind === "sent" ? "ELKÜLDVE" : "VÁLASZ ÉRKEZETT";
  const col = kind === "reply" ? "#ff5fa2" : kind === "sent" ? "#2fd6a8" : "#ff7a1a";
  const who = kind === "reply" ? m.from : (m.to || m.email || m.name);
  const body = String(m.body || "").slice(0, 700);
  mailCardData = { kind, label, col, who, subject: m.subject || "(tárgy nélkül)", body };
  mailCard.innerHTML = `<button class="sc-x" aria-label="Bezárás" title="Bezárás">&times;</button><div class="sc-h" style="--c:${col}"><div class="sc-av">&#9993;</div><div class="sc-t"><b id="mcSubj"></b><span id="mcWho"></span></div><div class="sc-k" style="--c:${col}">${label}</div></div><p id="mcBody"></p><div class="sc-m" id="mcHu"></div>`;
  $("#mcSubj", mailCard).textContent = mailCardData.subject; $("#mcWho", mailCard).textContent = who || "";
  mailTyping = REDUCED ? null : { t0: performance.now(), dur: clamp(500 + body.length * 14, 700, 3200) };
  $("#mcBody", mailCard).textContent = REDUCED ? body : "";
  if (!REDUCED) $("#mcBody", mailCard).classList.add("caret");
  mailCard.classList.remove("pop"); void mailCard.offsetWidth; mailCard.classList.add("show", "pop");
  refreshMailHu();
}
function refreshMailHu() {
  if (!mailCardData || !mailCard.classList.contains("show")) return;
  const el = $("#mcHu", mailCard); if (!el) return;
  const b = mailCardData.body;
  if (!b) { el.textContent = ""; return; }
  const h = hu(b);
  el.innerHTML = h !== b ? "<b>Magyarul:</b> " + esc(short(h, 520)) : "";
}
dynamic.add(refreshMailHu);

/* ================= tokenek, mozgás ================= */
const tweens = [];
const ease = (p) => (p < 0.5 ? 4 * p * p * p : 1 - Math.pow(-2 * p + 2, 3) / 2);
function tween(dur, fn) { return new Promise((res) => { tweens.push({ t: 0, dur: Math.max(0.001, dur), fn, res }); }); }
const sleep = (ms) => tween(ms / 1000, () => {});
const tokens = new Set(), TOKEN_CAP = 18;
const tokGeo = new THREE.BoxGeometry(0.5, 0.5, 0.5), mailGeo = new THREE.BoxGeometry(0.82, 0.54, 0.07);
function makeToken(kind, text, from) {
  if (tokens.size >= TOKEN_CAP) return null;
  const g = new THREE.Group();
  const col = kind === "mail" ? 0xffffff : 0xaec3ff;
  const cube = new THREE.Mesh(kind === "mail" ? mailGeo : tokGeo, mat(col, 0.7)); g.add(cube);
  const glow = new THREE.Sprite(glowMat(kind === "mail" ? 0xffa95a : 0x7fa3ff, 0.9)); glow.scale.set(1.9, 1.9, 1); g.add(glow);
  let sp = null; if (text) { sp = labelSprite(text, "#9db4ff"); sp.position.y = 0.95; g.add(sp); }
  g.position.copy(from); g.scale.setScalar(0.01); scene.add(g);
  const T = { g, cube, glow, sp, dead: false, trail: 0, age: 0 };
  tokens.add(T); return T;
}
function killToken(T) {
  if (!T || T.dead) return;
  T.dead = true; tokens.delete(T); scene.remove(T.g);
  if (T.sp) { T.sp.material.map.dispose(); T.sp.material.dispose(); }
  T.cube.material.dispose(); T.glow.material.dispose();
}
function tint(T, color) { if (T) { T.cube.material.color.setHex(color); T.cube.material.emissive.setHex(color); T.glow.material.color.setHex(color); } }
async function fly(T, to, dur = 1.0, arc = 1.4) {
  if (!T) return sleep(dur * 400);
  const from = T.g.position.clone();
  await tween(dur, (p) => { const e = ease(p); T.g.position.lerpVectors(from, to, e); T.g.position.y += Math.sin(Math.PI * e) * arc; });
}
async function shrinkOut(T, dur = 0.5) {
  if (!T) return;
  await tween(dur, (p) => { T.g.scale.setScalar(Math.max(0.01, 1 - ease(p))); });
  killToken(T);
}
const anchor = (id, y = 2.4) => new THREE.Vector3(byId[id].x, y, byId[id].z);

/* ================= a lead útja (adatbázis alapján) ================= */
const STAGE = { "Failed": 2, "Qualified": 2, "Ready to Find Email": 2, "Finding Email": 3, "Resolved": 4, "No Email Found": 4 };
const stageOf = (l) => STAGE[l.state] || 1;
const whoText = (l) => `${l.name}${l.title ? ", " + hu(l.title) : ""}${l.company ? " @ " + l.company : ""}`;

async function playLead(l, from, to) {
  const tag = short(l.name, 22);
  let T = null;
  for (let s = from + 1; s <= to; s++) {
    if (s === 1) {
      T = makeToken("lead", tag, anchor("db", 2.8)); pulseAgent("db");
      await fly(T, anchor("finder", 2.5), 0.9, 1.2);
      say("finder", () => `Találtam: ${whoText(l)}`, 4200); setWork("finder", 1.4, "talált valakit");
      feed("finder", () => `Talált: ${whoText(l)}`); showLead(l, "find"); pulseAgent("finder");
      await sleep(500);
    } else if (s === 2) {
      await fly(T, anchor("qual", 2.5), 0.9, 1.2);
      setWork("qual", 1.8, "mérlegel"); say("qual", "Mérlegelek...", 1500);
      agents.qual.P.tiltTarget = (Math.random() < 0.5 ? -1 : 1) * 0.35;
      await sleep(900);
      if (l.state === "Failed") {
        agents.qual.P.tiltTarget = 0.5; tint(T, 0xff4d5e);
        say("qual", () => `Nem illik: ${short(hu(l.reason), 150)}`, 6500);
        feed("qual", () => `Elutasítva: ${l.name}. ${short(hu(l.reason), 170)}`); showLead(l, "no");
        pulseAgent("qual", 0xff4d5e);
        await fly(T, anchor("bin", 1.7), 0.8, 1.0); pulseAgent("bin", 0xff4d5e); await shrinkOut(T, 0.4);
        return;
      }
      agents.qual.P.tiltTarget = -0.5; tint(T, 0x35d07f);
      say("qual", () => `Megfelel: ${short(hu(l.reason), 150)}`, 6500);
      feed("qual", () => `Megfelel: ${l.name}. ${short(hu(l.reason), 170)}`); showLead(l, "ok");
      pulseAgent("qual", 0x35d07f); await sleep(450);
      await fly(T, anchor("basket", 1.7), 0.8, 1.2); pulseAgent("basket", 0x7fe3a6);   // az elfogadott lead a kosárba kerül
      await shrinkOut(T, 0.3); T = null;
    } else if (s === 3) {
      if (!T) { T = makeToken("lead", tag, anchor("basket", 1.7)); pulseAgent("basket"); }   // az email-kereső kiveszi a kosárból
      await fly(T, anchor("enrich", 2.5), 0.9, 1.2);
      setWork("enrich", 2, "címet keres"); agents.enrich.holoState = { kind: "search", name: l.name };
      say("enrich", `Céges email címet keresek: ${l.name}${l.domain ? " (" + l.domain + ")" : ""}`, 3500);
      feed("enrich", `Email keresés: ${l.name}${l.domain ? " (" + l.domain + ")" : ""}`);
      await sleep(900);
    } else if (s === 4) {
      if (!T) T = makeToken("lead", tag, anchor("enrich", 2.5));
      if (l.email) {
        agents.enrich.holoState = { kind: "found", name: l.name, email: l.email };
        tint(T, 0xffc83a); pulseAgent("enrich", 0xffc83a);
        say("enrich", `Megvan: ${l.email}`, 5000); feed("enrich", `Email megvan: ${l.name}, ${l.email}`);
        await sleep(600); await fly(T, anchor("agy", 2.3), 0.9, 1.2); setWork("agy", 2.6, "utasítást ad"); pulseAgent("agy"); say("agy", `Elemzem: ${l.name}. Utasítást adok az írónak.`, 3600);
        feed("agy", `Elemzi a leadet és utasítást ad a levélírónak: ${l.name}`); await sleep(500); await fly(T, anchor("writer", 2.3), 0.9, 1.2); await shrinkOut(T, 0.4);
      } else {
        /* nincs email = nincs mód a megszólításra: az EMAIL-KERESŐ dobja ki a leadet a NINCS EMAIL kukába (az író nem kap semmit) */
        tint(T, 0x9aa6c4);
        say("enrich", `Nem találtam email címet, kidobom: ${l.name}`, 4500);
        feed("enrich", `Nincs email: ${l.name}. Nem lehet megszólítani, ezért az email-kereső kidobta a NINCS EMAIL kukába.`);
        agents.enrich.holoState = { kind: "none", name: l.name };
        agents.enrich.throwUntil = performance.now() + 900; setWork("enrich", 1.3, "kidobja");
        await sleep(380);
        await fly(T, anchor("nomail", 1.7), 0.8, 2.4); pulseAgent("nomail", 0x9aa6c4);
        await shrinkOut(T, 0.3);
      }
      return;
    }
  }
  if (T) { await sleep(250); await shrinkOut(T, 0.4); }
}

async function playDraft(d) {
  setWork("writer", 3.4, "ír"); pulseAgent("writer");
  say("writer", `Írom: ${d.subject || "(tárgy nélkül)"}\n${short(d.body, 90)}`, 7500, true);
  feed("writer", `Levél megírva: ${(d.name || "").trim()} ${d.email ? "(" + d.email + ")" : ""}. Tárgy: ${d.subject || ""}`.replace(/\s+/g, " ").trim());
  showMail("draft", d); hu(d.body);
  const T = makeToken("mail", "", anchor("writer", 2.5));
  await sleep(1700); await fly(T, anchor("sender", 2.5), 0.9, 1.2); await shrinkOut(T, 0.3);
}
async function playSent(m) {
  setWork("sender", 2.6, "küld"); pulseAgent("sender");
  say("sender", `Elküldtem: ${m.to || ""}\n${short(m.subject, 70)}`, 6500);
  feed("sender", `Elküldve: ${m.to || ""}. Tárgy: ${m.subject || ""}`); showMail("sent", m); hu(m.body);
  const mw = agents.sender.mouthWorld, k = 1.12;                                 // a lágyú szája (az ügynök 1,12-es nagyításával)
  const T = makeToken("mail", "", new THREE.Vector3(byId.sender.x + mw.x * k, mw.y * k, byId.sender.z + mw.z * k));
  await fly(T, new THREE.Vector3(byId.sender.x + 13, 12, byId.sender.z - 8), 1.8, 1.8); killToken(T);
}
async function playReply(m) {
  setWork("inbox", 3, "válasz jött");
  const T = makeToken("mail", "", new THREE.Vector3(byId.inbox.x + 9, 10, byId.inbox.z - 6));
  await fly(T, anchor("inbox", 2.9), 1.4, 1.2); killToken(T);
  agents.inbox.P.flagUp = performance.now() + 5000; pulseAgent("inbox");
  say("inbox", `Válasz: ${m.from || ""}\n${short(m.subject, 70)}`, 7500);
  feed("inbox", `Válasz érkezett: ${m.from || ""}. ${short(m.subject, 80)}`); showMail("reply", m); hu(m.body);
}

/* ================= adatok és változások ================= */
const seen = { leads: new Map(), searches: new Set(), drafts: new Set(), msgs: new Set() };
let snap = null, firstLoad = true, lastGood = 0, polling = false, pollAgain = false;
let lastLiveLead = 0;
const liveActive = () => performance.now() - lastLiveLead < 25000 || (snap && snap.running);

function eventsFromSnapshot(s, fresh) {
  const ev = [];
  s.searches.slice().reverse().forEach((x) => {
    if (seen.searches.has(x.id)) return; seen.searches.add(x.id);
    if (fresh && !liveActive()) ev.push(() => {
      setWork("finder", 2.2, "keres"); say("finder", () => `Keresek: ${termsText(x.terms)}\n${x.found} találat`, 4800); pulseAgent("db");
      feed("finder", () => `Keresés: ${termsText(x.terms)}. ${x.found} találat`);
    });
  });
  s.leads.forEach((l) => {
    const prev = seen.leads.get(l.id), st = stageOf(l), was = prev ? prev.stage : 0;
    const changedEmail = prev && prev.email !== l.email;
    seen.leads.set(l.id, { stage: st, email: l.email });
    if (fresh && (st > was || (changedEmail && l.email))) {
      const from = liveActive() ? Math.max(was, 2) : was, to = Math.max(st, 1);
      if (to > from) ev.push(() => { playLead(l, from, to); });
    }
  });
  s.drafts.slice().reverse().forEach((d) => { if (seen.drafts.has(d.id)) return; seen.drafts.add(d.id); if (fresh) ev.push(() => { playDraft(d); }); });
  s.messages.slice().reverse().forEach((m) => { if (seen.msgs.has(m.id)) return; seen.msgs.add(m.id); if (fresh) ev.push(() => { m.direction === "in" ? playReply(m) : playSent(m); }); });
  return ev;
}

function setBasket(n) {
  const A = agents.basket; if (!A) return;
  A.P.cubes.forEach((c, i) => { c.visible = i < Math.min(n, 14); });
  BASKET.role = n ? `${n} lead vár` : "elfogadott leadek";
}
const prevCounts = [];
function renderCounters(s) {
  const L = s.leads, myMsgs = draftsData.drafts.filter((d) => d.status === "sent").length, outMsgs = s.messages.filter((m) => m.direction !== "in").length + myMsgs;
  basketCount = L.filter((l) => l.state !== "Failed" && !l.email && l.state !== "No Email Found" && !l.skipped).length;
  const noMail = L.filter((l) => l.state === "No Email Found").length;
  NOMAIL.role = noMail ? `${noMail} lead` : "nem érhető el";
  setBasket(basketCount);
  $("#emN2").textContent = basketCount ? "(" + basketCount + " lead)" : "";
  $("#btnEmails").disabled = !!(snap && snap.running) || !basketCount;
  const items = [
    ["Talált leadek", L.length, 0x3aa0ff], ["Megfelelt", L.filter((l) => l.state !== "Failed").length, 0x35d07f],
    ["Elutasított", L.filter((l) => l.state === "Failed").length, 0xff4d5e], ["Email megvan", L.filter((l) => l.email).length, 0xffc83a],
    ["Megírt levél", s.drafts.length + draftsData.drafts.length + s.messages.filter((m) => m.direction !== "in").length, 0xff7a1a], ["Elküldött", outMsgs, 0x2fd6a8], ["Válasz", s.messages.filter((m) => m.direction === "in").length + repliesData.items.filter((x) => x.kind === "reply").length, 0xff5fa2],
  ];
  const box = $("#counters");
  if (!box.children.length) items.forEach(() => { const d = document.createElement("div"); d.className = "cnt"; d.innerHTML = "<b>0</b><span></span>"; box.appendChild(d); });
  items.forEach((it, i) => {
    const d = box.children[i], b = d.querySelector("b");
    d.style.setProperty("--c", hex(it[2])); d.querySelector("span").textContent = it[0];
    if (prevCounts[i] !== it[1]) { b.textContent = it[1]; if (prevCounts[i] !== undefined) { b.classList.remove("bump"); void b.offsetWidth; b.classList.add("bump"); } prevCounts[i] = it[1]; }
  });
}
const stateChip = (l) => l.state === "Failed" ? '<span class="chip no">elutasítva</span>'
  : l.email ? '<span class="chip ok">email megvan</span>'
  : l.state === "No Email Found" ? '<span class="chip wait">nincs email</span>'
  : l.state === "Finding Email" ? '<span class="chip wait">email-keresés folyik</span>'
  : l.state === "Resolved" ? '<span class="chip ok">kész</span>'
  : '<span class="chip ok">megfelel</span>';

let listSig = "", listSigAcc = "";
function renderLists(force) {
  const s = snap; if (!s) return;
  const sig = [s.leads.map((l) => l.id + ":" + l.state + ":" + (l.email ? 1 : 0)).join(","), s.drafts.length, s.messages.map((m) => m.id).join(","), TR.size].join("|");
  if (!force && sig === listSig) return;
  listSig = sig;
  const leads = $("#leads"), keep = leads.scrollTop;
  leads.innerHTML = s.leads.length ? s.leads.slice().reverse().map((l) =>
    `<div class="card"><h4>${esc(l.name)} ${stateChip(l)}</h4><div class="meta">${esc(hu(l.title))}${l.company ? " · " + esc(l.company) : ""}${l.domain ? " · " + esc(l.domain) : ""}${l.email ? " · " + esc(l.email) : ""}</div><p>${esc(hu(l.reason))}</p></div>`).join("")
    : '<div class="empty">Még nincs lead. Indítsd el a keresést fent.</div>';
  leads.scrollTop = keep;
  renderMails(force);
}

/* ---- Levelek: minden, ami elment (általad pipálva), és ami válaszként jött. Folyamatosan frissül. ---- */
let mailSig = "";
function renderMails(force) {
  const s = snap || { drafts: [], messages: [] };
  const mine = draftsData.drafts.filter((d) => d.status === "sent").map((d) => ({ at: d.sent_at, html: `<div class="card"><h4>${esc(d.subject)} <span class="chip ok">elküldve</span></h4><div class="meta">${esc(d.to)} · ${esc(fmtTime(d.sent_at))}${d.copy ? " · " + esc(d.copy) : ""}</div><p>${esc(d.body)}</p>${huBlockCached(d.body)}</div>` }));
  const db = s.messages.map((m) => ({ at: Date.parse((m.at || "").replace(" ", "T") + "Z") / 1000 || 0, html: `<div class="card"><h4>${esc(m.subject || "(tárgy nélkül)")} <span class="chip ${m.direction === "in" ? "in" : "mail"}">${m.direction === "in" ? "válasz" : "elküldve"}</span></h4><div class="meta">${esc(m.direction === "in" ? m.from : m.to)} · ${esc(m.at)}</div><p>${esc(m.body)}</p>${huBlock(m.body)}</div>` }));
  const all = mine.concat(db).sort((a, b) => b.at - a.at);
  const sig = all.length + ":" + (all[0] ? all[0].at : 0) + ":" + TR.size;
  $("#mlCount").textContent = mine.length ? String(mine.length) : "";
  if (!force && sig === mailSig) return;
  mailSig = sig;
  const box = $("#mails"), keep = box.scrollTop;
  box.innerHTML = all.length ? all.map((x) => x.html).join("") : '<div class="empty">Még nem ment el egyetlen levél sem. Ide kerül minden, amit a <b>✓ Küldés</b> gombbal kiküldesz, és a beérkező válaszok.</div>';
  box.scrollTop = keep;
}

/* ---- Kuka: amit te töröltél. Innen vissza is állíthatod. ---- */
let trashSig = "";
function renderTrash(force) {
  const list = draftsData.trashed || [], dr = repliesData.deleted || [];
  $("#trCount").textContent = list.length + dr.length ? String(list.length + dr.length) : "";
  const sig = list.map((d) => d.deal + ":" + d.updated).join(",") + "|" + dr.map((x) => x.id + x.deleted_at).join(",") + ":" + TR.size;
  if (!force && sig === trashSig) return;
  trashSig = sig;
  const box = $("#trash"), keep = box.scrollTop;
  const drafts = list.map((d) => `<div class="card"><h4>${esc(d.subject)} <span class="chip no">levél a kukában</span></h4><div class="meta">${esc(d.name)} · ${esc(d.to)} · törölve: ${esc(fmtTime(d.updated || d.created))}</div><p>${esc(d.body)}</p><div class="btns" style="display:flex;margin-top:10px"><button class="btn" data-restore="${d.deal}">↩ Visszaállítás a Jóváhagyás fülre</button></div></div>`);
  const reps = dr.map((x) => `<div class="card"><h4>${esc(x.subject || "(tárgy nélkül)")} <span class="chip no">válasz a kukában</span></h4><div class="meta">${esc(x.from)} · törölve: ${esc(fmtTime(x.deleted_at || x.at))}</div><p>${esc(x.body)}</p><div class="btns" style="display:flex;margin-top:10px"><button class="btn" data-restore-reply="${esc(x.id)}">↩ Visszaállítás a Válaszok fülre</button></div></div>`);
  const total = drafts.length + reps.length;
  const bar = total ? `<div class="bar"><div class="info"><b>${total}</b> elem van a kukában. A visszaállítás után újra használhatod, az ürítés <b>véglegesen törli</b> őket (az Outlook postafiókodból semmi nem törlődik).</div><button class="btn no" data-act="empty">🗑 Kuka ürítése (${total})</button></div>` : "";
  box.innerHTML = total ? bar + drafts.concat(reps).join("") : '<div class="empty">A kuka üres. Amit törölsz (levéltervezetet vagy ügyfél-választ), ide kerül, és innen vissza is állíthatod, vagy a Kuka ürítésével véglegesen törölheted.</div>';
  box.scrollTop = keep;
}
$("#trash").addEventListener("click", async (e) => {
  const em = e.target.closest("[data-act=empty]");
  if (em) {
    const n = (draftsData.trashed || []).length + (repliesData.deleted || []).length;
    if (!confirm(`Véglegesen törlöd a kuka tartalmát (${n} elem)?\n\nEz nem vonható vissza. Az Outlook postafiókodból semmi nem törlődik.`)) return;
    em.disabled = true;
    const r = await post("/api/trash/empty", { confirm: true });
    if (!r.ok) { toast(r.msg); em.disabled = false; return; }
    toast(`Kuka kiürítve (${r.count} elem véglegesen törölve)`);
    await loadDrafts(); await loadReplies(false); renderTrash(true); renderReplies(true); return;
  }
  const rr = e.target.closest("[data-restore-reply]");
  if (rr) {
    rr.disabled = true;
    const r = await post("/api/reply/delete", { id: rr.dataset.restoreReply, deleted: false });
    if (!r.ok) { toast(r.msg); rr.disabled = false; return; }
    toast("Visszaállítva a Válaszok fülre"); await loadReplies(false); renderReplies(true); renderTrash(true); return;
  }
  const b = e.target.closest("[data-restore]"); if (!b) return;
  b.disabled = true;
  const r = await post("/api/draft/save", { deal: Number(b.dataset.restore), subject: "", body: "", status: "draft" });
  if (!r.ok) { toast(r.msg); b.disabled = false; return; }
  toast("Visszaállítva a Jóváhagyás fülre"); await loadDrafts();
});
/* a már elküldött levelek magyar fordítását nem kérjük automatikusan (felesleges munka): csak ha már megvan */
function huBlockCached(body) {
  const h = body ? TR.get(body) : null;
  return h && h !== body ? `<p style="margin-top:8px;border-top:1px solid rgba(255,255,255,.08);padding-top:8px"><b style="color:var(--muted);font-weight:600">Magyarul:</b> ${esc(h)}</p>` : "";
}
function huBlock(body) {
  if (!body) return "";
  const h = hu(body);
  return h !== body ? `<p style="margin-top:8px;border-top:1px solid rgba(255,255,255,.08);padding-top:8px"><b style="color:var(--muted);font-weight:600">Magyarul:</b> ${esc(h)}</p>` : "";
}

async function poll() {
  if (polling) { pollAgain = true; return; }
  polling = true;
  try {
    const r = await fetch("/api/state", { cache: "no-store" });
    const s = await r.json();
    if (s.error && !s.leads) throw new Error(s.error);
    if (s.error) { $("#banner").hidden = false; $("#banner").textContent = "Az adatbázis most foglalt, mindjárt újra próbálom."; return; }
    $("#banner").hidden = true; lastGood = Date.now(); snap = s;
    renderCounters(s);
    if (firstLoad) {
      firstLoad = false;
      eventsFromSnapshot(s, false);     // megnyitáskor NEM játszunk vissza semmit: csak az új események animálódnak
      prefetchTexts(s);
    } else {
      eventsFromSnapshot(s, true).forEach((f) => f());
      prefetchTexts(s, true);
    }
    renderLists(false);
    if (listSigAcc !== listSig) { listSigAcc = listSig; renderAccepted(); autoDraft(); }
    setRunning(!!s.running);
  } catch (e) {
    $("#status").textContent = "nincs kapcsolat"; $("#live").className = "dot";
    if (Date.now() - lastGood > 6000) { $("#banner").hidden = false; $("#banner").textContent = "A figyelő szerver nem érhető el. Indítsd újra az INDITAS_UGYNOK_TER.bat fájlt."; }
  } finally {
    polling = false;
    if (pollAgain) { pollAgain = false; setTimeout(poll, 0); }
  }
}
function prefetchTexts(s, onlyNew) {
  s.leads.forEach((l) => { hu(l.reason); hu(l.title); });   // az utoljára kért (legújabb) fordul le először
  s.drafts.slice(0, 5).forEach((d) => hu(d.body));
  s.messages.slice(0, 5).forEach((m) => hu(m.body));
}

/* futás-állapot és eltelt idő */
let runStart = 0;
function setRunning(run) {
  $("#status").textContent = run ? "keresés fut" : "figyel";
  $("#live").className = "dot " + (run ? "run" : "on");
  $("#btnStop").hidden = !run; $("#btnFind").disabled = run; $("#btnEmails").disabled = run || !basketCount;
  if (run && !runStart) runStart = Date.now();
  if (!run) runStart = 0;
}
setInterval(() => {
  const el = $("#elapsed");
  if (!runStart) { el.textContent = ""; return; }
  const s = Math.floor((Date.now() - runStart) / 1000);
  el.textContent = "· " + String(Math.floor(s / 60)).padStart(2, "0") + ":" + String(s % 60).padStart(2, "0");
}, 1000);

/* ================= visszajátszás ================= */
let replayToken = 0;
function startReplay(last) {
  if (!snap) return;
  const my = ++replayToken, L = snap.leads.slice(-last);
  (async () => {
    for (const l of L) { if (my !== replayToken) return; playLead(l, 0, stageOf(l)); await sleep(1500); }
    const d = snap.drafts[0]; if (d && my === replayToken) { playDraft(d); await sleep(1500); }
    const m = snap.messages[0]; if (m && my === replayToken) { m.direction === "in" ? playReply(m) : playSent(m); }
  })();
}
$("#btnReplay").onclick = (e) => { if (snap && snap.leads.length) { toast(e.shiftKey ? "Teljes visszajátszás..." : "Visszajátszás..."); startReplay(e.shiftKey ? Math.min(40, snap.leads.length) : Math.min(8, snap.leads.length)); } else toast("Még nincs mit visszajátszani."); };

/* ================= keresés indítása ================= */
/* 1) Lead-keresés: új leadeket keres, és MINDEN végigmegy (minősítés, email-keresés, levélírás). Levelet nem küld. */
/* a felület számai (Leadek, Email cél) a szerverre is mennek: a Telegram-parancs ezt használja, ha nem ír számot */
const saveFindSettings = () => post("/api/find_settings", { leads: String(parseInt($("#n").value, 10) || 30), email_goal: String(parseInt($("#emGoal").value, 10) || 5) }).catch(() => {});
$("#n").addEventListener("change", saveFindSettings);
$("#emGoal").addEventListener("change", saveFindSettings);
setTimeout(saveFindSettings, 1500);
$("#btnFind").onclick = async () => {
  const n = clamp(parseInt($("#n").value, 10) || 30, 1, 50), bc = lastMon && lastMon.bettercontact;
  if (bc && bc.ok && bc.balance === 0) { toast("Elfogyott a BetterContact kredit, az email-keresés nem tud menni."); return; }
  const r = await post("/api/find", { n, mode: "auto", api: apiMode() });
  toast(r.ok ? `Lead-keresés indul: ${n} lead. ${apiMode() ? "" : "A minősítést Claude Code végzi (kredit nélkül). "}Az email címeket automatikusan megveszi (1 kredit / email), a leveleket megírja. Levelet nem küld.` : r.msg);
  poll();
};
/* 2) Email-keresés: CSAK a már elfogadott leadeknek keres emailt (és a levélírás megírja a levelet). Új leadet NEM keres. */
let basketCount = 0;
try { $("#emGoal").value = localStorage.getItem("emGoal") || "5"; } catch (_) {}
$("#emGoal").onchange = (e) => { try { localStorage.setItem("emGoal", e.target.value); } catch (_) {} };
$("#btnEmails").onclick = async () => {
  if (!basketCount) { toast("Nincs olyan elfogadott lead, amelynek még hiányzik az email címe."); return; }
  const bc = lastMon && lastMon.bettercontact;
  if (bc && bc.ok && bc.balance === 0) { toast("Elfogyott a BetterContact kredit."); return; }
  const goal = clamp(parseInt($("#emGoal").value, 10) || 5, 1, 50);
  const r = await post("/api/find", { n: goal, mode: "emails" });
  toast(r.ok ? `Email-keresés indul: addig keres a ${basketCount} lead között, amíg ${goal} email címet nem talál. Utána megírja a leveleket és leáll. Új leadet nem keres.` : r.msg);
  poll();
};
$("#btnStop").onclick = async () => { await post("/api/stop"); toast("Leállítom a keresést..."); };

/* ================= ÉLŐ adatfolyam ================= */
const VERDICT = /(✓|✗)\s+(QUALIFIED|DISQUALIFIED)\s+(.+?) · (.*?) — (.*)$/;
function liveVerdict(ok, name, tc, reason) {
  lastLiveLead = performance.now();
  const parts = tc.split(", "), company = parts.length > 1 ? parts.pop() : "", title = parts.join(", ");
  const l = { name, title, company, reason };
  const T = makeToken("lead", short(name, 22), anchor("finder", 2.5));
  say("finder", () => `Találtam: ${name}${tc ? ", " + hu(title) + (company ? " @ " + company : "") : ""}`, 4200);
  setWork("finder", 1.2, "talált valakit"); pulseAgent("finder");
  feed("finder", () => `Talált: ${name}${tc ? ", " + hu(title) + (company ? " @ " + company : "") : ""}`);
  setWork("qual", 1.6, "döntött"); agents.qual.P.tiltTarget = ok ? -0.5 : 0.5;
  say("qual", () => `${ok ? "Megfelel" : "Nem illik"}: ${short(hu(reason), 150)}`, 6500);
  feed("qual", () => `${ok ? "Megfelel" : "Elutasítva"}: ${name}. ${short(hu(reason), 170)}`);
  showLead(l, ok ? "ok" : "no"); hu(reason); hu(title); pulseAgent("qual", ok ? 0x35d07f : 0xff4d5e);
  (async () => {
    await fly(T, anchor("qual", 2.5), 0.45, 1.0);
    tint(T, ok ? 0x35d07f : 0xff4d5e);
    if (ok) { await sleep(250); await fly(T, anchor("basket", 1.7), 0.55, 1.0); pulseAgent("basket", 0x7fe3a6); await shrinkOut(T, 0.3); }
    else { await fly(T, anchor("bin", 1.7), 0.5, 0.8); pulseAgent("bin", 0xff4d5e); await shrinkOut(T, 0.4); }
  })();
}
/* Ahol VALÓBAN folyik munka, ott a színes karika folyamatosan pulzál: a futó keresés fázisából és a függő feladatokból számoljuk. */
const phaseAt = {}; let phaseNow = "";
function liveTick() {
  const now = performance.now(), J = jobsData.pending.map((j) => j.type), has = (...ts) => J.some((t) => ts.includes(t));
  const running = !!(snap && snap.running), on = new Set(); window.__searchRunning = running;
  if (running) {                                   // amíg a keresés fut, az éppen aktív fázis robotja folyamatosan világít (csendes számolás közben is)
    const ph = phaseNow || "discover", emailsOnly = snap.run_mode === "emails";
    const ek = agents.enrich && agents.enrich.holoState;
    if ((emailsOnly || ph === "email") && agents.enrich && (!ek || ek.kind === "idle" || ek.kind === "search" || performance.now() - (ek.t || 0) > 8000)) agents.enrich.holoState = { kind: "search", name: (ek && ek.name) || "", t: performance.now() };
    if (emailsOnly) { on.add("enrich"); on.add("db"); }          // email-keresés gomb: az email-kereső és az adatbázis világít
    else {
      on.add("finder"); on.add("db"); on.add("qual");            // lead-keresés: a kereső, az adatbázis és a minősítő végig világít, amíg a keresés fut
      if (ph === "email") on.add("enrich");
    }
  } else phaseNow = "";
  if (running && emailNow && agents.enrich && performance.now() - emailNow.at < 360000) {   // egy lead címét még várja a BetterContacttól: a robot villog, a monitor a nevet mutatja
    on.add("enrich");
    const ek2 = agents.enrich.holoState;
    if (!ek2 || ek2.kind === "idle" || ek2.kind === "search" || performance.now() - (ek2.t || 0) > 8000) agents.enrich.holoState = { kind: "search", name: emailNow.name, t: performance.now() };
  }
  if (has("llm")) on.add("qual");
  if (has("write_draft")) on.add("writer");
  if (has("plan_draft", "review_draft", "plan_reply", "review_reply", "read_file", "agy_task")) on.add("agy");   // az AGY csak valódi levél-/terv-/ellenőrző munkánál villog (a Telegram az AGY 2-é)
  if (has("telegram_cmd")) on.add("agy2");   // a Telegram-beszélgetés az AGY 2-é
  if (has("suggest_reply", "to_slovak")) on.add("replyw");
  if (draftsData.drafts.some((d) => d.status === "sending")) on.add("sender");   // a KÜLDŐ csak valódi küldésnél villog
  if (repliesData.busy) on.add("inbox");
  on.forEach((id) => setWork(id, 3));
}
setInterval(liveTick, 1200);
let emailNow = null;
function slugName(sl) { return sl.replace(/-[0-9a-f]{6,}$/i, "").split("-").map((w) => w.charAt(0).toUpperCase() + w.slice(1)).join(" "); }
/* A lánc: Telegram <-> AGY 2 <-> AGY. Parancs: AGY 2 -> AGY, jelentés: AGY -> AGY 2, kérdés: AGY -> AGY 2 -> KÉRDÉSEK. */
function agy2Chain(line) {
  const m1 = line.match(/\[AGY 2\] parancs az Agynak: (.*)$/);
  if (m1) {
    agyDo(async () => {
      await carry("agy2", "agy");                          // a parancs levélként átrepül AGY 2-től az AGY-hoz
      setWork("agy", 3, "intézi");
      say("agy", "Parancsot kaptam AGY 2-től, intézem", 4200);
      feed("agy", "AGY 2 parancsa: " + short(m1[1], 150));
    });
    return;
  }
  const m2 = line.match(/\[AGY\] jelentés AGY 2-nek: (.*)$/);
  if (m2) {
    agyDo(async () => {
      await carry("agy", "agy2");                          // az eredmény visszarepül az AGY 2-höz, ő mondja el a tulajdonosnak
      setWork("agy2", 2.5, "jelenti");
      say("agy2", "Kész, jelentem Telegramon", 3800);
      feed("agy2", "AGY jelentése: " + short(m2[1], 150));
    });
    return;
  }
  const m3 = line.match(/\[AGY\] kérdés AGY 2-nek: (.*)$/);
  if (m3) {
    agyDo(async () => {
      await carry("agy", "agy2");                          // az AGY kérdése az AGY 2-n át megy
      say("agy2", "Az AGY kérdez, továbbítom", 3600);
      await carry("agy2", "asks");                         // és a KÉRDÉSEK kosárba kerül
      say("asks", "Kérdés vár Önre", 4200);
    });
  }
}
let asksFlown = null;
function asksFlyQuestion() {                               // az AGY 2 saját kérdése (nem tudta, a tulajdonostól kérdez): AGY 2 -> KÉRDÉSEK
  if (!agyLoaded) return;
  const open = agyData.open || [];
  if (asksFlown === null) { asksFlown = new Set(open.map((q) => q.id)); return; }      // a már nyitott kérdések nem repülnek újra betöltéskor
  open.forEach((q) => {
    if (asksFlown.has(q.id)) return;
    asksFlown.add(q.id);
    if (!(q.kind === "info" && String(q.ref || "").startsWith("agy2"))) return;          // az AGY kérdését a napló-sor repíti (AGY -> AGY 2 -> KÉRDÉSEK)
    agyDo(async () => {
      await carry("agy2", "asks");
      say("asks", "Kérdés vár Önre", 4200);
    });
  });
}
setInterval(() => { try { asksFlyQuestion(); } catch (_) {} }, 2000);
// AGY 2 visszaigazolás: amikor Telegramon üzenet érkezik, egy levél repül a Telegram-jelről az AGY 2-höz, és az AGY 2 felirattal jelez
function agy2OnMessage(line) {
  if (!/\[AGY 2\] a tulajdonos üzenete érkezett/.test(line)) return;
  agyDo(async () => {
    const T = makeToken("mail", "", new THREE.Vector3(byId.agy2.x - 6, 3.5, byId.agy2.z + 3));   // a Telegram-jel (a térből jön)
    await fly(T, anchor("agy2", 2.5), 0.9, 1.2);
    await shrinkOut(T, 0.3);
    setWork("agy2", 3, "megkapta");
    say("agy2", "Megkaptam, nézem", 3600);
    feed("agy2", "AGY 2 megkapta a Telegram-üzenetedet");
  });
}
function liveLine(line, age) {
  const fresh = age < 6;
  if (fresh) { agy2OnMessage(line); agy2Chain(line); }
  if (fresh) {
    const nw = performance.now();
    if (/▶ discover|▸ |leadfinder/.test(line)) { phaseAt.discover = nw; phaseNow = "discover"; }
    if (/check_lookup|buy_address|bettercontact|email-keresés/i.test(line)) { phaseAt.email = nw; phaseNow = "email"; }
    if (/▶ qualify|training the ranking|probe|judging/i.test(line)) { phaseAt.qualify = nw; phaseNow = "qualify"; }
  }
  let m;
  {                                                           // melyik lead email-keresése van folyamatban (a régi sorokból is, így oldalbetöltés után is él)
    const mm = line.match(/(?:buy_address|check_lookup)\s*·\s*\S*linkedin\.com\/in\/(\S+)/i);
    if (mm) emailNow = { name: slugName(mm[1]), at: performance.now() - age * 1000 };
    else if (emailNow && /^\[END\]|✓\s+hit\b|→\s*RESOLVED|(✓|✗)\s+bettercontact|no email terminal|NO_EMAIL_FOUND|\bresolved\b.*bettercontact|bettercontact.*(email found|hit)/i.test(line) && !/submitted/i.test(line)) emailNow = null;
  }
  if ((m = line.match(VERDICT))) {
    if (fresh) liveVerdict(m[1] === "✓", m[3], m[4], m[5]);      // a régi sorokat megnyitáskor nem játsszuk vissza és nem is listázzuk
    return;
  }
  if (!fresh) return;
  if (line.includes("▶ discover")) { setWork("finder", 4, "keres"); say("finder", "Új keresést indítok...", 2600); }
  else if ((m = line.match(/▸\s+(.*)$/))) { const t = huTerms(m[1]); setWork("finder", 2.5, "keres"); say("finder", "Keresek: " + t, 3600); feed("finder", "Keresés: " + t); }
  else if ((m = line.match(/leadfinder\s+(\d+) leads/))) { pulseAgent("db"); say("db", `${m[1]} találat`, 2500); setWork("finder", 1.5, "találatok jönnek"); }
  else if (line.includes("▶ qualify")) { setWork("qual", 12, "gondolkodik"); say("qual", "Gondolkodom...", 2000); }
  else if (line.includes("training the ranking")) {            // a kereső egy körben akár 12-szer is kiírja: csak percenként egyszer naplózzuk
    setWork("qual", 4, "tanul");
    if (performance.now() - (liveLine.trainAt || 0) > 60000) { liveLine.trainAt = performance.now(); say("qual", "Tanulok a döntésekből...", 3200); feed("qual", "Tanul a korábbi döntésekből (a számolás egy percig is tarthat)"); }
  }
  else if ((m = line.match(/buy_address\s*·\s*\S*linkedin\.com\/in\/(\S+)/i))) { const nm = slugName(m[1]); liveLine.lookup = nm; setWork("enrich", 4, "címet rendel"); say("enrich", "Címet rendelek: " + nm, 3000); feed("enrich", "Cím-rendelés elküldve: " + nm); }
  else if (/bettercontact\s+submitted/i.test(line)) { setWork("enrich", 4, "BetterContact dolgozik"); feed("enrich", "A BetterContact megkapta a kérést" + (liveLine.lookup ? " (" + liveLine.lookup + ")" : "") + ", keresi az emailt. Ez 1-5 percig is tarthat."); }
  else if ((m = line.match(/check_lookup\s*·\s*\S*linkedin\.com\/in\/(\S+)\s*·\s*attempt\s*(\d+)/i))) { liveLine.lookup = slugName(m[1]); setWork("enrich", 3, "lekérdez"); }
  else if ((m = line.match(/not ready\s*[—-]\s*re-poll in\s*([\d.]+\s*\w+)\s*\(attempt\s*(\d+)\)/i))) {
    const nm = liveLine.lookup || "a lead", k = nm + m[2];
    setWork("enrich", 3, "várja a választ");
    if (liveLine.lastPoll !== nm || performance.now() - (liveLine.pollAt || 0) > 60000) { liveLine.lastPoll = nm; liveLine.pollAt = performance.now(); feed("enrich", `${nm}: a BetterContact még keresi, ${m[2]}. lekérdezés, a következő ${m[1]} múlva`); }
  }
  else if (/bettercontact.*(found|resolved|no email|not found)/i.test(line) || /✓\s+resolved|No Email/i.test(line)) { feed("enrich", "Eredmény: " + short(line.replace(/^\[\w+\]\s*/, ""), 160)); }
  else if (line.includes("judging with")) { feed("qual", "Munkára kész, modell: " + line.replace(/^.*judging with\s*/, "")); }
  else if (line.startsWith("[START]")) { toast("A keresés elindult"); feed("finder", "A keresés elindult"); }
  else if (line.startsWith("[END]")) { toast("A keresés befejeződött"); feed("finder", "A keresés befejeződött"); }
}
function openStream() {
  const es = new EventSource("/api/stream");
  es.onmessage = (e) => { const d = JSON.parse(e.data); d.lines.forEach(([, ts, line]) => liveLine(line, d.now - ts)); poll(); };
  es.onerror = () => { $("#status").textContent = "újracsatlakozás..."; };
}

/* ================= monitor: API-k és kreditek ================= */
let lastMon = null;
async function pollMonitor(force) {
  try {
    const r = await fetch("/api/monitor" + (force ? "?force=1" : ""), { cache: "no-store" });
    const m = await r.json(); lastMon = m;
    const set = (id, cls, html) => { const el = $(id); if (!el) return; el.querySelector(".dot").className = "dot " + cls; el.querySelector("span").innerHTML = html; };
    const a = m.anthropic;
    if (a) {
      const judged = snap ? snap.leads.length : 0, estTok = judged * 4000, estUsd = judged * 0.012;
      const rate = a.tokens_left_min ? ` Percenkénti keret: <u>${Number(a.tokens_left_min).toLocaleString("hu-HU")}</u> token.` : "";
      set("#mon-anthropic", a.ok ? "on" : a.ok === false ? "bad" : "unk",
        `<u>${esc(a.text)}</u>${a.model ? " · " + esc(a.model) : ""}${a.key_tail ? " · kulcs vége: …" + esc(a.key_tail) : ""}.${rate}<br>Egyenleg: az API nem adja ki, <a href="https://console.anthropic.com/settings/billing" target="_blank" rel="noopener">nézd meg itt</a>.<br>Eddig kb. ${estTok.toLocaleString("hu-HU")} token, kb. ${estUsd.toFixed(2)} $ (becslés a leadek száma alapján).`);
    }
    const b = m.bettercontact;
    if (b) {
      set("#mon-bc", b.ok ? "on" : "bad", b.ok ? `<u>aktív</u>${b.key_tail ? " · kulcs vége: …" + esc(b.key_tail) : ""} · ennyi email-kredited maradt` : esc(b.text));
      const n = $("#bcNum"); n.textContent = b.ok ? b.balance : ""; n.classList.toggle("low", b.ok && b.balance < 10);
    }
    const x = m.mailbox;
    if (x) set("#mon-mail", x.ok ? "on" : "bad", `${esc(x.address || "")}<br><u>${esc(x.text)}</u>. Levelet ez az oldal nem küld.`);
  } catch (_) { /* a szerver éppen nem válaszol */ }
}
$("#monRefresh").onclick = () => { toast("Kreditek frissítése..."); pollMonitor(true); setTimeout(() => pollMonitor(false), 6000); };
setInterval(() => pollMonitor(false), 5000);

/* ---- API kulcs módosítása ---- */
const modal = $("#keyModal"), keyForm = $("#keyForm"), kmKey = $("#kmKey"), kmMsg = $("#kmMsg"), kmSave = $("#kmSave");
let keyWhich = null, lastFocus = null;
function openKey(which) {
  keyWhich = which; lastFocus = document.activeElement;
  const a = lastMon && lastMon.anthropic, b = lastMon && lastMon.bettercontact;
  $("#kmTitle").textContent = which === "anthropic" ? "Claude (Anthropic) API kulcs" : "BetterContact API kulcs";
  $("#kmHint").textContent = which === "anthropic"
    ? "Illeszd be az új kulcsot. Mentés előtt ellenőrzöm az Anthropicnál, rossz kulcsot nem mentek el. A következő keresés már az újat használja."
    : "Illeszd be az új kulcsot. Mentés előtt kipróbálom a BetterContactnál, ha nem működik, a régi marad.";
  $("#kmModelWrap").hidden = which !== "anthropic";
  $("#kmModel").value = (a && a.model_full) || "anthropic:claude-sonnet-5-5";
  kmKey.value = ""; kmMsg.textContent = ""; kmMsg.className = ""; kmSave.disabled = false;
  modal.hidden = false; kmKey.focus();
}
function closeKey() { modal.hidden = true; kmKey.value = ""; if (lastFocus && lastFocus.focus) lastFocus.focus(); }
document.querySelectorAll(".keybtn").forEach((b) => (b.onclick = () => openKey(b.dataset.key)));
$("#kmCancel").onclick = closeKey;
modal.addEventListener("mousedown", (e) => { if (e.target === modal) closeKey(); });
addEventListener("keydown", (e) => {
  if (modal.hidden) return;
  if (e.key === "Escape") { closeKey(); return; }
  if (e.key === "Tab") {
    const f = [...keyForm.querySelectorAll("input:not([hidden]),button")].filter((x) => !x.disabled && x.offsetParent !== null);
    const i = f.indexOf(document.activeElement);
    if (e.shiftKey && i <= 0) { e.preventDefault(); f[f.length - 1].focus(); } else if (!e.shiftKey && i === f.length - 1) { e.preventDefault(); f[0].focus(); }
  }
});
keyForm.addEventListener("submit", async (e) => {
  e.preventDefault();
  const key = kmKey.value.trim(); if (!key) return;
  kmSave.disabled = true; kmMsg.className = ""; kmMsg.textContent = "Ellenőrzöm...";
  try {
    const r = await post("/api/key", { which: keyWhich, key, model: $("#kmModel").value.trim() });
    kmKey.value = "";
    kmMsg.className = r.ok ? "ok" : "err"; kmMsg.textContent = r.msg;
    if (r.ok) { toast("API kulcs elmentve"); feed("finder", keyWhich === "anthropic" ? "Új Claude API kulcs elmentve" : "Új BetterContact API kulcs elmentve"); pollMonitor(true); setTimeout(() => { pollMonitor(false); closeKey(); }, 1600); }
    else kmSave.disabled = false;
  } catch (_) { kmMsg.className = "err"; kmMsg.textContent = "A szerver nem válaszol."; kmSave.disabled = false; }
});

/* ================= FELADATSOR: amit Claude Code (én) csinálok meg, nem az API-kreditből ================= */
let jobsData = { pending: [], recent: [], mode: "session" };
let prevPendingIds = new Set();
const apiMode = () => false;          // nincs globális API-kapcsoló: az API csak kézi gombbal, mindig külön jóváhagyással használható
const pendingFor = (type, key) => jobsData.pending.some((j) => j.type === type && String(j.key) === String(key));
const JOB_NAMES = { llm: "lead-minősítés", translate: "fordítás", write_draft: "levélírás", plan_draft: "Agy-utasítás (levél)", suggest_reply: "válaszírás", review_draft: "Agy-ellenőrzés", review_reply: "Agy-ellenőrzés",
  plan_reply: "válasz-tervezés", read_file: "fájlolvasás", to_slovak: "fordítás szlovákra" };
const wdSeen = new Set(); let wdPrimed = false;
const fmtAgo = (sec) => (sec < 60 ? `${sec} mp` : sec < 3600 ? `${Math.round(sec / 60)} perc` : `${Math.round(sec / 3600)} óra`);
function renderJobChip() {
  const chip = $("#jobChip"), pend = jobsData.pending, n = pend.length, running = !!(snap && snap.running);
  if (!n && !running) { chip.hidden = true; return; }
  const counts = {}; pend.forEach((j) => { const k = JOB_NAMES[j.type] || j.type; counts[k] = (counts[k] || 0) + 1; });
  const last = jobsData.recent && jobsData.recent[0] && jobsData.recent[0].finished ? Math.max(0, Math.round(Date.now() / 1000 - jobsData.recent[0].finished)) : null;
  const done = last != null ? ` · legutóbb kész: ${fmtAgo(last)} ezelőtt` : "";
  chip.hidden = false; chip.className = "jobchip" + (n ? "" : " idle");
  chip.textContent = n ? "Claude dolgozik: " + Object.entries(counts).map(([k, c]) => `${c} ${k}`).join(", ") + done
    : "Claude vár, nincs függő feladat" + (running ? " (a keresés dolgozik: számol vagy a BetterContactra vár)" : "") + done;
  chip.title = "A minősítés, levélírás, ellenőrzés, fordítás és válaszírás nem az API-kreditből megy, hanem Claude Code készíti el. Itt látod, mi vár rajta, és mikor végzett utoljára.";
}
async function loadJobs() {
  try {
    jobsData = await (await fetch("/api/jobs", { cache: "no-store" })).json();
    jobsData.pending.filter((j) => j.type === "write_draft").forEach((j) => {          // az email-kereső továbbadta a leadet az írónak
      if (wdSeen.has(j.id)) return; wdSeen.add(j.id);
      if (!wdPrimed) return;
      const l = snap && snap.leads.find((x) => String(x.id) === String(j.key)), nm = l ? l.name : "";
      feed("writer", `Levélírás indul: ${nm}${l && l.email ? " (" + l.email + ")" : ""}`);
      say("writer", `Megkaptam: ${nm}. Írom a levelet.`, 4200); setWork("writer", 8, "ír");
      agyDo(() => carry("enrich", "writer"));
    });
    wdPrimed = true;
    const ids = new Set(jobsData.pending.map((j) => j.id));
    const finished = [...prevPendingIds].some((id) => !ids.has(id));
    prevPendingIds = ids;
    renderJobChip();
    if (finished) { loadDrafts(); loadReplies(false); }       // kész munka: azonnal frissítjük, amit érint
    renderAccepted(); renderSuggest(false);
  } catch (_) {}
}
setInterval(() => { if (!document.hidden) loadJobs(); }, 3000);
async function pollJob(jid, timeoutMs = 600000) {
  const t0 = Date.now();
  while (Date.now() - t0 < timeoutMs) {
    await new Promise((r) => setTimeout(r, 2500));
    try { const j = (await (await fetch("/api/job?id=" + encodeURIComponent(jid), { cache: "no-store" })).json()).job; if (j && j.status === "done") return j; if (j && j.status === "failed") return j; } catch (_) {}
  }
  return null;
}
const twoSentences = (t) => { const s = String(t || "").trim().split(/(?<=[.!?])\s+/); return s.slice(0, 2).join(" "); };

/* ================= elfogadott leadek (kosár) és email-keresés ================= */
let draftsData = { drafts: [], signature: "", mailbox: "" };
const accBox = $("#accepted");
let emNval = 5;
function renderAccepted(force) {
  if (!snap) return;
  if (!force && accBox.contains(document.activeElement)) return;      // gépelés közben nem rajzoljuk újra
  const acc = snap.leads.filter((l) => l.state !== "Failed").slice().reverse();
  const withMail = acc.filter((l) => l.email).length;
  const inBasket = acc.filter((l) => !l.email && l.state !== "No Email Found" && !l.skipped).length;
  const draftBy = new Map(draftsData.drafts.map((d) => [d.deal, d]));
  const bc = lastMon && lastMon.bettercontact;
  const credits = bc && bc.ok ? bc.balance : null;
  const keep = accBox.scrollTop;
  const got = acc.filter((l) => l.email && !l.skipped);
  const table = got.length ? `<div class="bar" style="margin-bottom:6px"><div class="info"><b>Begyűjtött emailek (${got.length})</b>: az email, a cég neve, az ügyfél neve és 2 mondat a vállalkozásról.</div>
    <button class="btn" data-act="copymails">Emailek másolása</button><button class="btn" data-act="csv">Lista exportja (CSV)</button></div>
    <table class="table"><thead><tr><th>EMAIL</th><th>CÉG · ÜGYFÉL</th><th>A VÁLLALKOZÁSRÓL</th></tr></thead><tbody>${got.map((l) =>
      `<tr><td class="em">${esc(l.email)}</td><td class="co"><b>${esc(l.company || "(cég neve nincs)")}</b><span>${esc(l.name)}${l.title ? ", " + esc(hu(l.title)) : ""}</span></td><td>${esc(twoSentences(hu(l.reason)))}</td></tr>`).join("")}</tbody></table>
    <div class="bar" style="margin-top:14px"></div>` : "";
  accBox.innerHTML = table + `<div class="bar"><div class="info"><b>${acc.length}</b> elfogadott lead, ebből <b>${withMail}</b>-nak már megvan az email címe, <b>${inBasket}</b> a kosárban vár email-keresésre.${credits !== null ? ` BetterContact kredit: <b>${credits}</b>.` : ""}</div></div>` +
    (acc.length ? acc.map((l) => {
      const d = draftBy.get(l.id);
      const writing = pendingFor("write_draft", l.id);
      const act = l.email ? (d ? `<button class="btn" data-act="open" data-deal="${l.id}">${d.status === "sent" ? "Levél megnyitása" : "Tervezet megnyitása"}</button>` : writing ? '<span class="pendchip">Claude írja a levelet...</span>' : `<button class="btn pri" data-act="write" data-deal="${l.id}">Levél megírása</button>`) : "";
      return `<div class="card acc"><div><h4>${esc(l.name)} ${l.skipped && !(d && d.status === "sent") ? `<span class="chip no" title="${esc(l.skip_reason)}">kihagyva: ${esc(l.skip_reason || "ismétlődő cég")}</span>` : d && d.status === "sent" ? '<span class="chip mail">levél elküldve</span>' : l.email ? '<span class="chip ok">email megvan</span>' : l.state === "No Email Found" ? '<span class="chip wait">nem találtam emailt</span>' : '<span class="chip wait">kosárban</span>'}</h4><div class="meta">${esc(hu(l.title))}${l.company ? " · " + esc(l.company) : ""}${l.domain ? " · " + esc(l.domain) : ""}</div></div><div>${act}</div><div class="mail ${l.email ? "" : "none"}">${l.email ? esc(l.email) : "még nincs email cím"}</div><div class="why">${esc(hu(l.reason))}</div></div>`;
    }).join("") : '<div class="empty">Még nincs elfogadott lead. Indítsd el a keresést fent.</div>');
  accBox.scrollTop = keep;
}
accBox.addEventListener("input", (e) => { if (e.target.id === "emN") emNval = clamp(parseInt(e.target.value, 10) || 1, 1, 50); });
accBox.addEventListener("click", async (e) => {
  const b = e.target.closest("[data-act]"); if (!b) return;
  const act = b.dataset.act, deal = Number(b.dataset.deal);
  if (act === "copymails") {
    const list = snap.leads.filter((l) => l.state !== "Failed" && l.email && !l.skipped).map((l) => l.email).join("\n");
    try { await navigator.clipboard.writeText(list); toast("Az emailek a vágólapra kerültek"); } catch (_) { toast("A másolás nem sikerült, használd a CSV exportot."); }
    return;
  }
  if (act === "csv") {
    const rows = [["email", "ceg", "ugyfel", "beosztas", "weboldal", "2_mondat_a_vallalkozasrol"]].concat(snap.leads.filter((l) => l.state !== "Failed" && l.email && !l.skipped).map((l) => [l.email, l.company, l.name, hu(l.title), l.domain, twoSentences(hu(l.reason))]));
    const csv = "﻿" + rows.map((r) => r.map((c) => '"' + String(c ?? "").replace(/"/g, '""') + '"').join(",")).join("\r\n");
    const a = document.createElement("a"); a.href = URL.createObjectURL(new Blob([csv], { type: "text/csv;charset=utf-8" })); a.download = "elfogadott_leadek.csv"; a.click(); setTimeout(() => URL.revokeObjectURL(a.href), 4000);
  } else if (act === "emails") {
    const n = clamp(emNval, 1, 50), bc = lastMon && lastMon.bettercontact, cr = bc && bc.ok ? bc.balance : null;
    if (cr === 0) { toast("Elfogyott a BetterContact kredit."); return; }
    if (!confirm(`Legfeljebb ${n} BetterContact kreditet használ el (1 kredit = 1 megtalált email cím).${cr !== null ? ` Most ${cr} kredited van.` : ""}\nFolytatod?`)) return;
    const r = await post("/api/find", { n, emails: true });
    toast(r.ok ? `Email-keresés indul: legfeljebb ${n} kredit` : r.msg); poll();
  } else if (act === "write") {
    b.disabled = true; b.textContent = "Kérem...";
    const r = await post("/api/draft/new", { deal, api: apiMode() });
    if (!r.ok) { toast(r.msg); b.disabled = false; b.textContent = "Levél megírása"; return; }
    if (r.queued) { toast("Claude megírja a levelet, a Jóváhagyás fülön jelenik meg."); await loadJobs(); renderAccepted(true); return; }
    await loadDrafts(); showTab("approve"); playDraft({ subject: r.draft.subject, body: r.draft.body, name: r.draft.name, email: r.draft.to });
    const el = draftEls.get(deal); if (el) el.scrollIntoView({ block: "nearest" });
  } else if (act === "open") { showTab("approve"); const el = draftEls.get(deal); if (el) el.scrollIntoView({ block: "center" }); }
});

/* ================= jóváhagyás: a levelet te olvasod el, módosíthatod, és te hagyod jóvá ================= */
const apBox = $("#approve"), draftEls = new Map();
const STATUS_HU = { draft: ["rád vár, még nem ment el", "wait"], sending: ["küldés megszakadt, nézd meg az Elküldött mappát", "no"], sent: ["elküldve", "ok"] };
const fmtTime = (ts) => new Date(ts * 1000).toLocaleString("hu-HU", { hour12: false });
const dst = (d) => (d.updated || d.created) + "|" + reviewStamp(d.review);
function draftHtml(d) {
  const st = STATUS_HU[d.status] || STATUS_HU.draft, locked = d.status === "sent" || d.status === "sending";
  const note = d.status === "sent" ? `Elküldve: ${fmtTime(d.sent_at)}${d.copy ? ". " + d.copy : ""}.` : d.error ? d.error : "";
  return `<h4>${esc(d.name)} <span class="chip ${st[1]}">${st[0]}${d.edited && !locked ? ", általad módosítva" : ""}</span>${pendingFor("write_draft", d.deal) ? ' <span class="pendchip">Az író újraírja...</span>' : ""}</h4>
    <div class="meta">${esc(d.to)} · ${esc(hu(d.title))}${d.company ? " · " + esc(d.company) : ""}</div>${locked ? "" : reviewNote(d.review, "draft")}
    <label>TÁRGY</label><input class="d-subj" maxlength="200" value="${esc(d.subject)}" ${locked ? "readonly" : ""}>
    <label>A LEVÉL SZÖVEGE (szlovákul, ez megy ki)</label><textarea class="d-body" spellcheck="true" ${locked ? "readonly" : ""}>${esc(d.body)}</textarea>
    ${draftsData.signature ? `<div class="sig">${esc(draftsData.signature)}</div>` : ""}
    <div class="hu"></div>
    ${locked ? "" : '<div class="btns"><button class="btn ok" data-act="send" title="Elküldi a levelet">✓ Küldés</button><button class="btn" data-act="save">Mentés</button><button class="btn" data-act="regen">Újraírás</button><button class="btn" data-act="regenapi" title="Csak kézzel: az API írja újra, kredit fogy, jóváhagyást kér">↻ Újraírás API-val</button><button class="btn" data-act="agyrev" title="Az Agy újra átnézi a mostani szöveget">🧠 Agy, nézd meg újra</button><button class="btn no" data-act="trash">🗑 Kuka</button></div>'}
    <div class="dmsg ${d.status === "sent" ? "ok" : d.error ? "err" : ""}" role="status">${esc(note)}</div>`;
}
function updateDraftHu(el, d) {
  const h = hu(d.body), box = el.querySelector(".hu");
  box.innerHTML = h && h !== d.body ? "<b>Magyarul (a mentett változat):</b><br>" + esc(h) : "";
  box.hidden = !box.innerHTML;
}
function renderDrafts() {
  const list = draftsData.drafts.filter((d) => d.status === "draft" || d.status === "sending"), pending = list.filter((d) => d.status === "draft").length;
  $("#apCount").textContent = pending ? String(pending) : "";
  let info = $("#apInfo");
  if (!info) { info = document.createElement("div"); info.id = "apInfo"; info.className = "bar"; apBox.prepend(info); }
  info.innerHTML = `<div class="info"><b>Semmi nem megy ki, amíg te nem pipálod.</b> A <b>✓ Küldés</b> gomb azonnal kiküldi az adott levelet. Módosítás után nyomj <b>Mentés</b>-t. Ha nem kell, a <b>Kuka</b> eldobja. Ma elküldve: <b>${draftsData.sent_today || 0}</b> / ${draftsData.daily_cap || 20} (napi korlát a postafiókod védelmére).</div>
    <div class="info" style="margin-top:2px"><b>A leveleket Claude Code írja</b> (az API-kredit nem fogy): minden új, emailes leadre magától megírja, és az <b>Újraírás</b> gomb is hozzá megy. <b>Az író után az Agy ellenőrzi</b> mindet, a döntése a levél fölött látszik (Agy fül). ${jobsData.pending.length ? `Most <b>${jobsData.pending.length}</b> feladat vár rajta.` : ""}</div>
    `;
  if (!list.length) { if (!apBox.querySelector(".empty")) apBox.insertAdjacentHTML("beforeend", '<div class="empty">Még nincs levéltervezet. Az <b>Elfogadottak</b> fülön, ha egy leadnek már van email címe, a <b>Levél megírása</b> gombbal megíratod. Itt olvasod el és módosítod.</div>'); draftEls.forEach((el) => el.remove()); draftEls.clear(); return; }
  const empty = apBox.querySelector(".empty"); if (empty) empty.remove();
  list.forEach((d, i) => {
    let el = draftEls.get(d.deal);
    if (!el) {
      el = document.createElement("div"); el.dataset.deal = d.deal; el.className = "card draft " + d.status; el.innerHTML = draftHtml(d); el._upd = dst(d);
      draftEls.set(d.deal, el); apBox.insertBefore(el, apBox.children[i + 1] || null);
    } else if (dst(d) !== el._upd && !el.contains(document.activeElement)) {
      el.className = "card draft " + d.status; el.innerHTML = draftHtml(d); el._upd = dst(d);
    }
    updateDraftHu(el, d);
  });
  draftEls.forEach((el, id) => { if (!list.some((d) => d.deal === id)) { el.remove(); draftEls.delete(id); } });
}
/* Automatikus levélírás: ha egy elfogadott leadnek megvan az email címe, az író megírja a tervezetet.
   Küldeni ez soha nem küld, a levél a Jóváhagyás fülön vár rád. */
function autoDraftOn() { return !apiMode(); }            // a feladatsor mindig megy (Claude Code ír); API-módban az automatika nem fogyaszt kreditet magától
apBox.addEventListener("change", (e) => { if (e.target.id === "apiMode") { try { localStorage.setItem("apiMode", e.target.checked ? "1" : "0"); } catch (_) {} toast(e.target.checked ? "API-mód: az újraírás kreditet fogyaszt" : "Újra Claude Code ír, kredit nélkül"); } });
const autoTried = new Set();
let autoBusy = false, autoToastAt = 0;
async function autoDraft() {
  if (autoBusy || !snap || !autoDraftOn()) return;
  const todo = snap.leads.filter((l) => l.state !== "Failed" && l.email && !l.skipped && !autoTried.has(l.id) && !draftsData.drafts.some((d) => d.deal === l.id));
  if (!todo.length) return;
  autoBusy = true;
  try {
    for (const l of todo.slice(0, 3)) {
      autoTried.add(l.id);
      const r = await post("/api/draft/new", { deal: l.id });
      if (r.ok && r.queued) {
        if (Date.now() - autoToastAt > 20000) { autoToastAt = Date.now(); toast("Claude megírja az új leveleket, a Jóváhagyás fülön jelennek meg."); }
        loadJobs();
      }
    }
  } finally { autoBusy = false; }
}
async function loadDrafts() {
  try { draftsData = await (await fetch("/api/drafts", { cache: "no-store" })).json(); renderDrafts(); agyWatchDrafts(); renderMails(false); renderTrash(); renderAccepted(); if (snap) renderCounters(snap); } catch (_) {}
}
dynamic.add(() => { draftEls.forEach((el, id) => { const d = draftsData.drafts.find((x) => x.deal === id); if (d) updateDraftHu(el, d); }); renderAccepted(); });
apBox.addEventListener("click", async (e) => {
  const b = e.target.closest("[data-act]"); if (!b) return;
  const el = b.closest(".draft"), deal = Number(el.dataset.deal), act = b.dataset.act;
  const msg = el.querySelector(".dmsg"), say2 = (t, cls) => { msg.textContent = t; msg.className = "dmsg " + (cls || ""); };
  const subject = el.querySelector(".d-subj").value, body = el.querySelector(".d-body").value;
  b.disabled = true;
  try {
    if (act === "regen") {
      const cur = draftsData.drafts.find((x) => x.deal === deal);
      if (cur && cur.edited && !confirm("Módosítottad ezt a levelet. Az újraírás felülírja. Folytatod?")) return;
      const note = prompt("Mit változtasson Claude az újraírásnál? (Üresen hagyhatod, akkor új, más változatot ír. Például: rövidebb legyen, a szalon vendégeire mutasson rá.)", "");
      if (note === null) return;
      say2("Kérem az újraírást...");
      const r = await post("/api/draft/new", { deal, force: true, instruction: note, api: apiMode() });
      if (!r.ok) { say2(r.msg, "err"); return; }
      if (r.queued) { say2("Claude újraírja, pár percen belül megjelenik itt (nem kell frissíteni).", "ok"); await loadJobs(); return; }
      await loadDrafts(); const n = draftEls.get(deal); if (n) { n.innerHTML = draftHtml(r.draft); n._upd = dst(r.draft); updateDraftHu(n, r.draft); }
      playDraft({ subject: r.draft.subject, body: r.draft.body, name: r.draft.name, email: r.draft.to });
      return;
    }
    if (act === "regenapi") {
      if (!confirm("Az API írja újra ezt a levelet. Ez Anthropic API-kreditet fogyaszt.\n\nJóváhagyod?")) return;
      const note = prompt("Mit változtasson az újraírásnál? (Üresen hagyhatod.)", ""); if (note === null) return;
      say2("Az API írja a levelet...");
      const r = await post("/api/draft/new", { deal, force: true, instruction: note, api: true });
      if (!r.ok) { say2(r.msg || "Nem sikerült.", "err"); return; }
      await loadDrafts(); popup("Az API megírta a levelet, nézd át. Küldés csak a te jóváhagyásoddal.", "ok"); return;
    }
    if (act === "agyrev") {
      const r = await post("/api/agy/review", { kind: "draft", ref: String(deal) });
      say2(r.ok ? "Az Agy újra átnézi, pár perc." : "Most nem kérhető újra ellenőrzés (az Agy ki van kapcsolva, vagy a levél már elment).", r.ok ? "ok" : "err"); loadJobs(); loadDrafts(); return;
    }
    if (act === "send") {
      const cur = draftsData.drafts.find((x) => x.deal === deal);
      const rvs = cur && cur.review ? cur.review.status : "off";
      const warn = rvs === "approved" || rvs === "off" ? "" : `\n\nFIGYELEM: az Agy még nem hagyta jóvá ezt a levelet (${{ pending: "ellenőrzés alatt", rewriting: "újraírásra visszaadta", asked: "kérdése van", edited: "te módosítottad" }[rvs] || rvs}).`;
      if (!confirm(`Elküldöm ezt a levelet?\n\nKinek: ${cur ? cur.to : ""}\nTárgy: ${subject}${warn}\n\nA küldést nem lehet visszavonni.`)) return;
      say2("Küldöm...");
      const r = await post("/api/draft/send", { deal, subject, body, confirm: true });
      if (!r.ok) { say2(r.msg, "err"); return; }
      const idx = draftsData.drafts.findIndex((x) => x.deal === deal); if (idx >= 0) draftsData.drafts[idx] = r.draft;
      el.remove(); draftEls.delete(deal);
      toast("Elküldve: " + r.draft.to + ". A Levelek fülön találod."); renderDrafts(); renderMails(true); renderCounters(snap); renderAccepted(true);
      playSent({ to: r.draft.to, subject: r.draft.subject, body: r.draft.body });
      return;
    }
    if (act === "trash") {
      if (!confirm("Kukába teszed ezt a levelet? (nem megy ki)")) return;
      const r = await post("/api/draft/save", { deal, subject, body, status: "trashed" });
      if (!r.ok) { say2(r.msg, "err"); return; }
      el.remove(); draftEls.delete(deal); toast("Kukába téve, a Kuka fülön megtalálod."); await loadDrafts();
      return;
    }
    const r = await post("/api/draft/save", { deal, subject, body, status: "draft" });
    if (!r.ok) { say2(r.msg, "err"); return; }
    hu(r.draft.body); say2("✓ Elmentve " + nowHM() + ". A levél még nem ment el, a ✓ Küldés gomb küldi ki.", "ok"); popup("Elmentve: a levél módosítása", "ok");
    el._upd = dst(r.draft);
    el.querySelector("h4").innerHTML = `${esc(r.draft.name)} <span class="chip ${STATUS_HU.draft[1]}">${STATUS_HU.draft[0]}${r.draft.edited ? ", általad módosítva" : ""}</span>`;
    const idx = draftsData.drafts.findIndex((x) => x.deal === deal); if (idx >= 0) draftsData.drafts[idx] = r.draft;
    updateDraftHu(el, r.draft);
  } finally { b.disabled = false; }
});
setInterval(() => { if (!document.hidden) loadDrafts(); }, 2000);   // folyamatosan frissül

/* ================= VÁLASZOK: az ügyfelek válaszai (a postafiókodból, csak olvasás) ================= */
let repliesData = { items: [], checked: 0, error: "" };
let dncData = { entries: [] };
let seenReplies = new Set();
try { seenReplies = new Set(JSON.parse(localStorage.getItem("seenReplies") || "[]")); } catch (_) {}
let repliesFirst = true, replySig = "";
const saveSeen = () => { try { localStorage.setItem("seenReplies", JSON.stringify([...seenReplies].slice(-500))); } catch (_) {} };
const composeOpen = new Map();      // válasz azonosító -> a már beírt szöveg (újrarajzoláskor sem vész el)
const repBox = $("#replies");
function renderReplies(force) {
  const items = repliesData.items, unseen = items.filter((x) => !seenReplies.has(x.id)).length;
  $("#rpCount").textContent = unseen ? String(unseen) : "";
  const sig = items.map((x) => x.id + (seenReplies.has(x.id) ? 1 : 0) + ((x.answers || []).length) + (x.decline ? "d" : "")).join("|") + ":" + TR.size + ":" + repliesData.error + ":" + [...composeOpen.keys()].join(",") + ":" + dncData.entries.map((e) => e.at).join(",");
  if (!force && sig === replySig) return;
  if (!force && repBox.contains(document.activeElement) && document.activeElement.tagName === "TEXTAREA") return;   // gépelés közben nem rajzoljuk újra
  replySig = sig;
  const keep = repBox.scrollTop;
  const status = repliesData.error ? `<div class="empty" style="color:var(--red)">${esc(repliesData.error)}</div>` : "";
  repBox.innerHTML = status + (items.length ? items.map((x) => {
    const bounce = x.kind === "bounce";
    const chip = bounce ? '<span class="chip no">visszapattant</span>' : x.decline ? '<span class="chip no">nem érdekli, tiltólistán</span>' : '<span class="chip in">válasz</span>';
    const answered = (x.answers || []).map((a) => `<div class="hu" style="margin-top:10px"><b>Te válaszoltál (${esc(fmtTime(a.at))}):</b><br>${esc(a.body)}</div>`).join("");
    const open = composeOpen.has(x.id);
    const compose = open ? `<div class="compose" data-id="${esc(x.id)}"><label style="display:block;font-size:11px;letter-spacing:.06em;color:var(--muted);margin:10px 0 4px">A VÁLASZOD (szlovákul megy ki; írhatsz magyarul is, és lefordítom)</label><textarea class="c-body" rows="7" style="width:100%;font:inherit;font-size:13px;color:var(--text);background:rgba(255,255,255,.06);border:1px solid var(--line);border-radius:10px;padding:8px 10px;line-height:1.5">${esc(composeOpen.get(x.id))}</textarea>${draftsData.signature ? `<div class="sig" style="margin:8px 0 0;padding:8px 10px;border-left:2px solid var(--line);font-size:12px;color:var(--muted);white-space:pre-line">${esc(draftsData.signature)}</div>` : ""}<div class="btns" style="display:flex;flex-wrap:wrap;gap:7px;margin-top:10px"><button class="btn ok" data-act="rsend" data-id="${esc(x.id)}">✓ Küldés</button><button class="btn" data-act="rsuggest" data-id="${esc(x.id)}">✨ AI-javaslat</button><button class="btn" data-act="rtosk" data-id="${esc(x.id)}">→ Szlovákra fordít</button><button class="btn" data-act="rcancel" data-id="${esc(x.id)}">Mégse</button></div><div class="dmsg" style="min-height:18px;margin-top:8px;font-size:12px"></div></div>` : "";
    const actions = bounce ? "" : `<div class="btns" style="display:flex;flex-wrap:wrap;gap:7px;margin-top:10px"><button class="btn pri" data-act="rreply" data-id="${esc(x.id)}">↩ Válasz</button>${x.decline ? "" : `<button class="btn" data-act="rdnc" data-id="${esc(x.id)}" title="Ez a cég soha többé nem kap ajánlatot">🚫 Nem érdekli</button>`}<button class="btn no" data-act="rdel" data-id="${esc(x.id)}">🗑 Törlés</button></div>`;
    return `<div class="card ${seenReplies.has(x.id) ? "" : "unread"}"><h4>${esc(x.subject || "(tárgy nélkül)")} ${chip}${(x.answers || []).length ? ' <span class="chip ok">megválaszolva</span>' : ""}</h4><div class="meta">${esc(x.from)} · ${esc(fmtTime(x.at))}</div><p>${esc(x.body || "(üres szöveg)")}</p>${huBlock(x.body)}${answered}${bounce ? '<div class="dmsg" style="margin-top:8px;font-size:12px;color:var(--red)">Ez a levél nem ért célba (visszapattant). Ellenőrizd a címet.</div>' : ""}${actions}${compose}</div>`;
  }).join("") : '<div class="empty">Még nem érkezett válasz. Amint egy ügyfél válaszol a kiküldött levelekre, itt jelenik meg (a postafiókodat percenként nézi át, csak olvasva, semmit nem jelöl olvasottnak).</div>');
  const dnc = dncData.entries;
  repBox.innerHTML += `<div class="bar" style="margin-top:16px"><div class="info"><b>Tiltólista (${dnc.length})</b>: aki nemet mondott, az a cég soha többé nem kap ajánlatot, és a program nem költ rá email-keresésre sem. Ha a válaszban "nie" vagy hasonló szerepel, magától ide teszi.</div></div>` +
    (dnc.length ? dnc.map((e) => `<div class="card"><h4>${esc(e.company || e.email)} <span class="chip no">nem kap ajánlatot</span></h4><div class="meta">${esc(e.email)}${e.domain ? " · " + esc(e.domain) : ""} · ${esc(e.reason)} · ${esc(fmtTime(e.at))}</div>${e.message ? `<p><b style="color:var(--muted);font-weight:600">Amit visszaírt${e.subject ? " (" + esc(e.subject) + ")" : ""}:</b><br>${esc(e.message)}</p>${huBlock(e.message)}` : '<p style="color:var(--muted)">Nincs mentett üzenet ehhez a bejegyzéshez.</p>'}<div class="btns" style="display:flex;margin-top:8px"><button class="btn" data-act="dncrm" data-at="${e.at}">↩ Visszavétel a tiltólistáról (csak te teheted)</button></div></div>`).join("") : '<div class="empty" style="padding:6px 4px">A tiltólista üres.</div>');
  repBox.scrollTop = keep;
}
repBox.addEventListener("input", (e) => { if (e.target.classList.contains("c-body")) composeOpen.set(e.target.closest(".compose").dataset.id, e.target.value); });
repBox.addEventListener("click", async (e) => {
  const b = e.target.closest("[data-act]"); if (!b) return;
  const id = b.dataset.id, act = b.dataset.act, card = b.closest(".card");
  const msg = (t, cls) => { const m = card.querySelector(".compose .dmsg"); if (m) { m.textContent = t; m.style.color = cls === "err" ? "var(--red)" : cls === "ok" ? "var(--green)" : "var(--muted)"; } };
  const ta = card.querySelector(".c-body");
  if (act === "dncrm") {
    if (!confirm("Visszaveszed ezt a céget a tiltólistáról? Újra kaphat ajánlatot.")) return;
    await post("/api/dnc/remove", { at: Number(b.dataset.at) }); toast("Visszavéve a tiltólistáról"); await loadReplies(false); renderReplies(true); return;
  }
  if (act === "rdnc") {
    if (!confirm("Nem érdekli őket? Ez a cég soha többé nem kap ajánlatot, és nem költünk rá email-keresést.")) return;
    const r = await post("/api/dnc/add", { id }); if (!r.ok) { toast(r.msg || "Nem sikerült."); return; }
    toast("Tiltólistára tettem: nem kap többé ajánlatot"); await loadReplies(false); renderReplies(true); return;
  }
  if (act === "rreply") { if (!composeOpen.has(id)) composeOpen.set(id, ""); renderReplies(true); const t = repBox.querySelector(`.compose[data-id="${CSS.escape(id)}"] textarea`); if (t) t.focus(); return; }
  if (act === "rcancel") { composeOpen.delete(id); renderReplies(true); return; }
  if (act === "rdel") {
    if (!confirm("Kukába teszed ezt a választ? (Az Outlook postafiókodból nem törlődik.)")) return;
    const r = await post("/api/reply/delete", { id, deleted: true }); if (!r.ok) { toast(r.msg); return; }
    composeOpen.delete(id); toast("A válasz a Kukába került."); await loadReplies(false); renderReplies(true); renderTrash(true); return;
  }
  if (act === "rsuggest") {
    b.disabled = true; msg("Kérem a javaslatot...");
    const r = await post("/api/reply/suggest", { id, api: apiMode() }); b.disabled = false;
    if (!r.ok) { msg(r.msg, "err"); return; }
    if (r.queued) { msg("Claude megírja a javaslatot, a Javaslatok fülön jelenik meg.", "ok"); await loadJobs(); return; }
    composeOpen.set(id, r.body); ta.value = r.body; msg("Javaslat kész. Olvasd át, módosítsd, és pipáld a Küldést.", "ok"); return;
  }
  if (act === "rtosk") {
    if (!ta.value.trim()) { msg("Előbb írj valamit.", "err"); return; }
    b.disabled = true; msg("Kérem a fordítást...");
    const r = await post("/api/reply/tosk", { text: ta.value, api: apiMode() });
    if (!r.ok) { b.disabled = false; msg(r.msg, "err"); return; }
    let out = r.body;
    if (r.queued) {                                   // Claude Code fordítja: megvárjuk
      msg("Claude fordítja szlovákra, pár másodperc..."); await loadJobs();
      const j = await pollJob(r.job);
      out = j && j.status === "done" && j.result ? j.result.body : null;
    }
    b.disabled = false;
    if (!out) { msg("A fordítás nem készült el. Próbáld újra.", "err"); return; }
    composeOpen.set(id, out); const t2 = repBox.querySelector(`.compose[data-id="${CSS.escape(id)}"] textarea`); if (t2) t2.value = out;
    msg("Lefordítva szlovákra. Olvasd át, mielőtt elküldöd.", "ok"); return;
  }
  if (act === "rsend") {
    const text = ta.value.trim(); if (!text) { msg("A válasz szövege üres.", "err"); return; }
    const x = repliesData.items.find((q) => q.id === id);
    const srs = x && x.suggestion && x.suggestion.review ? x.suggestion.review.status : "off";
    const swarn = srs === "approved" || srs === "off" ? "" : "\n\nFIGYELEM: az Agy még nem hagyta jóvá ezt a választ (" + ({ pending: "ellenőrzés alatt", rewriting: "újraírásra visszaadta", asked: "kérdése van" }[srs] || srs) + ").";
    if (!confirm(`Elküldöm ezt a választ?\n\nKinek: ${x ? x.from_addr : ""}\nTárgy: Re: ${x ? x.subject.replace(/^re:\s*/i, "") : ""}${swarn}\n\nA küldést nem lehet visszavonni.`)) return;
    b.disabled = true; msg("Küldöm...");
    const r = await post("/api/reply/send", { id, body: text, confirm: true }); b.disabled = false;
    if (!r.ok) { msg(r.msg, "err"); return; }
    composeOpen.delete(id); toast("A válasz elment" + (x ? ": " + x.from_addr : "")); await loadReplies(false); renderReplies(true);
    setWork("sender", 2.4, "küld"); pulseAgent("sender");
  }
});
async function loadReplies(refresh) {
  try {
    const d = await (await fetch("/api/replies" + (refresh ? "?refresh=1" : ""), { cache: "no-store" })).json();
    try { dncData = await (await fetch("/api/dnc", { cache: "no-store" })).json(); } catch (_) {}
    const known = new Set(repliesData.items.map((x) => x.id));
    repliesData = d;
    if (!repliesFirst) {
      d.items.filter((x) => !known.has(x.id) && x.kind === "reply").forEach((x) => { playReply({ from: x.from, subject: x.subject, body: x.body }); toast("Válasz érkezett: " + x.from); });
      d.items.filter((x) => !known.has(x.id) && x.kind === "bounce").forEach((x) => { feed("inbox", "Visszapattant levél: " + (x.subject || "")); toast("Egy levél visszapattant"); });
    }
    repliesFirst = false;
    renderReplies(false); renderSuggest(false); renderTrash(false); agyWatchReplies(); if (snap) renderCounters(snap);
  } catch (_) {}
}
dynamic.add(() => renderReplies(false));
setInterval(() => { if (!document.hidden) loadReplies(false); }, 15000);

/* ================= JAVASLATOK: Claude által megírt válaszok az ügyfelek leveleire ================= */
const sugBox = $("#suggest"), sugEdit = new Map(), sugAtSeen = new Map();
let sugSig = "", sugPrevNew = -1;
function renderSuggest(force) {
  const items = repliesData.items.filter((x) => x.kind === "reply" && !x.decline && !(x.answers || []).length);
  const cards = items.filter((x) => x.suggestion && x.suggestion.status === "new");
  const noSug = (x) => !(x.suggestion && x.suggestion.status === "new");
  const waiting = items.filter((x) => noSug(x) && (pendingFor("suggest_reply", x.id) || pendingFor("plan_reply", x.id) || ["planning", "writing"].includes((x.review || {}).status)));
  const asked = items.filter((x) => noSug(x) && (x.review || {}).status === "asked" && !waiting.includes(x));
  const ignored = items.filter((x) => noSug(x) && (x.review || {}).status === "ignored" && !waiting.includes(x));
  $("#sgCount").textContent = cards.length ? String(cards.length) : "";
  if (sugPrevNew >= 0 && cards.length > sugPrevNew) toast("Claude megírta a válaszod javaslatát: Javaslatok fül");
  sugPrevNew = cards.length;
  const sig = cards.map((x) => x.id + x.suggestion.at + reviewStamp(x.suggestion.review)).join("|") + "#" + waiting.map((x) => x.id + reviewStamp(x.review)).join("|") + "#" + asked.concat(ignored).map((x) => x.id + reviewStamp(x.review)).join("|") + ":" + TR.size + ":" + (draftsData.signature || "").length;
  if (!force && sig === sugSig) return;
  if (!force && sugBox.contains(document.activeElement) && document.activeElement.tagName === "TEXTAREA") return;
  sugSig = sig;
  const keep = sugBox.scrollTop;
  const sigHtml = draftsData.signature ? `<div class="sig" style="margin:8px 0 0;padding:8px 10px;border-left:2px solid var(--line);font-size:12px;color:var(--muted);white-space:pre-line">${esc(draftsData.signature)}</div>` : "";
  const ta = (id, v) => `<textarea class="s-body" data-id="${esc(id)}" rows="8" style="width:100%;font:inherit;font-size:13px;color:var(--text);background:rgba(255,255,255,.06);border:1px solid var(--line);border-radius:10px;padding:8px 10px;line-height:1.5">${esc(v)}</textarea>`;
  sugBox.innerHTML = `<div class="bar"><div class="info"><b>Az ügyfelek válaszaira itt készül a válasz.</b> Az Agy eldönti, mit kell válaszolni, a válaszíró megírja, az Agy ellenőrzi. Olvasd el, módosítsd, majd <b>✓ Elfogad és küld</b> (megerősítés után megy), vagy <b>↻ Újraírás</b>, vagy <b>🗑 Törlés</b>. Az Agy fülön kapcsolhatod be az automata válaszküldést (alapból ki van kapcsolva).</div></div>` +
    waiting.map((x) => `<div class="card"><h4>${esc(x.subject || "(tárgy nélkül)")} <span class="pendchip">Folyamatban...</span></h4><div class="meta">${esc(x.from)}</div>${reviewNote(x.review) || ""}<p>${esc(x.body)}</p></div>`).join("") +
    asked.concat(ignored).map((x) => `<div class="card"><h4>${esc(x.subject || "(tárgy nélkül)")} <span class="chip in">válasz érkezett</span></h4><div class="meta">${esc(x.from)} · ${esc(fmtTime(x.at))}</div>${reviewNote(x.review)}<p>${esc(x.body)}</p>${huBlock(x.body)}
      <div class="btns" style="display:flex;gap:7px;margin-top:8px"><button class="btn" data-sact="redo" data-id="${esc(x.id)}">${(x.review || {}).status === "ignored" ? "Mégis kérek javaslatot" : "↻ Újra tervezés"}</button></div><div class="dmsg" style="min-height:18px;margin-top:8px;font-size:12px"></div></div>`).join("") +
    cards.map((x) => {
      if (sugAtSeen.get(x.id) !== x.suggestion.at) { sugAtSeen.set(x.id, x.suggestion.at); sugEdit.delete(x.id); }
      const v = sugEdit.has(x.id) ? sugEdit.get(x.id) : x.suggestion.body;
      return `<div class="card draft" data-id="${esc(x.id)}"><h4>${esc(x.subject || "(tárgy nélkül)")} <span class="chip in">válasz érkezett</span>${pendingFor("suggest_reply", x.id) ? ' <span class="pendchip">A válaszíró újraírja...</span>' : ""}</h4><div class="meta">${esc(x.from)} · ${esc(fmtTime(x.at))}</div>${reviewNote(x.suggestion.review)}
        <p><b style="color:var(--muted);font-weight:600">Amit írt:</b><br>${esc(x.body)}</p>${huBlock(x.body)}
        <label style="display:block;font-size:11px;letter-spacing:.06em;color:var(--muted);margin:10px 0 4px">A VÁLASZ JAVASLATA (szlovákul, ez megy ki)</label>${ta(x.id, v)}${sigHtml}
        <div class="btns" style="display:flex;flex-wrap:wrap;gap:7px;margin-top:10px"><button class="btn ok" data-sact="accept" data-id="${esc(x.id)}">✓ Elfogad és küld</button><button class="btn" data-sact="redo" data-id="${esc(x.id)}">↻ Újraírás</button><button class="btn" data-sact="redoapi" data-id="${esc(x.id)}" title="Csak kézzel: az API írja, kredit fogy, jóváhagyást kér">↻ Újraírás API-val</button><button class="btn no" data-sact="del" data-id="${esc(x.id)}">🗑 Törlés</button></div><div class="dmsg" style="min-height:18px;margin-top:8px;font-size:12px"></div></div>`;
    }).join("") + (!cards.length && !waiting.length ? '<div class="empty">Most nincs megválaszolandó ügyfél-levél. Amint valaki válaszol, Claude megírja a válaszodat, és itt jelenik meg.</div>' : "");
  sugBox.scrollTop = keep;
}
sugBox.addEventListener("input", (e) => { if (e.target.classList.contains("s-body")) sugEdit.set(e.target.dataset.id, e.target.value); });
sugBox.addEventListener("click", async (e) => {
  const b = e.target.closest("[data-sact]"); if (!b) return;
  const id = b.dataset.id, act = b.dataset.sact, card = b.closest(".card"), msg = card.querySelector(".dmsg");
  const say3 = (t, c) => { msg.textContent = t; msg.style.color = c === "err" ? "var(--red)" : c === "ok" ? "var(--green)" : "var(--muted)"; };
  const bodyEl = card.querySelector(".s-body"), text = bodyEl ? bodyEl.value.trim() : "";
  const x = repliesData.items.find((q) => q.id === id);
  if (act === "del") {
    if (!confirm("Törlöd ezt a javaslatot? (A válasz a Válaszok fülön marad, onnan újat kérhetsz.)")) return;
    await post("/api/reply/suggest_dismiss", { id }); sugEdit.delete(id); toast("Javaslat törölve"); await loadReplies(false); renderSuggest(true); return;
  }
  if (act === "redoapi") {
    if (!confirm("Az API írja újra ezt a választ. Ez Anthropic API-kreditet fogyaszt.\n\nJóváhagyod?")) return;
    const note = prompt("Mit változtasson az API a válaszon? (Üresen hagyhatod.)", ""); if (note === null) return;
    say3("Az API írja a választ...");
    const r = await post("/api/reply/suggest", { id, instruction: note, api: true });
    if (!r.ok || !r.body) { say3(r.msg || "Nem sikerült.", "err"); return; }
    sugEdit.set(id, r.body); renderSuggest(true); popup("Az API megírta a választ, nézd át. Küldés csak a te jóváhagyásoddal.", "ok"); return;
  }
  if (act === "redo") {
    const note = prompt("Mit változtasson a válaszíró a javaslaton? (Üresen hagyhatod, akkor az Agy újra megtervezi a választ.)", ""); if (note === null) return;
    const r = await post("/api/reply/suggest", { id, instruction: note, api: apiMode() });
    if (!r.ok) { say3(r.msg, "err"); return; }
    say3("Dolgozunk rajta, pár percen belül itt lesz.", "ok"); await loadJobs(); return;
  }
  if (act === "accept") {
    if (!text) { say3("A válasz szövege üres.", "err"); return; }
    if (!confirm(`Elküldöm ezt a választ?\n\nKinek: ${x ? x.from_addr : ""}\nTárgy: Re: ${x ? x.subject.replace(/^re:\s*/i, "") : ""}\n\nA küldést nem lehet visszavonni.`)) return;
    b.disabled = true; say3("Küldöm...");
    const r = await post("/api/reply/send", { id, body: text, confirm: true }); b.disabled = false;
    if (!r.ok) { say3(r.msg, "err"); return; }
    sugEdit.delete(id); toast("A válasz elment" + (x ? ": " + x.from_addr : "")); await loadReplies(false); renderSuggest(true); renderReplies(true);
    setWork("sender", 2.4, "küld"); pulseAgent("sender");
  }
});

/* Nagy, jól látható felugró jelzés mentéskor (jobb felső sarok, a panel fölött): "✓ Elmentve" vagy hiba. Mindig megjelenik. */
let popTimer = 0;
function popup(text, kind = "ok") {
  let el = document.getElementById("savePop");
  if (!el) { el = document.createElement("div"); el.id = "savePop"; el.setAttribute("role", "status"); document.body.appendChild(el); }
  el.className = kind; el.innerHTML = `<b>${kind === "ok" ? "✓" : kind === "ask" ? "?" : "!"}</b><span>${esc(text)}</span>`;
  void el.offsetWidth; el.classList.add("show");
  clearTimeout(popTimer); popTimer = setTimeout(() => el.classList.remove("show"), kind === "ok" ? 3200 : kind === "ask" ? 10000 : 5200);
}
/* böngésző-értesítés (ha engedélyezed): akkor is jelez, ha másik lapon vagy */
function desktopNotify(title, body) { try { if ("Notification" in window && Notification.permission === "granted") new Notification(title, { body }); } catch (_) {} }
document.addEventListener("click", () => { try { if ("Notification" in window && Notification.permission === "default") Notification.requestPermission(); } catch (_) {} }, { once: true });
const nowHM = () => new Date().toLocaleTimeString("hu-HU", { hour: "2-digit", minute: "2-digit", second: "2-digit" });

/* ================= AGY: az író és a küldő közé ültetett ellenőr és karmester ================= */
const agyBox = $("#agy");
let agyData = { settings: {}, open: [], answered: [], lessons: [], facts: [], knowledge: "", files: { info: [], akcio: [] }, promo_empty: false };
const agyEditing = new Set(), agyDraft = new Map();
let agyNotify = null, agyNotifyMsg = "";
async function loadNotify() { try { agyNotify = await post("/api/notify/get", {}); } catch (_) {} }
let agySig = "", agyKnowDirty = false, agyLoaded = false, agyPrimedQ = false;
const agySeenQ = new Set();
const agyAnswers = new Map(), agyPreview = new Map(), agyMsg = { text: "", cls: "" };
const fmtSize = (n) => (n > 1048576 ? (n / 1048576).toFixed(1) + " MB" : Math.max(1, Math.round(n / 1024)) + " KB");
const AGY_ACCEPT = ".xlsx,.xlsm,.docx,.pptx,.pdf,.txt,.md,.markdown,.csv,.tsv,.json,.html,.htm,.xls,.doc";

/* jelvény egy levélen / válaszon: mit döntött az Agy */
function reviewNote(rv, kind) {
  if (!rv || rv.status === "off") return "";
  const M = {
    pending: ["Az Agy most ellenőrzi...", "wait"], planning: ["Az Agy megtervezi a választ...", "wait"], writing: ["A válaszíró írja a választ az Agy terve szerint...", "wait"],
    approved: ["Az Agy jóváhagyta", "ok"], rewriting: [`Az Agy visszaadta újraírásra (${rv.round || 1}. kör)`, "wait"], asked: ["Az Agy kérdez, vár a válaszodra", "no"],
    edited: ["Te módosítottad, az Agy korábbi döntése már nem érvényes", "wait"], ignored: ["Az Agy szerint erre nem kell válaszolni", "mail"],
  };
  const m = M[rv.status]; if (!m) return "";
  const lines = [];
  if (rv.notes) lines.push(esc(rv.notes));
  if (rv.status === "rewriting" && rv.instruction) lines.push("<b>Amit az írónak kért:</b> " + esc(rv.instruction));
  if (rv.status === "asked" && rv.question) lines.push("<b>A kérdése:</b> " + esc(rv.question) + ' <a href="#" data-goto="agy">Válaszolok az Agy fülön</a>');
  if (rv.auto) lines.push(rv.auto.ok ? "Automatikusan elküldve." : "Az automata küldés nem sikerült: " + esc(rv.auto.msg || ""));
  return `<div class="agynote ${m[1]}"><span class="chip ${m[1]}">🧠 ${m[0]}</span>${lines.length ? `<div class="agylines">${lines.join("<br>")}</div>` : ""}</div>`;
}
const reviewStamp = (rv) => (rv ? `${rv.status}:${rv.round || 0}:${rv.at ? Math.round(rv.at) : ""}` : "");

async function loadAgy() {
  try {
    if (!agyNotify) await loadNotify();
    agyData = await (await fetch("/api/agy", { cache: "no-store" })).json(); agyLoaded = true;
    $("#agCount").textContent = agyData.open.length ? String(agyData.open.length) : "";
    document.title = (agyData.open.length ? `(${agyData.open.length}) ` : "") + "Ügynök-tér";
    agyData.open.forEach((q) => {                               // új kérdés: felugró jelzés és értesítés, hogy "válaszra vár"
      if (agySeenQ.has(q.id)) return;
      agySeenQ.add(q.id);
      if (!agyPrimedQ) return;
      const what = q.kind === "reply" ? "ügyfél-válasz" : q.kind === "draft" ? "levél" : "tudás";
      popup("Az Agy válaszra vár (" + what + "): " + short(q.question, 110), "ask");
      desktopNotify("Az Agy válaszra vár", short(q.question, 160));
    });
    agyPrimedQ = true;
    renderAgy(false);
  } catch (_) {}
}
function renderAgy(force) {
  const a = agyData, st = a.settings || {};
  const brainJobs = jobsData.pending.filter((j) => ["plan_draft", "review_draft", "plan_reply", "review_reply", "read_file"].includes(j.type)).length;
  const sig = JSON.stringify([st, a.open.map((q) => q.id + (q.updated || 0)), a.answered.length, a.files, a.facts.map((f) => f.at), a.lessons.map((l) => l.at), a.promo_empty, brainJobs, [...agyPreview.keys()], agyMsg.text]);
  if (!force && sig === agySig) return;
  if (!force && agyBox.contains(document.activeElement) && ["TEXTAREA", "INPUT"].includes(document.activeElement.tagName)) return;
  agySig = sig;
  const keep = agyBox.scrollTop;
  const sw = (key, label, hint) => `<label class="agyswitch"><input type="checkbox" data-set="${key}" ${st[key] ? "checked" : ""}><span><b>${label}</b><small>${hint}</small></span></label>`;
  const fileList = (area) => {
    const items = a.files[area] || [];
    const body = items.map((f) => {
      const stat = f.status === "pending" ? '<span class="pendchip">Az Agy olvassa...</span>' : f.status === "read" ? "" : '<span class="pendchip">még nem olvasta</span>';
      const pv = agyPreview.get(area + "/" + f.name);
      return `<div class="agyfile"><div class="fn"><b>${esc(f.name)}</b> <span class="meta">${fmtSize(f.size)} · ${esc(fmtTime(f.at))} ${stat}</span></div>
        ${f.summary ? `<div class="agysum"><b>Ezt értette belőle:</b> ${esc(f.summary)}</div>` : ""}
        ${f.note ? `<div class="agywarn">${esc(f.note)}</div>` : ""}
        <div class="btns"><button class="btn" data-ag="preview" data-area="${area}" data-name="${esc(f.name)}">${pv !== undefined ? "Elrejt" : "Mit lát az Agy?"}</button><button class="btn no" data-ag="fdel" data-area="${area}" data-name="${esc(f.name)}">🗑 Törlés</button></div>
        ${pv !== undefined ? `<pre class="agypre">${esc(pv || "(üres)")}</pre>` : ""}</div>`;
    }).join("");
    const empty = area === "akcio" ? '<div class="agyempty"><b>Nincs akció.</b> Az Agy nem enged akciót vagy ajándékot a levélbe, amíg nem töltesz fel ide fájlt.</div>' : '<div class="agyempty">Még nincs feltöltött információ. Tölts fel árlistát, szabályokat, GYIK-ot (Excel, Word, PDF, szöveg, md).</div>';
    return `<div class="agysec"><h5>${area === "akcio" ? "JELENLEGI AKCIÓK" : "INFORMÁCIÓK (árak, szabályok, GYIK)"}</h5>
      <div class="info">${area === "akcio" ? "Az itt lévő fájlok az aktuális akciók. Ha törlöd, az akció megszűnik, és az Agy a függő leveleket újra átnézi." : "Ezekből tanul az Agy. Régit törölhetsz, újat feltölthetsz. Bármit elolvas: Excel, Word, PDF, PowerPoint, szöveg, md, CSV, JSON, HTML."}</div>
      ${body || empty}
      <div class="btns"><button class="btn pri" data-ag="upload" data-area="${area}">⬆ Fájl feltöltése</button></div>
      <input type="file" class="agyfileinput" data-area="${area}" accept="${AGY_ACCEPT}" multiple hidden></div>`;
  };
  const qHtml = a.open.map((q) => {
    const ctx = q.context || {}, tags = [ctx.company, ctx.name, ctx.file].filter(Boolean).map((t) => `<span class="chip mail">${esc(t)}</span>`).join(" ");
    const kindTxt = { draft: "levél", reply: "ügyfél-válasz", info: "tudás" }[q.kind] || q.kind;
    const val = agyAnswers.has(q.id) ? agyAnswers.get(q.id) : "";
    return `<div class="card agyq" data-q="${esc(q.id)}"><h4><span class="chip no">${kindTxt}</span> ${tags}</h4>
      <p>${esc(q.question)}</p>
      <textarea class="agyans" data-q="${esc(q.id)}" rows="3" placeholder="Írd ide a választ. Az Agy megjegyzi, és újra átnézi, amit megállított.">${esc(val)}</textarea>
      <div class="btns">${q.kind === "info" ? "" : `<label class="num" style="margin:0"><input type="checkbox" data-rem="${esc(q.id)}"> Mindig emlékezzen erre (általános tudás)</label>`}
        <button class="btn ok" data-ag="answer" data-q="${esc(q.id)}">✓ Válaszolok</button>
        ${q.kind === "info" ? `<button class="btn" data-ag="upload" data-area="info">⬆ Inkább fájlt töltök fel</button>` : q.kind === "draft" ? '<a class="btn" href="#" data-goto="approve">Megnyitom a levelet</a>' : '<a class="btn" href="#" data-goto="suggest">Megnyitom a választ</a>'}
        <button class="btn no" data-ag="dismiss" data-q="${esc(q.id)}">Kihagyom</button></div></div>`;
  }).join("");
  const dv = (k, d) => (agyDraft.has(k) ? agyDraft.get(k) : d);
  const facts = a.facts.map((f) => {
    const k = "f" + f.at, ed = agyEditing.has(k), ro = ed ? "" : "readonly";
    return `<div class="agyfact col ${ed ? "editing" : "saved"}"><input class="agyedit-q" data-fq="${f.at}" ${ro} value="${esc(dv(k + "q", f.q)).replace(/"/g, "&quot;")}" aria-label="Kérdés"><textarea class="agyedit" data-fa="${f.at}" ${ro} rows="4" aria-label="Válasz">${esc(dv(k + "a", f.a))}</textarea><div class="agyedit-btns">${ed ? `<button class="btn ok" data-ag="factsave" data-at="${f.at}">Mentés</button><button class="btn no" data-ag="factcancel" data-at="${f.at}">Mégse</button>` : `<span class="savedchip">✓ Mentve</span><button class="btn" data-ag="factedit" data-at="${f.at}">Módosítás</button><button class="btn no" data-ag="factdel" data-at="${f.at}" title="Elfelejti">Törlés</button>`}</div></div>`;
  }).join("");
  const lessons = a.lessons.map((l) => {
    const k = "l" + l.at, ed = agyEditing.has(k), ro = ed ? "" : "readonly", txt = l.kind === "answer" ? l.answer : l.after;
    const head = l.kind === "answer" ? `Kérdés: ${esc(l.topic)}` : l.kind === "reply_edit" ? "Átírtad az Agy által jóváhagyott választ, és kiküldted:" : l.kind === "own_reply" ? "Saját válaszod egy ügyfélnek:" : "Átírtad a levelet, és kiküldted:";
    return `<div class="agyfact col ${ed ? "editing" : "saved"}"><div><b>${head}</b></div><textarea class="agyedit" data-la="${l.at}" ${ro} rows="4" aria-label="Szöveg">${esc(dv(k, txt || ""))}</textarea><div class="agyedit-btns">${ed ? `<button class="btn ok" data-ag="lessonsave" data-at="${l.at}">Mentés</button><button class="btn no" data-ag="lessoncancel" data-at="${l.at}">Mégse</button>` : `<span class="savedchip">✓ Mentve</span><button class="btn" data-ag="lessonedit" data-at="${l.at}">Módosítás</button><button class="btn no" data-ag="lessondel" data-at="${l.at}" title="Elfelejti">Törlés</button>`}</div></div>`;
  }).join("");
  agyBox.innerHTML = `<div class="bar"><div class="info"><b>Az Agy ellenőrzi és irányítja a csapatot.</b> Az író megírja a levelet, az Agy átnézi (megszólítás, tisztelet, érthetőség, adatok, marketing, szabályok). Ha jó, jóváhagyja, ha nem, visszaadja az írónak és megmondja, mit javítson, ha nem tud valamit, megáll és kérdez. A válaszokat is ő tervezi meg, a válaszíró megírja, ő ellenőrzi. Az Agy Claude Code, ezért a beszélgetésnek nyitva kell lennie. ${brainJobs ? `Most <b>${brainJobs}</b> ellenőrzés vár rá.` : "Most nincs függő ellenőrzés."}</div></div>
    <div class="agysec"><h5>ÉRTESÍTÉS A TELEFONODRA (Telegram)</h5>
      <div class="info">Ha az Agynek kérdése van, érdeklődő ügyfél ír, valaki nemet mond, új levél jön vagy betelt a napi korlát, üzenetet kapsz a Telegramra. Minden fontos esemény a <b>fontos.log</b> fájlba is bekerül. Beállítás: Telegramon a @BotFather botnál hozz létre egy botot (a token kell), írj neki egy üzenetet, a chat azonosítódat a @userinfobot adja meg.</div>
      <div class="agyfact col"><input class="agyedit-q" id="ntToken" type="password" placeholder="${agyNotify && agyNotify.token_set ? "Bot token elmentve (…" + esc(agyNotify.token_tail) + "), újat csak cseréhez írj" : "Bot token"}" autocomplete="off"><input class="agyedit-q" id="ntChat" placeholder="Chat azonosító" value="${esc((agyNotify && agyNotify.chat_id) || "")}" autocomplete="off">
        <label class="agyswitch"><input type="checkbox" id="ntOn" ${agyNotify && agyNotify.enabled ? "checked" : ""}><span><b>Értesítés bekapcsolva</b><small>${esc(agyNotifyMsg)}</small></span></label>
        <div class="agyedit-btns"><button class="btn" data-ag="notifytest">Teszt-üzenet</button><button class="btn ok" data-ag="notifysave">Mentés</button></div></div></div>
    <div class="agysec"><h5>KAPCSOLÓK</h5>
      ${sw("enabled", "Az Agy ellenőrizzen minden levelet és választ", "Ha kikapcsolod, minden úgy megy, mint az Agy előtt: nincs ellenőrzés.")}
      ${sw("auto_send", "Automata levélküldés (jóváhagyás után magától kimegy)", "Alapból KI. Bekapcsolva az Agy által jóváhagyott levél 45 mp-es szünetekkel kimegy, a napi korláttal és minden védelemmel.")}
      ${sw("auto_reply", "Automata válaszküldés az ügyfeleknek", "Alapból KI. Bekapcsolva az Agy által jóváhagyott válasz magától kimegy az ügyfélnek.")}</div>
    <div class="agysec"><h5>KÉZI API-HASZNÁLAT (kredit fogy)</h5>
      <div class="info">Alapból mindent Claude Code csinál, kredit nélkül. Ha egyszer mégis az Anthropic API-t szeretnéd használni, itt indíthatod, és minden alkalommal jóváhagyást kér.</div>
      <div class="btns"><button class="btn" type="button" data-ag="findapi">▶ Lead-keresés API-val</button></div></div>
    <div class="agysec"><h5>AZ AGY KÉRDÉSEI ${a.open.length ? `(${a.open.length})` : ""}</h5>
      <div class="info">Amit az Agy nem tud, azt itt kérdezi. A válaszod megmarad, és legközelebb már tudja.</div>
      ${qHtml || '<div class="agyempty">Most nincs kérdése.</div>'}</div>
    ${fileList("akcio")}${fileList("info")}
    <div class="agysec"><h5>AZ AGY TUDÁSA (szabályok, te szerkeszted)</h5>
      <div class="info">Ez az Agy fő szabálygyűjteménye. A termékleírás és a levélminta is hozzá tartozik.</div>
      <textarea id="agyKnow" rows="14">${esc(a.knowledge || "")}</textarea>
      <div class="btns"><button class="btn ok" data-ag="knowsave">Mentés</button><span class="dmsg ${agyMsg.cls}" id="agyMsg">${esc(agyMsg.text)}</span></div></div>
    <div class="agysec"><h5>AMIT MEGMONDTÁL (állandó tudás)</h5>${facts || '<div class="agyempty">Még nincs.</div>'}</div>
    <div class="agysec"><h5>AMIT A JAVÍTÁSAIDBÓL TANULT</h5>
      <div class="info">Amit átírsz és kiküldesz, abból az Agy tanul. Törölheted, ha rossz példa.</div>${lessons || '<div class="agyempty">Még nincs.</div>'}</div>`;
  agyBox.scrollTop = keep;
}
agyBox.addEventListener("input", (e) => {
  const t = e.target;
  if (t.dataset.fa) agyDraft.set("f" + t.dataset.fa + "a", t.value);
  else if (t.dataset.fq) agyDraft.set("f" + t.dataset.fq + "q", t.value);
  else if (t.dataset.la) agyDraft.set("l" + t.dataset.la, t.value);
});
agyBox.addEventListener("input", (e) => {
  if (e.target.classList.contains("agyans")) agyAnswers.set(e.target.dataset.q, e.target.value);
  if (e.target.id === "agyKnow") {
    agyKnowDirty = true;
    const m = $("#agyMsg"); if (m) { m.textContent = "Módosítva, még nincs elmentve"; m.className = "dmsg warn"; }
    const b = agyBox.querySelector('[data-ag="knowsave"]'); if (b) b.classList.add("pri");
  }
});
agyBox.addEventListener("change", async (e) => {
  const t = e.target;
  if (t.dataset.set) {
    const key = t.dataset.set, on = t.checked, body = { [key]: on };
    if (on && key === "auto_send") { if (!confirm("Bekapcsolod az automata levélküldést?\n\nAz Agy által jóváhagyott levelek magától kimennek a vállalkozásoknak (45 mp szünetekkel, napi korláttal). Ezt nem lehet visszavonni egy-egy levélnél. Kikapcsolhatod bármikor.")) { t.checked = false; return; } body.confirm = true; }
    if (on && key === "auto_reply") { if (!confirm("Bekapcsolod az automata válaszküldést?\n\nAz Agy által jóváhagyott válaszok magától kimennek az ügyfeleknek. Kikapcsolhatod bármikor.")) { t.checked = false; return; } body.confirm = true; }
    const r = await post("/api/agy/settings", body);
    if (!r.ok) { t.checked = !on; toast(r.msg || "Nem sikerült"); return; }
    popup("Elmentve: " + (on ? "bekapcsolva" : "kikapcsolva"), "ok"); await loadAgy(); return;
  }
  if (t.classList.contains("agyfileinput")) {
    const area = t.dataset.area, files = [...t.files]; t.value = "";
    for (const f of files) {
      if (f.size > 8000000) { toast(f.name + ": túl nagy (legfeljebb 8 MB)"); continue; }
      const data = await new Promise((res, rej) => { const fr = new FileReader(); fr.onload = () => res(String(fr.result).split(",")[1] || ""); fr.onerror = rej; fr.readAsDataURL(f); }).catch(() => "");
      const r = await post("/api/agy/upload", { area, name: f.name, data });
      popup(r.ok ? "Feltöltve és elmentve: " + f.name : (r.msg || "Nem sikerült feltölteni"), r.ok ? "ok" : "err");
    }
    await loadAgy(); loadJobs(); loadDrafts();
  }
});
agyBox.addEventListener("click", async (e) => {
  const go = e.target.closest("[data-goto]");
  if (go) { e.preventDefault(); showTab(go.dataset.goto); return; }
  const b = e.target.closest("[data-ag]"); if (!b) return;
  const act = b.dataset.ag;
  if (act === "upload") { const inp = agyBox.querySelector(`.agyfileinput[data-area="${b.dataset.area}"]`); if (inp) inp.click(); return; }
  if (act === "answer") {
    const q = b.dataset.q, ta = agyBox.querySelector(`.agyans[data-q="${q}"]`), rem = agyBox.querySelector(`[data-rem="${q}"]`);
    const text = (ta ? ta.value : "").trim(); if (text.length < 2) { toast("Írj valamit válaszként."); return; }
    b.disabled = true; const r = await post("/api/agy/answer", { id: q, answer: text, remember: !!(rem && rem.checked) }); b.disabled = false;
    popup(r.ok ? "Elmentve: az Agy megjegyezte a válaszod" : (r.msg || "Nem sikerült"), r.ok ? "ok" : "err"); if (r.ok) agyAnswers.delete(q); await loadAgy(); loadJobs(); loadDrafts(); loadReplies(false); return;
  }
  if (act === "findapi") {
    const n = clamp(parseInt($("#n").value, 10) || 30, 1, 50);
    if (!confirm(`A lead-keresés az Anthropic API-val fut (${n} lead). Ez kreditet fogyaszt, és az email címek vásárlása is indulhat (1 kredit / email).\n\nJóváhagyod?`)) return;
    const r = await post("/api/find", { n, mode: "auto", api: true }); popup(r.ok ? "Elindult a lead-keresés API-val" : (r.msg || "Nem sikerült"), r.ok ? "ok" : "err"); return;
  }
  if (act === "dismiss") { await post("/api/agy/dismiss", { id: b.dataset.q }); agyAnswers.delete(b.dataset.q); await loadAgy(); return; }
  if (act === "fdel") {
    if (!confirm(`Törlöd ezt a fájlt: ${b.dataset.name}?` + (b.dataset.area === "akcio" ? "\n\nHa ez volt az utolsó akció, az Agy nem enged akciót a levélbe." : ""))) return;
    const r = await post("/api/agy/file_delete", { area: b.dataset.area, name: b.dataset.name }); popup(r.msg || "Törölve", r.ok ? "ok" : "err"); agyPreview.delete(b.dataset.area + "/" + b.dataset.name); await loadAgy(); loadJobs(); return;
  }
  if (act === "preview") {
    const key = b.dataset.area + "/" + b.dataset.name;
    if (agyPreview.has(key)) agyPreview.delete(key);
    else { const r = await (await fetch(`/api/agy/file?area=${encodeURIComponent(b.dataset.area)}&name=${encodeURIComponent(b.dataset.name)}`, { cache: "no-store" })).json(); agyPreview.set(key, (r.text || "") + (r.note ? "\n\n[" + r.note + "]" : "")); }
    renderAgy(true); return;
  }
  if (act === "knowsave") {
    const ta = $("#agyKnow"); const r = await post("/api/agy/knowledge", { text: ta ? ta.value : "" });
    agyMsg.text = r.ok ? "✓ Elmentve " + nowHM() : (r.msg || "Nem sikerült elmenteni"); agyMsg.cls = r.ok ? "ok" : "err"; if (r.ok) agyKnowDirty = false;
    popup(r.ok ? "Elmentve: az Agy tudása" : (r.msg || "Nem sikerült elmenteni"), r.ok ? "ok" : "err");
    await loadAgy(); renderAgy(true); return;
  }
  if (["factedit", "lessonedit"].includes(act)) { agyEditing.add((act === "factedit" ? "f" : "l") + b.dataset.at); renderAgy(true); return; }
  if (["factcancel", "lessoncancel"].includes(act)) { const k = (act === "factcancel" ? "f" : "l") + b.dataset.at; agyEditing.delete(k); [k, k + "q", k + "a"].forEach((x) => agyDraft.delete(x)); renderAgy(true); return; }
  if (act === "notifysave") {
    const tk = $("#ntToken"), ch = $("#ntChat"), on = $("#ntOn");
    agyNotify = await post("/api/notify/save", { token: tk ? tk.value : "", chat_id: ch ? ch.value : "", enabled: !!(on && on.checked) });
    agyNotifyMsg = "✓ Mentve " + nowHM(); popup("Mentve: az értesítés beállítása", "ok"); renderAgy(true); return;
  }
  if (act === "notifytest") {
    const r = await post("/api/notify/test", {}); agyNotifyMsg = r.msg || ""; popup(r.msg || "Kész", r.ok ? "ok" : "err"); renderAgy(true); return;
  }
  if (act === "factsave" || act === "lessonsave") {
    const at = b.dataset.at, isF = act === "factsave";
    const ta = agyBox.querySelector(isF ? `[data-fa="${at}"]` : `[data-la="${at}"]`), qi = isF ? agyBox.querySelector(`[data-fq="${at}"]`) : null;
    const r = isF ? await post("/api/agy/fact_edit", { at: Number(at), q: qi ? qi.value : "", a: ta ? ta.value : "" }) : await post("/api/agy/lesson_edit", { at: Number(at), text: ta ? ta.value : "" });
    if (r.ok) { const k = (isF ? "f" : "l") + at; agyEditing.delete(k); [k, k + "q", k + "a"].forEach((x) => agyDraft.delete(x)); }
    popup(r.ok ? "Mentve: az Agy frissítette a tudását és már használja" : (r.msg || "Nem sikerült elmenteni"), r.ok ? "ok" : "err");
    await loadAgy(); renderAgy(true); return;
  }
  if (act === "factdel") { await post("/api/agy/fact_delete", { at: Number(b.dataset.at) }); await loadAgy(); return; }
  if (act === "lessondel") { await post("/api/agy/lesson_delete", { at: Number(b.dataset.at) }); await loadAgy(); return; }
});
document.addEventListener("click", (e) => { const g = e.target.closest("a[data-goto]"); if (g && !agyBox.contains(g)) { e.preventDefault(); showTab(g.dataset.goto); } });
setInterval(() => { if (!document.hidden) loadAgy(); }, 3000);

/* ================= az Agy a 3D térben: az író és a küldő között ellenőriz ================= */
let agyChain = Promise.resolve(), agyQueued = 0;
const agyDo = (fn) => { if (agyQueued > 6) return; agyQueued++; agyChain = agyChain.then(fn).catch(() => {}).finally(() => { agyQueued--; }); };
const AGY_MARK = {};
function agyMark(kind) {
  const A = agents.agy; if (!A || !A.P.mark) return;
  if (!AGY_MARK[kind]) {
    const sym = { idle: "…", ok: "✓", rewrite: "↻", ask: "?" }[kind], col = { idle: "#9db4ff", ok: "#35d07f", rewrite: "#ffa24a", ask: "#62f0ff" }[kind];
    AGY_MARK[kind] = canvasTex(128, 128, (g, w, h) => { g.fillStyle = "rgba(8,14,32,.0)"; g.fillRect(0, 0, w, h); g.font = "800 104px 'Segoe UI', sans-serif"; g.fillStyle = col; g.textAlign = "center"; g.textBaseline = "middle"; g.fillText(sym, 64, 70); });
  }
  A.P.mark.material.map = AGY_MARK[kind]; A.P.mark.material.needsUpdate = true;
  clearTimeout(A.markTimer); if (kind !== "idle") A.markTimer = setTimeout(() => agyMark("idle"), 9000);
}
async function carry(from, to, ms = 0.9) { const T = makeToken("mail", "", anchor(from, 2.5)); await fly(T, anchor(to, 2.5), ms, 1.2); await shrinkOut(T, 0.3); }
async function playAgyDraft(d, prev, key) {
  const st = (d.review || {}).status, rv = d.review || {}, who = (d.name || d.company || "").trim();
  if (st === "pending") {
    setWork("writer", 2.4, "ír"); say("writer", `Megírtam: ${short(d.subject, 80)}`, 4200); pulseAgent("writer");
    await carry("writer", "agy"); setWork("agy", 5, "ellenőriz"); pulseAgent("agy"); agyMark("idle");
    say("agy", `Átnézem a levelet: ${who}`, 4500); feed("agy", `Ellenőrzi a levelet: ${who}`);
  } else if (st === "approved") {
    setWork("agy", 2.4, "jóváhagy"); pulseAgent("agy", 0x35d07f); agyMark("ok"); say("agy", `Jóváhagytam: ${short(rv.notes, 160)}`, 7000);
    feed("agy", `Jóváhagyta a levelet: ${who}. ${short(rv.notes, 160)}`);
    /* jóváhagyott levél: NEM a KÜLDŐ villog (csak a tényleges küldés), a levél a jóváhagyási sorban marad */
  } else if (st === "rewriting") {
    setWork("agy", 2.4, "visszaadja"); pulseAgent("agy", 0xffa24a); agyMark("rewrite"); say("agy", `Újra kell írni: ${short(rv.instruction, 160)}`, 7000);
    feed("agy", `Visszaadta az írónak (${rv.round}. kör): ${short(rv.instruction, 160)}`);
    await carry("agy", "writer"); setWork("writer", 3, "javít"); say("writer", "Javítom, ahogy az Agy kérte", 4000);
  } else if (st === "asked") {
    setWork("agy", 2.4, "kérdez"); pulseAgent("agy", 0x62f0ff); agyMark("ask"); say("agy", `Kérdezek: ${short(rv.question, 170)}`, 8000);
    feed("agy", `Kérdez a levélről (${who}): ${short(rv.question, 170)}`);
    await carry("agy", "asks"); pulseAgent("asks", 0x62f0ff);
  }
}
async function playAgyReply(r, evt) {
  const rv = r.review || {}, sg = r.suggestion || {}, srv = sg.review || {}, who = r.from || "";
  if (evt === "planning") {
    const T = makeToken("mail", "", new THREE.Vector3(byId.inbox.x, 2.5, byId.inbox.z)); await fly(T, anchor("agy", 2.5), 0.9, 1.2); await shrinkOut(T, 0.3);
    setWork("agy", 4, "tervez"); pulseAgent("agy"); say("agy", `Elolvasom, mit írt: ${who}`, 4200); feed("agy", `Elolvassa az ügyfél válaszát: ${who}`);
  } else if (evt === "writing") {
    agyMark("idle"); say("agy", `Terv a válaszírónak: ${short(rv.plan, 170)}`, 7000); feed("agy", `Megtervezte a választ (${who}): ${short(rv.plan, 170)}`);
    await carry("agy", "replyw"); setWork("replyw", 3.4, "ír"); pulseAgent("replyw"); say("replyw", "Írom a választ az Agy terve szerint", 4500);
  } else if (evt === "suggest") {
    setWork("replyw", 2, "kész"); await carry("replyw", "agy"); setWork("agy", 4, "ellenőriz"); pulseAgent("agy"); say("agy", `Átnézem a választ: ${who}`, 4200);
  } else if (evt === "approved") {
    pulseAgent("agy", 0x35d07f); agyMark("ok"); say("agy", `Jóváhagytam a választ: ${short(srv.notes, 150)}`, 7000); feed("agy", `Jóváhagyta a választ (${who}): ${short(srv.notes, 150)}`);
    /* jóváhagyott válasz: NEM a KÜLDŐ villog, a válasz a Javaslatok fülön vár */
  } else if (evt === "rewriting") {
    pulseAgent("agy", 0xffa24a); agyMark("rewrite"); say("agy", `A válasz újraírandó: ${short(srv.instruction, 160)}`, 7000); feed("agy", `Visszaadta a válaszírónak: ${short(srv.instruction, 160)}`);
    await carry("agy", "replyw"); setWork("replyw", 3, "javít");
  } else if (evt === "asked") {
    pulseAgent("agy", 0x62f0ff); agyMark("ask"); const q = srv.question || rv.question; say("agy", `Kérdezek: ${short(q, 170)}`, 8000); feed("agy", `Kérdez a válaszról (${who}): ${short(q, 170)}`);
    await carry("agy", "asks"); pulseAgent("asks", 0x62f0ff);
  } else if (evt === "ignored") {
    say("agy", `Nem kell válaszolni: ${short(rv.notes, 150)}`, 6500); feed("agy", `Szerinte nem kell válasz (${who}): ${short(rv.notes, 150)}`);
  }
}
const agySeenD = new Map(), agySeenR = new Map();
let agyPrimedD = false, agyPrimedR = false;
function agyWatchDrafts() {
  draftsData.drafts.forEach((d) => {
    if (d.status !== "draft") return;
    const key = reviewStamp(d.review), prev = agySeenD.get(d.deal);
    agySeenD.set(d.deal, key);
    if (agyPrimedD && prev !== key && d.review) agyDo(() => playAgyDraft(d));
  });
  agyPrimedD = true;
}
function agyWatchReplies() {
  repliesData.items.forEach((r) => {
    if (r.kind !== "reply") return;
    const rv = r.review || {}, sg = r.suggestion || {}, srv = sg.review || {};
    const cur = { top: rv.status || "", sug: sg.at ? String(Math.round(sg.at)) : "", srv: srv.status ? srv.status + (srv.round || 0) : "" }, prev = agySeenR.get(r.id);
    agySeenR.set(r.id, cur);
    if (!agyPrimedR) return;
    if (!prev) { if (cur.top === "planning") agyDo(() => playAgyReply(r, "planning")); return; }
    if (prev.top !== cur.top && cur.top === "planning") agyDo(() => playAgyReply(r, "planning"));
    else if (prev.top !== cur.top && cur.top === "writing") agyDo(() => playAgyReply(r, "writing"));
    else if (prev.top !== cur.top && cur.top === "asked") agyDo(() => playAgyReply(r, "asked"));
    else if (prev.top !== cur.top && cur.top === "ignored") agyDo(() => playAgyReply(r, "ignored"));
    if (prev.sug !== cur.sug && cur.sug) agyDo(() => playAgyReply(r, "suggest"));
    if (prev.srv !== cur.srv && (srv.status === "approved" || srv.status === "rewriting" || srv.status === "asked")) agyDo(() => playAgyReply(r, srv.status));
  });
  agyPrimedR = true;
}

/* ================= állomás-lista: a KOSÁR, ELUTASÍTVA, NINCS EMAIL és KÉRDÉSEK kattintásra megmutatja, ki van bennük ================= */
const stPanel = document.createElement("div"); stPanel.id = "stPanel"; stPanel.hidden = true; $("#stage").appendChild(stPanel);
let stOpen = null;
const LEAD_STATE_HU = { "Qualified": "elfogadva", "Ready to Find Email": "emailre vár", "Finding Email": "email-keresés folyik", "Resolved": "van email", "No Email Found": "nincs email", "Failed": "elutasítva" };
function stationItems(id) {
  const L = (snap && snap.leads) || [];
  if (id === "basket") return { title: "KOSÁR", sub: "elfogadott leadek, még nincs emailjük", items: L.filter((l) => ["Qualified", "Ready to Find Email", "Finding Email"].includes(l.state) && !l.skipped && !l.email) };
  if (id === "bin") return { title: "ELUTASÍTVA", sub: "a minősítő szerint nem illenek", items: L.filter((l) => l.state === "Failed").slice(0, 60) };
  if (id === "nomail") return { title: "NINCS EMAIL", sub: "elfogadott, de nem találtam email címet", items: L.filter((l) => l.state === "No Email Found" && !l.skipped) };
  if (id === "asks") return { title: "KÉRDÉSEK", sub: "az Agy ezekre vár választ tőled", asks: (agyData && agyData.open) || [] };
  return { title: "", sub: "", items: [] };
}
function renderStationPanel() {
  if (!stOpen) { stPanel.hidden = true; return; }
  const d = stationItems(stOpen);
  const rows = d.asks
    ? d.asks.map((q) => `<div class="stRow"><b>${esc((q.context && (q.context.company || q.context.name)) || (q.kind === "info" ? "Tudás" : "Kérdés"))}</b><span>${esc(short(q.question, 150))}</span></div>`).join("")
    : d.items.map((l) => `<div class="stRow"><b>${esc(l.name || "(név nélkül)")}</b><span>${esc([hu(l.title || ""), l.company].filter(Boolean).join(" · "))}</span><i class="chip">${LEAD_STATE_HU[l.state] || esc(l.state)}</i>${l.email ? `<em>${esc(l.email)}</em>` : ""}${l.reason ? `<small>${esc(short(hu(l.reason), 140))}</small>` : ""}</div>`).join("");
  const n = d.asks ? d.asks.length : d.items.length;
  stPanel.innerHTML = `<div class="stHead"><div><b>${d.title}</b> <span class="stN">${n}</span><small>${d.sub}</small></div><button type="button" id="stClose" aria-label="Bezár">×</button></div>
    <div class="stBody">${rows || '<div class="stEmpty">Most nincs benne senki.</div>'}</div>
    ${d.asks ? '<div class="stFoot"><button class="btn" type="button" id="stGoAgy">Megnyitom az Agy fület</button></div>' : ""}`;
  stPanel.hidden = false;
}
function openStation(id) { stOpen = stOpen === id ? null : id; renderStationPanel(); }
stPanel.addEventListener("click", (e) => {
  if (e.target.closest("#stClose")) { stOpen = null; renderStationPanel(); }
  else if (e.target.closest("#stGoAgy")) { stOpen = null; renderStationPanel(); showTab("agy"); }
});
document.addEventListener("keydown", (e) => { if (e.key === "Escape" && stOpen) { stOpen = null; renderStationPanel(); } });
setInterval(() => { if (stOpen && !document.hidden) renderStationPanel(); }, 2000);
["basket", "bin", "nomail", "asks"].forEach((id) => {                  // a felirat kattintható
  const l = ui[id] && ui[id].l; if (!l) return;
  l.style.pointerEvents = "auto"; l.style.cursor = "pointer"; l.title = "Kattints: lista";
  l.addEventListener("click", (e) => { e.stopPropagation(); openStation(id); });
});
const raycaster = new THREE.Raycaster(), ndc = new THREE.Vector2();
let downAt = null;
function pickStation(e) {
  const r = canvas.getBoundingClientRect();
  ndc.set(((e.clientX - r.left) / r.width) * 2 - 1, -((e.clientY - r.top) / r.height) * 2 + 1);
  raycaster.setFromCamera(ndc, camera);
  let best = null;
  ["basket", "bin", "nomail", "asks"].forEach((id) => {
    const hit = raycaster.intersectObject(agents[id].group, true)[0];
    if (hit && (!best || hit.distance < best.d)) best = { id, d: hit.distance };
  });
  return best && best.id;
}
canvas.addEventListener("pointerdown", (e) => { downAt = { x: e.clientX, y: e.clientY, t: performance.now() }; });
canvas.addEventListener("pointerup", (e) => {
  if (!downAt) return;
  const moved = Math.hypot(e.clientX - downAt.x, e.clientY - downAt.y), dt = performance.now() - downAt.t; downAt = null;
  if (moved > 6 || dt > 500) return;                                  // húzás volt, nem kattintás
  const id = pickStation(e); if (id) openStation(id);
});
canvas.addEventListener("pointermove", (e) => { if (e.buttons) return; canvas.style.cursor = pickStation(e) ? "pointer" : ""; });

/* ================= fülek ================= */
function showTab(id) {
  document.querySelectorAll("#tabs button").forEach((x) => x.classList.toggle("on", x.dataset.tab === id));
  document.querySelectorAll(".tab").forEach((t) => t.classList.toggle("on", t.id === id));
  if (id === "approve" || id === "accepted") loadDrafts();
  if (id === "suggest") { loadReplies(false); loadJobs(); }
  if (id === "agy") { loadAgy(); loadJobs(); }
  if (id === "replies") { loadReplies(true).then(() => { repliesData.items.forEach((x) => seenReplies.add(x.id)); saveSeen(); setTimeout(() => renderReplies(true), 2500); }); }
}
document.querySelectorAll("#tabs button").forEach((b) => (b.onclick = () => showTab(b.dataset.tab)));

/* ================= méretezés, kamera, render ================= */
const stage = $("#stage");
let W = 1, H = 1;
function resize() {
  W = Math.max(1, stage.clientWidth); H = Math.max(1, stage.clientHeight);
  if (renderer) renderer.setSize(W, H, false);
  camera.aspect = W / H;
  stage.classList.toggle("compact", W < 980);
  for (const id in ui) measureBubble(ui[id]);
}
addEventListener("resize", resize); resize();

/* ---- nézet mozgatása: húzás = mozgatás (jobbra, balra, előre, hátra), görgő = nagyítás, dupla kattintás = alaphelyzet ---- */
const view = { tx: 0, tz: 0, x: 0, z: 0, tzoom: 1, zoom: 1 };
const pointers = new Map();
let pinch0 = 0, lastDist = 30;
const ELEV = 0.5;
function resetView() { view.tx = view.tz = 0; view.tzoom = 1; }
canvas.addEventListener("pointerdown", (e) => {
  if (e.button !== 0 && e.pointerType === "mouse") return;
  canvas.setPointerCapture(e.pointerId); pointers.set(e.pointerId, { x: e.clientX, y: e.clientY });
  stage.classList.add("dragging"); $("#viewHint").classList.add("off");
  if (pointers.size === 2) { const [a, b] = [...pointers.values()]; pinch0 = Math.hypot(a.x - b.x, a.y - b.y); }
});
canvas.addEventListener("pointermove", (e) => {
  const p = pointers.get(e.pointerId); if (!p) return;
  const dx = e.clientX - p.x, dy = e.clientY - p.y; p.x = e.clientX; p.y = e.clientY;
  if (pointers.size === 1) {
    const wpp = (2 * lastDist * Math.tan(THREE.MathUtils.degToRad(camera.fov) / 2)) / H;       // világegység / képpont
    view.tx = clamp(view.tx - dx * wpp, -SPAN, SPAN);
    view.tz = clamp(view.tz - (dy * wpp) / Math.sin(ELEV), -9, 12);
  } else if (pointers.size === 2) {
    const [a, b] = [...pointers.values()], d = Math.hypot(a.x - b.x, a.y - b.y);
    if (pinch0) view.tzoom = clamp(view.tzoom * (pinch0 / d), 0.4, 1.7);
    pinch0 = d;
  }
});
const endPointer = (e) => { pointers.delete(e.pointerId); if (!pointers.size) stage.classList.remove("dragging"); pinch0 = 0; };
canvas.addEventListener("pointerup", endPointer); canvas.addEventListener("pointercancel", endPointer);
canvas.addEventListener("wheel", (e) => { e.preventDefault(); view.tzoom = clamp(view.tzoom * Math.exp(e.deltaY * 0.0011), 0.4, 1.7); $("#viewHint").classList.add("off"); }, { passive: false });
canvas.addEventListener("dblclick", resetView);
$("#btnView").onclick = resetView;
setTimeout(() => $("#viewHint").classList.add("off"), 9000);

const look = new THREE.Vector3(0, 1.4, 0.6), camPos = new THREE.Vector3(), tmp = new THREE.Vector3();
function placeCamera(t, dt) {
  const k = 1 - Math.exp(-(dt || 0.016) * 9);               // sima, csillapított követés
  view.x += (view.tx - view.x) * k; view.z += (view.tz - view.z) * k; view.zoom += (view.tzoom - view.zoom) * k;
  look.set(view.x, 1.4, 0.6 + view.z);
  const vfov = THREE.MathUtils.degToRad(camera.fov), hfov = 2 * Math.atan(Math.tan(vfov / 2) * camera.aspect);
  const dist = Math.max(14, (SPAN / Math.tan(hfov / 2)) * 0.96 * view.zoom);
  lastDist = dist;
  const sway = REDUCED ? 0 : Math.sin(t * 0.11) * 0.1, elev = ELEV;
  camPos.set(look.x + Math.sin(sway) * dist, look.y + Math.sin(elev) * dist, look.z + Math.cos(sway) * Math.cos(elev) * dist);
  camera.position.copy(camPos); camera.lookAt(look);
  camera.setViewOffset(W, H, 0, Math.round(H * 0.08), W, H);   // a jelenet kicsit feljebb ül, alul a kártyák vannak
  camera.updateProjectionMatrix();
  scene.fog.near = dist * 1.2; scene.fog.far = dist * 2.8;
}
const P = { x: 0, y: 0 };
function project(v, out) { tmp.copy(v).project(camera); out.x = (tmp.x * 0.5 + 0.5) * W; out.y = (-tmp.y * 0.5 + 0.5) * H; }
const vtmp = new THREE.Vector3();
let last = performance.now(), slow = 0, fast = 0;

function layoutBubbles(now, dt) {
  const act = [];
  for (const id in ui) {
    const u = ui[id], st = byId[id];
    if (u.hideAt && now > u.hideAt) { u.b.classList.remove("on"); u.hideAt = 0; }
    if (u.typing) {
      const p = Math.min(1, (now - u.typing.t0) / u.typing.dur);
      u.span.textContent = u.typing.text.slice(0, Math.ceil(u.typing.text.length * p)); if (p >= 1) u.typing = null;
    }
    vtmp.set(st.x, 4.3, st.z); project(vtmp, P);
    u.ax = P.x; u.ay = P.y;
    if (u.b.classList.contains("on")) act.push(u);
  }
  act.sort((a, b) => a.ax - b.ax);
  const placed = [], minTop = 74;
  for (const u of act) {
    const w = u.w, h = u.h, left = clamp(u.ax - w / 2, 8, Math.max(8, W - w - 8));
    let bottom = u.ay - 16;
    for (let it = 0; it < 8; it++) {
      let moved = false;
      for (const p of placed) {
        if (left < p.left + p.w + 6 && left + w + 6 > p.left && bottom > p.top - 8 && bottom - h < p.bottom + 8) { bottom = p.top - 10; moved = true; }
      }
      if (!moved) break;
    }
    if (bottom - h < minTop) bottom = minTop + h;
    u.tx = left + w / 2; u.ty = bottom;
    placed.push({ left, w, top: bottom - h, bottom });
    if (!u.init) { u.x = u.tx; u.y = u.ty; u.init = true; }
    const k = 1 - Math.exp(-dt * 14);
    u.x += (u.tx - u.x) * k; u.y += (u.ty - u.y) * k;
    u.b.style.transform = `translate3d(${(u.x - w / 2).toFixed(1)}px,${(u.y - h).toFixed(1)}px,0)`;
    const gap = Math.max(0, u.ay - 8 - u.y);
    u.ln.style.transform = `scaleY(${(gap / 10).toFixed(2)})`;
  }
  for (const id in ui) if (!ui[id].b.classList.contains("on")) ui[id].init = false;
}

function frame(now) {
  requestAnimationFrame(frame);
  const dt = Math.min(0.05, (now - last) / 1000); last = now;
  const t = now / 1000;
  for (let i = tweens.length - 1; i >= 0; i--) {
    const tw = tweens[i]; tw.t += dt;
    const p = Math.min(1, tw.t / tw.dur); tw.fn(p);
    if (p >= 1) { tweens.splice(i, 1); tw.res(); }
  }
  /* kézírás-szerű gépelés a levélkártyán */
  if (mailTyping && mailCardData) {
    const p = Math.min(1, (now - mailTyping.t0) / mailTyping.dur), body = mailCardData.body;
    const el = $("#mcBody", mailCard); if (el) el.textContent = body.slice(0, Math.ceil(body.length * p));
    if (p >= 1) { mailTyping = null; if (el) el.classList.remove("caret"); }
  }
  placeCamera(t, dt);
  for (const id in agents) {
    const A = agents[id], P2 = A.P, working = now < A.workUntil;
    A.work += ((working ? 1 : 0) - A.work) * (1 - Math.exp(-dt * 6));
    A.pulse = Math.max(0, A.pulse - dt * 1.1);
    const glow = Math.max(A.work, A.pulse);
    const ph = (t * (0.7 + A.work * 0.9)) % 1;                       // munka közben gyorsabban, folyamatosan pulzál
    A.ring.material.opacity = Math.min(1, glow * (1 - ph) * 1.15 + A.work * 0.22); A.ring.scale.setScalar(0.88 + ph * 0.62);
    A.disc.material.opacity = 0.35 + glow * 0.5;
    A.light.intensity = glow * 1.7;
    if (P2.ringE) P2.ringE.material.emissiveIntensity = 0.8 + glow * 1.4;
    if (P2.bulb) P2.bulb.scale.setScalar(1 + glow * 0.5 + Math.sin(t * 6) * 0.15 * A.work);
    if (P2.eyes) P2.eyes.forEach((e) => { e.scale.y = 1.5 * (1 + glow * 0.25); });
    if (P2.chest) P2.chest.material.color.setHSL(0.1, 0, 0.55 + 0.45 * Math.abs(Math.sin(t * (1.2 + A.work * 5))));
    if (A.screen) A.screen.material.color.setScalar(0.28 + 0.72 * glow);
    if (A.lampBeam) A.lampBeam.material.opacity = 0.035 + glow * 0.09;
    if (P2.head) {
      /* a fej simán a legközelebbi token felé fordul, különben nyugodtan körülnéz (csillapított követés, nincs rángatás) */
      let want = Math.sin(t * 0.5 + A.st.x) * 0.22, near = 7.5;
      tokens.forEach((T) => { const dx = T.g.position.x - A.st.x, dz = T.g.position.z - A.st.z, d = Math.hypot(dx, dz); if (d < near) { near = d; want = clamp(dx * 0.16, -0.85, 0.85); } });
      A.look = (A.look || 0) + (want - (A.look || 0)) * (1 - Math.exp(-dt * 4.5));
      P2.head.position.y = 2.2 + Math.sin(t * 1.4 + A.st.x) * 0.04;
      P2.head.rotation.y = A.look; P2.head.rotation.z = Math.sin(t * 0.9 + A.st.x) * 0.035 - A.look * 0.06;
    }
    if (P2.body) { P2.body.scale.set(1 + Math.sin(t * 1.4 + A.st.x) * 0.012, 1 + Math.sin(t * 1.4 + A.st.x + 1) * 0.015, 1); P2.body.rotation.z = -(A.look || 0) * 0.07; }
    if (P2.arms) P2.arms.forEach((a) => {
      const s = a.userData.side;
      if ((id === "enrich" || id === "writer") && s === 1 && now < (A.throwUntil || 0)) {            // az email-kereső kidobja a leadet a NINCS EMAIL kukába
        const tp = clamp(1 - (A.throwUntil - now) / 900, 0, 1);
        a.rotation.x = -(0.6 + Math.sin(tp * Math.PI) * 2.3); a.rotation.z = 0.25;
      }
      else if (id === "writer" || id === "replyw") { a.rotation.x = -0.9 + Math.sin(t * (3 + A.work * 9) + s) * 0.3 * (0.3 + A.work); a.rotation.z = s * 0.2; }
      else if (id === "finder" && s === 1) { a.rotation.z = -1.1; a.rotation.x = 0; }
      else { a.rotation.z = s * (0.18 + Math.sin(t * (1.1 + A.work * 4) + s) * 0.1 * (0.5 + A.work)); a.rotation.x = Math.sin(t * (0.9 + A.work * 3) + s * 2) * 0.12 * (0.5 + A.work); }
    });
    if (P2.holoCtx) {
      if (now - (A.holoAt || 0) > 90) { A.holoAt = now; drawHolo(A); }
      P2.holo.position.y = 2.5 + Math.sin(t * 1.4) * 0.07; P2.holo.rotation.y = -0.4 + Math.sin(t * 0.5) * 0.12;
    }
    if (P2.halo) { P2.halo.rotation.z = t * (0.8 + A.work * 3); P2.halo.position.y = 3.4 + Math.sin(t * 1.7) * 0.07 + glow * 0.1; }
    if (P2.board) { P2.board.position.y = 2.6 + Math.sin(t * 1.5) * 0.08; P2.board.rotation.y = Math.sin(t * 0.6) * 0.3; }
    if (P2.orbit) P2.orbit.rotation.y = t * (0.4 + glow * 3);
    if (P2.mag) P2.mag.rotation.y = t * (0.7 + A.work * 3.2);
    if (P2.radar) { P2.radar.rotation.z = t * (0.6 + A.work * 3); P2.radar.position.y = 3.35 + Math.sin(t * 2) * 0.05; }
    if (P2.beam) {
      P2.tilt += (P2.tiltTarget - P2.tilt) * (1 - Math.exp(-dt * 3.5));
      P2.beam.rotation.z = P2.tilt + Math.sin(t * 1.3) * 0.04;
      if (!working && Math.abs(P2.tiltTarget) > 0.01) P2.tiltTarget *= Math.max(0, 1 - dt * 0.7);
    }
    if (P2.at) P2.at.position.y = 3.7 + Math.sin(t * 1.6) * 0.1 + glow * 0.15;
    if (P2.key) { P2.key.rotation.y = t * (1 + A.work * 4); P2.key.position.y = 1.8 + Math.sin(t * 1.8) * 0.08; }
    if (P2.pen) { P2.pen.position.x = Math.sin(t * (2 + A.work * 8)) * 0.35 * (0.3 + A.work); P2.pen.position.z = 1.35 + Math.cos(t * (3 + A.work * 9)) * 0.12 * A.work; }
    if (P2.lines) P2.lines.forEach((l, i) => { const target = A.work > 0.3 ? 1 : 0.001; l.scale.x += (target - l.scale.x) * (1 - Math.exp(-dt * (2.2 + i))); l.position.x = -0.4 + 0.4 * l.scale.x; });
    if (P2.tube) P2.tube.scale.setScalar(1 + A.work * 0.07 * Math.sin(t * 14));
    if (P2.flag) { const up = now < (P2.flagUp || 0); P2.flag.rotation.z += ((up ? 0 : -1.35) - P2.flag.rotation.z) * (1 - Math.exp(-dt * 6)); }
    /* felirat az ügynök alatt */
    const u = ui[id];
    vtmp.set(A.st.x, 0, A.st.z + 2.2); project(vtmp, P);
    u.l.style.transform = `translate3d(${P.x.toFixed(1)}px,${P.y.toFixed(1)}px,0) translate(-50%,0)`;
    u.l.classList.toggle("work", working);
    if (!working && u.lab.textContent !== A.st.role) u.lab.textContent = A.st.role;
  }
  layoutBubbles(now, dt);

  /* tokenek: belépő nagyítás, forgás, nyomvonal */
  tokens.forEach((T) => {
    T.age += dt;
    if (T.age < 0.3) T.g.scale.setScalar(Math.max(0.01, ease(T.age / 0.3)));   // belépő nagyítás
    T.cube.rotation.y += dt * 1.6; T.cube.rotation.x += dt * 0.6;
    T.glow.material.opacity = 0.7 + Math.sin(T.age * 6) * 0.2;
    T.trail += dt; if (T.trail > 0.035 && !REDUCED) { T.trail = 0; spark(T.g.position, T.glow.material.color.getHex(), 1, 0.25, 0.3, 0.55, 0); }
  });
  for (const s of SPARKS) {
    if (!s.on) continue;
    s.life -= dt;
    if (s.life <= 0) { s.on = false; s.sp.visible = false; continue; }
    s.vy -= s.g * dt; s.sp.position.x += s.vx * dt; s.sp.position.y += s.vy * dt; s.sp.position.z += s.vz * dt;
    const k = s.life / s.max; s.sp.material.opacity = k * 0.95; s.sp.scale.set(s.size * (0.4 + k), s.size * (0.4 + k), 1);
  }
  /* por, futószalag */
  if (!REDUCED) {
    const pa = dust.pos;
    for (let i = 0; i < dust.N; i++) {
      pa[i * 3 + 1] += dt * (0.12 + (i % 5) * 0.03); pa[i * 3] += Math.sin(t * 0.3 + i) * dt * 0.1;
      if (pa[i * 3 + 1] > 8.5) pa[i * 3 + 1] = 0.2;
    }
    dust.p.geometry.attributes.position.needsUpdate = true;
    flowTex.offset.x -= dt * 0.35;
    if (flowTex2) flowTex2.offset.x -= dt * 0.35;
  }
  if (renderer) {
    renderer.render(scene, camera);
    /* automatikus minőség: ha lassú a gép, csökkenti a felbontást */
    if (dt > 0.034) { slow++; fast = 0; } else { fast++; slow = Math.max(0, slow - 1); }
    if (slow > 90 && pixelRatio > 1) { pixelRatio = 1; renderer.setPixelRatio(1); renderer.setSize(W, H, false); slow = 0; }
    else if (slow > 140 && renderer.shadowMap.enabled) {            // lassú gép: az árnyékot is kikapcsolja, hogy sima maradjon
      renderer.shadowMap.enabled = false; sun.castShadow = false; slow = 0;
      scene.traverse((o) => { if (o.material) [].concat(o.material).forEach((m) => { m.needsUpdate = true; }); });
    }
  }
}
requestAnimationFrame(frame);

poll(); pollMonitor(false); openStream(); loadDrafts(); loadReplies(false); loadJobs(); loadAgy();

/* Új verzió esetén az oldal magától újratölt (ha éppen nem írsz valamit), így soha nem marad régi kód a böngészőben. */
let pageVer = null;
async function checkVer() {
  try {
    const v = (await (await fetch("/api/ver", { cache: "no-store" })).json()).v;
    if (pageVer === null) { pageVer = v; return; }
    if (v && v !== pageVer) {
      const typing = document.activeElement && ["TEXTAREA", "INPUT"].includes(document.activeElement.tagName);
      if (typing) { popup("Új verzió érhető el. Mentsd el, amit írsz, és nyomj F5-öt.", "ask"); pageVer = v; return; }
      popup("Új verzió, az oldal újratölt...", "ok"); setTimeout(() => location.reload(), 900);
    }
  } catch (_) {}
}
checkVer(); setInterval(() => { if (!document.hidden) checkVer(); }, 6000);
/* VALÓS IDEJŰ frissítés (a tulajdonos): másodpercenként megnézzük, mi változott a szerveren, és csak azt töltjük újra (fülek, számlálók, 3D). */
let chgLast = null, chgBusy = false;
async function watchChanges(force) {
  if (chgBusy) return; chgBusy = true;
  try {
    const c = await (await fetch("/api/changes", { cache: "no-store" })).json();
    const p = chgLast || {}; chgLast = c;
    const ch = (k) => force || p[k] !== c[k];
    const tasks = [];
    if (ch("drafts")) tasks.push(loadDrafts());
    if (ch("replies") || ch("dnc")) tasks.push(loadReplies(false));
    if (ch("agy")) tasks.push(loadAgy());
    if (ch("jobs")) tasks.push(loadJobs());
    await Promise.all(tasks.map((t) => Promise.resolve(t).catch(() => {})));
  } catch (_) {}
  chgBusy = false;
}
setInterval(() => watchChanges(false), 1000);
document.addEventListener("visibilitychange", () => { if (!document.hidden) watchChanges(true); });   // visszatéréskor azonnal minden friss
setInterval(poll, 700);})();
