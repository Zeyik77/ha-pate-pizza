/* Carte Pâte à pizza, servie par l'intégration pate_pizza. */
const VERSION = "1.0.3";
const DOMAIN = "pate_pizza";
const esc = (v) => String(v ?? "").replace(/[&<>"']/g, (c) => `&#${c.charCodeAt(0)};`);
const num = (v, d = 1) => Number(v).toLocaleString("fr-FR", { maximumFractionDigits: d });
const grams = (v) => `${num(v, v < 10 ? 2 : 0)} g`;
const cap = (s) => s.charAt(0).toUpperCase() + s.slice(1);

const METHODS = { biga: "Biga", poolish: "Poolish", directe: "Direct" };
const YEASTS = { seche: "Sèche", fraiche: "Fraîche" };
// champ: [libellé, unité, pas, visible en directe]
const SETTINGS = {
  hydration: ["Hydratation totale", "%", 1, true],
  pref_pct: ["Part de farine en préferment", "%", 5, false],
  pref_hydration: ["Hydratation du préferment", "%", 1, false],
  bassinage: ["Eau gardée pour le bassinage", "%", 1, true],
  salt: ["Sel", "%", 0.1, true],
  oil: ["Huile", "%", 0.5, true],
  yeast_pct: ["Levure, équivalent fraîche", "%", 0.05, true],
};
const TIMES = {
  pref_h: ["Préferment hors du frigo", "h", 1, false],
  pref_cold_h: ["Préferment au frigo", "h", 1, false],
  point_h: ["Pointage en masse, à température ambiante", "h", 0.25, true],
  bulk_h: ["Masse au frigo", "h", 1, false],
  ball_rest_h: ["Repos des pâtons avant le frigo", "h", 0.25, false],
  ball_cold_h: ["Pâtons au frigo", "h", 1, true],
  proof_h: ["Pâtons à température ambiante", "h", 0.5, true],
  preheat_min: ["Préchauffage du four", "min", 5, true],
};

function when(iso, now = new Date()) {
  const d = new Date(iso);
  const day = (x) => new Date(x.getFullYear(), x.getMonth(), x.getDate()).getTime();
  const diff = Math.round((day(d) - day(now)) / 864e5);
  const time = d.toLocaleTimeString("fr-FR", { hour: "2-digit", minute: "2-digit" });
  const names = { "-1": "hier", 0: "aujourd'hui", 1: "demain" };
  const label = names[diff] ?? d.toLocaleDateString("fr-FR", { weekday: "short", day: "numeric", month: "short" });
  return { label, time };
}
function gap(iso) {
  const min = Math.round((new Date(iso) - Date.now()) / 6e4);
  const a = Math.abs(min);
  const txt = a < 2880 ? span(a) : `${Math.floor(a / 1440)} jours`;
  return min > 0 ? `dans ${txt}` : a < 2 ? "maintenant" : `en retard de ${txt}`;
}
const span = (min) => (min < 60 ? `${min} min` : `${Math.floor(min / 60)}:${String(min % 60).padStart(2, "0")}`);
const hours = (h) => span(Math.round(h * 60));
const clock = (s) => `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
const CRITERIA = { crumb: "Alvéolage", handling: "Tenue de la pâte", taste: "Goût" };
const isNight = (iso) => { const h = new Date(iso).getHours(); return h >= 23 || h < 7; };

/* ---------- scènes ---------- */
const ball = (x, y, r, i = 0) => `<g class="puff" style="animation-delay:${i * -0.7}s;transform-origin:${x}px ${y + r * 0.7}px">
  <ellipse cx="${x}" cy="${y}" rx="${r}" ry="${r * 0.74}" fill="var(--dough)"/>
  <path d="M${x - r * 0.62} ${y - r * 0.2}Q${x - r * 0.3} ${y - r * 0.6} ${x + r * 0.1} ${y - r * 0.58}" stroke="var(--dough-hi)" stroke-width="${r * 0.13}" stroke-linecap="round" fill="none"/></g>`;
const flames = (x, y) => [0, 1, 2].map((i) => `<path class="flame" style="animation-delay:${i * -0.23}s;transform-origin:${x + i * 9}px ${y}px" d="M${x + i * 9 - 6} ${y}q-2-9 4-${17 + (i % 2) * 7}q9 9 7 ${17 + (i % 2) * 7}z" fill="${i % 2 ? "var(--cheese)" : "var(--tomato)"}"/>`).join("");
const pizza = (cx, cy, r, cls = "") => `<g class="${cls}" style="transform-origin:${cx}px ${cy}px">
  <circle cx="${cx}" cy="${cy}" r="${r}" fill="var(--crust)"/><circle cx="${cx}" cy="${cy}" r="${r * 0.8}" fill="var(--tomato)"/>
  ${[[-0.35, -0.3, 0.2], [0.3, -0.35, 0.17], [0.38, 0.25, 0.21], [-0.2, 0.38, 0.19], [0, 0, 0.14]].map(([x, y, s]) => `<circle cx="${cx + x * r}" cy="${cy + y * r}" r="${s * r}" fill="var(--mozza)"/>`).join("")}
  ${[[-0.02, -0.5, 20], [0.5, -0.05, 100], [-0.5, 0.08, -40], [0.12, 0.5, 60]].map(([x, y, a]) => `<ellipse cx="${cx + x * r}" cy="${cy + y * r}" rx="${r * 0.14}" ry="${r * 0.07}" transform="rotate(${a} ${cx + x * r} ${cy + y * r})" fill="var(--basil)"/>`).join("")}
  ${[20, 75, 140, 200, 265, 320].map((a) => `<circle cx="${cx + Math.cos((a * Math.PI) / 180) * r * 0.9}" cy="${cy + Math.sin((a * Math.PI) / 180) * r * 0.9}" r="${r * 0.055}" fill="var(--char)"/>`).join("")}</g>`;
// Emblème de 120 x 64 : un dessin au centre d'un anneau de n segments, dont `done` remplis.
const [CX, CY, R] = [73, 32, 23];
const at = (deg) => `${(CX + R * Math.sin(deg * Math.PI / 180)).toFixed(2)} ${(CY - R * Math.cos(deg * Math.PI / 180)).toFixed(2)}`;
const ring = (n, done, current = -1) => {
  const gap = Math.min(5, 90 / n);
  return `<circle class="halo" cx="${CX}" cy="${CY}" r="31"/><circle class="halo far" cx="${CX}" cy="${CY}" r="41"/>${Array.from({ length: n }, (_, i) => `<path class="seg${i === current ? " now" : i < done ? " full" : ""}" d="M${at(i * 360 / n + gap)}A${R} ${R} 0 ${360 / n - 2 * gap > 180 ? 1 : 0} 1 ${at((i + 1) * 360 / n - gap)}"/>`).join("")}`;
};
// Dessins de 160 x 124, réduits au centre de l'anneau.
const bowl = (dough) => `${dough}<path d="M36 74h88q-3 44-30 46h-28q-27-2-30-46z" fill="var(--bowl)"/><rect x="32" y="70" width="96" height="7" rx="3.5" fill="var(--bowl-hi)"/>`;
const small = (cy, k, art) => `<g transform="translate(${CX} ${CY}) scale(${k}) translate(-80 ${-cy})">${art}</g>`;

function drawing(stage) {
  switch (stage) {
    case "preferment":
      return small(80, 0.31, bowl(`<g class="rise" style="transform-origin:80px 76px"><path d="M42 78q2-32 20-30q8-13 22-6q18-6 24 9q12 6 10 27z" fill="var(--dough)"/>
        ${[[60, 62, 4], [80, 54, 5], [98, 62, 4]].map(([x, y, r], i) => `<circle class="bubble" style="animation-delay:${i * -0.9}s;transform-origin:${x}px ${y}px" cx="${x}" cy="${y}" r="${r}" fill="var(--dough-hi)"/>`).join("")}</g>`));
    case "petrissage": return small(80, 0.31, bowl(`<g class="jig" style="transform-origin:80px 70px">${ball(80, 62, 31)}</g>`));
    case "frigo": case "sortie": case "preferment_frigo": case "patons_frigo":
      return small(63, 0.28, `<rect x="42" y="8" width="76" height="110" rx="11" fill="var(--steel)"/><rect x="51" y="17" width="58" height="92" rx="5" fill="var(--cold)"/><path d="M51 52h58" stroke="var(--steel-d)" stroke-width="4"/>
        ${ball(80, 88, 23)}${[[64, 24], [82, 20], [98, 28]].map(([x, y], i) => `<circle class="snow" style="animation-delay:${i * -1.1}s" cx="${x}" cy="${y}" r="3.5" fill="var(--steel-d)"/>`).join("")}`);
    case "boulage": case "aucune": return ball(CX, CY + 1, 14);
    case "prechauffage": return small(96, 0.72, flames(71, 110));
    default: return pizza(CX, CY, 16, stage === "cuisson" ? "spin" : "");
  }
}
const scene = (stage, n = 5, done = 0) => ring(n, done, stage === "aucune" || done >= n ? -1 : done) + drawing(stage);

const CSS = `
:host{display:block;--tomato:#d2402b;--cheese:#f4b23c;--mozza:#fff6e3;--basil:#4d8b3a;--crust:#dba052;--char:#47291d;--dough:#e8cb95;--dough-hi:#fff1d0;
--steel:#9aa5ad;--steel-d:#66727b;--bowl:#5f8fa3;--bowl-hi:#86b3c4;--cold:#cfe6ef;--line:var(--divider-color,#8883);--soft:color-mix(in srgb,var(--primary-text-color,#222) 7%,transparent);
--ink:var(--primary-text-color,#222);--mut:var(--secondary-text-color,#666)}
*{box-sizing:border-box}ha-card{--card:var(--card-background-color,#fff);--tint:var(--tomato);--seg:var(--cheese);overflow:hidden;color:var(--ink);font-size:14px;line-height:1.4}
button,input,select,textarea{font:inherit;color:inherit}button{cursor:pointer;border:0;background:none}
:focus-visible{outline:2px solid var(--tomato);outline-offset:2px}
.hero{position:relative;display:flex;align-items:center;min-height:64px;padding:8px 112px 8px 16px;overflow:hidden;background:radial-gradient(circle at calc(100% - 47px) 50%,color-mix(in srgb,var(--tint) 47%,var(--card)),color-mix(in srgb,var(--tint) 15%,var(--card)) 75%)}
.hero svg{position:absolute;right:0;top:50%;width:120px;height:64px;margin-top:-32px;overflow:visible}.head{min-width:0}
.halo{fill:none;stroke:var(--ink);stroke-opacity:.12}.far{stroke-opacity:.07}.seg{fill:none;stroke:var(--seg);stroke-width:4;stroke-opacity:.28}.seg.full{stroke-opacity:1}.seg.now{stroke:var(--ink);stroke-opacity:1;stroke-width:5;animation:now 2s ease-in-out infinite}@keyframes now{50%{stroke-opacity:.35}}
.big{font-size:18px;line-height:1.25;font-weight:600;overflow-wrap:break-word}.sub{font-size:13px;color:color-mix(in srgb,var(--ink) 80%,transparent);overflow-wrap:anywhere}
.late{color:color-mix(in srgb,var(--tomato) 60%,var(--ink));font-weight:600}
.bar{height:4px;background:var(--tint)}
.tabs{display:flex;padding:0 8px;border-bottom:1px solid var(--line)}.tabs button{flex:1;min-height:44px;color:var(--mut);border-bottom:3px solid transparent}
.tabs button[aria-selected=true]{color:var(--ink);font-weight:600;border-color:var(--tomato)}
.body{padding:14px 16px 16px;display:grid;gap:14px}
.cta{min-height:46px;padding:8px 16px;border-radius:12px;background:var(--tomato);color:#fff;font-weight:600;width:100%}
.ghost{min-height:44px;padding:6px 12px;border-radius:12px;background:var(--soft)}.row{display:flex;gap:8px;flex-wrap:wrap}.row>*{flex:1}
.field{display:flex;align-items:center;justify-content:space-between;gap:10px;min-height:48px}.field>span:first-child{min-width:0}
.step{display:flex;align-items:center;background:var(--soft);border-radius:12px;flex:none}.step button{width:44px;height:44px;font-size:20px}
.step label{display:flex;align-items:center;gap:2px;color:var(--mut)}.step input{width:46px;text-align:right;border:0;background:none;color:var(--ink);font-weight:600;height:44px;appearance:textfield;-moz-appearance:textfield}
.step input::-webkit-inner-spin-button{appearance:none}.step em{font-style:normal;min-width:24px}
select,.txt{width:100%;min-height:44px;border-radius:12px;border:1px solid var(--line);background:var(--card-background-color,#fff);padding:8px 10px}
.seg{display:flex;background:var(--soft);border-radius:12px;padding:3px;gap:2px}.seg button{flex:1;min-height:40px;border-radius:9px;padding:0 10px}.seg button[aria-pressed=true]{background:var(--card-background-color,#fff);font-weight:600;box-shadow:0 1px 2px #0003}
.ing h4,.sec{margin:0;font-size:14px;font-weight:600}.ing{border:1px solid var(--line);border-radius:12px;padding:10px 14px}.ing+.ing{margin-top:-4px}
.ing h4{display:flex;justify-content:space-between;gap:8px}.ing h4 span{font-weight:400;color:var(--mut)}
.ing dl{margin:6px 0 0;display:grid;grid-template-columns:1fr auto;gap:3px 12px}.ing dd{margin:0;text-align:right;font-weight:600;font-variant-numeric:tabular-nums}
details{border-top:1px solid var(--line)}summary{min-height:46px;display:flex;align-items:center;justify-content:space-between;cursor:pointer;font-weight:600;list-style:none}summary::-webkit-details-marker{display:none}summary::after{content:"+";font-size:20px;color:var(--mut)}details[open]>summary::after{content:"–"}
.note{color:var(--mut);font-size:13px;margin:0}.warn{border-radius:12px;padding:10px 12px;background:color-mix(in srgb,var(--tomato) 13%,transparent);margin:0}
ol{list-style:none;margin:0;padding:0}ol li{display:grid;grid-template-columns:82px 18px minmax(0,1fr);gap:8px;position:relative;padding-bottom:14px}
ol li:not(:last-child)::before{content:"";position:absolute;left:98px;top:12px;bottom:-6px;width:2px;background:var(--line)}
ol time{text-align:right;font-variant-numeric:tabular-nums}ol time b{display:block}ol time small{color:var(--mut)}
.dot{width:14px;height:14px;border-radius:50%;border:2px solid var(--mut);background:var(--card-background-color,#fff);margin:3px 2px;z-index:1}.done .dot{background:var(--basil);border-color:var(--basil)}.now .dot{background:var(--tomato);border-color:var(--tomato)}
.done{color:var(--mut)}ol p{margin:2px 0 0;font-size:13px;color:var(--mut)}.now p{color:var(--ink)}
.stars{display:flex;justify-content:center}.stars button{width:48px;height:48px;font-size:28px;color:var(--mut)}.stars .on,.sc{color:var(--cheese)}
.mini{display:flex;align-items:center;justify-content:space-between}.mini .stars button{width:40px;height:44px;font-size:22px}
.panel{border:1px solid var(--line);border-radius:12px;padding:12px 14px;display:grid;gap:10px}.panel p{margin:0}.panel .row{align-items:center}.count{font-size:34px;font-weight:600;font-variant-numeric:tabular-nums;text-align:center;line-height:1.1}
.unit{display:flex;align-items:center;gap:6px}.unit .txt{width:84px;text-align:right}.photo{width:100%;max-height:260px;object-fit:cover;border-radius:12px;display:block}
.pick{display:flex;align-items:center;justify-content:center;cursor:pointer}.pick input{position:absolute;opacity:0;width:1px;height:1px}.pick:focus-within{outline:2px solid var(--tomato);outline-offset:2px}
.log{border-bottom:1px solid var(--line);padding-bottom:12px}.log:last-child{border:0;padding:0}.log header{display:flex;justify-content:space-between;gap:8px;font-weight:600}.log p{margin:2px 0;overflow-wrap:anywhere}.link{min-height:44px;padding:0 12px 0 0;text-decoration:underline;text-underline-offset:3px;color:var(--ink)}
@keyframes puff{50%{transform:scale(1.05,1.08)}}@keyframes rise{0%,100%{transform:scaleY(.78)}50%{transform:scaleY(1.08)}}@keyframes bub{0%,100%{transform:scale(.3);opacity:.3}50%{transform:scale(1.3);opacity:1}}
@keyframes hook{0%,100%{transform:translateX(-8px)}50%{transform:translateX(8px)}}@keyframes jig{0%,100%{transform:rotate(-5deg) scaleX(1.05)}50%{transform:rotate(5deg)}}@keyframes fl{50%{transform:scale(.85,1.25)}}@keyframes gl{0%,100%{opacity:.25}50%{opacity:.5}}@keyframes snow{0%{transform:translateY(-4px);opacity:0}30%{opacity:.9}100%{transform:translateY(24px);opacity:0}}@keyframes spin{to{transform:rotate(360deg)}}
.puff{animation:puff 4s ease-in-out infinite}.rise{animation:rise 7s ease-in-out infinite}.bubble{animation:bub 2.7s ease-in-out infinite}.hook{animation:hook 1.1s ease-in-out infinite}.jig{animation:jig 1.1s ease-in-out infinite}.flame{animation:fl .7s ease-in-out infinite}.glow{opacity:.3;animation:gl 1.6s ease-in-out infinite}.snow{animation:snow 3.3s linear infinite}.spin{animation:spin 12s linear infinite}
@media(prefers-reduced-motion:reduce){*{animation:none!important;transition:none!important}}
`;

class PatePizzaCard extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this._tab = "recette";
    this._pending = {};
    this._draft = { rating: 0, notes: "" };
    this._open = {};
    this._html = {};
  }

  static getStubConfig() { return {}; }

  static getConfigForm() {
    return {
      schema: [
        { name: "entity", selector: { entity: { integration: DOMAIN, domain: "sensor" } } },
        { name: "compact", selector: { boolean: {} } },
      ],
      computeLabel: (s) => ({ entity: "Capteur « Prochaine étape » (détecté tout seul si vide)", compact: "Version compacte (en-tête seul)" })[s.name],
    };
  }

  setConfig(config) { this._config = config; this._html = {}; if (this._hass) this._render(); }
  getCardSize() { return this._config?.compact ? 2 : 8; }
  getGridOptions() { return { columns: 12, min_columns: 6 }; }

  connectedCallback() {
    this._tick = setInterval(() => this._render(), 30000);
    this._pressing = false;
    if (this._state) this._render(); // retour sur la page : relance aussi le minuteur
    if (this._bound) return;
    this._bound = true;
    const root = this.shadowRoot;
    root.addEventListener("click", (e) => this._click(e));
    root.addEventListener("change", (e) => this._change(e));
    root.addEventListener("input", (e) => { if (e.target.dataset.draft) this._draft[e.target.dataset.draft] = e.target.value; });
    root.addEventListener("focusout", () => setTimeout(() => this._render(), 0));
    // Redessiner entre l'appui et le relâchement remplacerait le bouton, et le toucher serait perdu.
    const release = () => {
      clearTimeout(this._release);
      this._release = setTimeout(() => { this._pressing = false; this._render(); }, 400);
    };
    root.addEventListener("pointerdown", () => { clearTimeout(this._release); this._pressing = true; });
    // Sur la fenêtre : le doigt ou la souris peut être relâché hors de la carte.
    for (const type of ["pointerup", "pointercancel"]) window.addEventListener(type, () => { if (this._pressing) release(); }, true);
    root.addEventListener("toggle", (e) => { if (e.target.dataset?.open) this._open[e.target.dataset.open] = e.target.open; }, true);
  }

  disconnectedCallback() { clearInterval(this._tick); clearInterval(this._fast); this._fast = null; }

  _toast(message) { this.dispatchEvent(new CustomEvent("hass-notification", { bubbles: true, composed: true, detail: { message } })); }

  // Compte à rebours à la seconde, sans redessiner la carte.
  _countdown() {
    const c = this._state?.attributes.countdown;
    if (!c) { clearInterval(this._fast); this._fast = null; return; }
    const left = Math.max(0, Math.ceil((new Date(c.end) - Date.now()) / 1000));
    const el = this.shadowRoot.getElementById("count");
    if (el && el.textContent !== clock(left)) el.textContent = clock(left);
    if (left === 0 && this._rang !== c.end) { this._rang = c.end; this._beep(); }
    if (!this._fast && this.isConnected) this._fast = setInterval(() => this._countdown(), 250);
  }

  _beep() {
    const ctx = this._audio;
    if (!ctx) return;
    [0, 0.35, 0.7].forEach((t) => {
      const osc = ctx.createOscillator();
      const vol = ctx.createGain();
      osc.frequency.value = 880;
      vol.gain.value = 0.25;
      osc.connect(vol).connect(ctx.destination);
      osc.start(ctx.currentTime + t);
      osc.stop(ctx.currentTime + t + 0.2);
    });
  }

  async _upload(file) {
    if (!file) return;
    this._uploading = true;
    this._render();
    try {
      // Réduite avant l'envoi : une photo de téléphone dépasse souvent la limite de Home Assistant.
      const img = await createImageBitmap(file, { imageOrientation: "from-image" });
      const k = Math.min(1, 1280 / Math.max(img.width, img.height));
      const canvas = document.createElement("canvas");
      canvas.width = Math.round(img.width * k);
      canvas.height = Math.round(img.height * k);
      canvas.getContext("2d").drawImage(img, 0, 0, canvas.width, canvas.height);
      const blob = await new Promise((ok) => canvas.toBlob(ok, "image/jpeg", 0.85));
      const form = new FormData();
      form.append("file", new File([blob], "pizza.jpg", { type: "image/jpeg" }));
      const res = await this._hass.fetchWithAuth("/api/image/upload", { method: "POST", body: form });
      if (!res.ok) throw new Error(`erreur ${res.status}`);
      const old = this._draft.photo;
      this._draft.photo = (await res.json()).id;
      if (old) this._dropPhoto(old);
    } catch (err) {
      this._toast(`Photo non envoyée : ${err?.message || "format illisible"}`);
    }
    this._uploading = false;
    this._render();
  }

  _dropPhoto(id) { this._hass.callWS({ type: "image/delete", image_id: id }).catch(() => {}); }

  set hass(hass) {
    const before = this._state;
    this._hass = hass;
    const wanted = hass.states[this._config?.entity];
    this._state = wanted?.attributes.integration === DOMAIN ? wanted
      : Object.values(hass.states).find((s) => s.entity_id.startsWith("sensor.") && s.attributes.integration === DOMAIN);
    if (before !== this._state || !this._html.head) this._render();
  }

  async _call(service, data = {}) {
    try {
      await this._hass.callService(DOMAIN, service, data);
      return true;
    } catch (err) {
      this._toast(err?.message || "Action refusée");
      return false;
    }
  }

  _set(key, value, wait = 0) {
    this._pending[key] = value;
    clearTimeout(this._timer);
    this._timer = setTimeout(async () => {
      const sent = { ...this._pending };
      await this._call("set_recipe", sent);
      for (const k of Object.keys(sent)) if (this._pending[k] === sent[k]) delete this._pending[k];
      this._render();
    }, wait);
    this._render();
  }

  _bounded(key, raw) {
    const [low, high] = this._state.attributes.limits[key];
    return Math.min(high, Math.max(low, Math.round(raw * 100) / 100));
  }

  _change(e) {
    const t = e.target;
    if (t.dataset.num) {
      const v = parseFloat(String(t.value).replace(",", "."));
      if (Number.isFinite(v)) this._set(t.dataset.num, this._bounded(t.dataset.num, t.dataset.num === "balls" ? Math.round(v) : v));
      else t.value = this._recipe()[t.dataset.num];
    } else if (t.id === "photo") this._upload(t.files[0]);
    else if (t.id === "preset" && t.value) this._call("set_recipe", { preset: t.value });
    else if (t.id === "bake" && t.value) this._call("set_bake_time", { when: new Date(t.value).toISOString() });
  }

  async _click(e) {
    this._pressing = false;
    const b = e.target.closest("[data-do]");
    if (!b) return;
    // Sur iPhone, toucher un bouton laisse le curseur dans le champ, ce qui bloquerait la mise à jour.
    this.shadowRoot.activeElement?.matches("input,textarea,select") && this.shadowRoot.activeElement.blur();
    const { do: act, arg, key } = b.dataset;
    if (["cancel", "delete_journal", "delete_recipe", "reset_friction"].includes(act) && this._confirm !== act + (arg || "")) {
      this._confirm = act + (arg || "");
      setTimeout(() => { this._confirm = null; this._render(); }, 4000);
      return this._render();
    }
    this._confirm = null;
    if (act === "tab") this._tab = arg;
    else if (act === "step") this._set(key, this._bounded(key, Number(this._recipe()[key]) + Number(arg)), 450);
    else if (act === "set") this._set(key, arg);
    else if (act === "star") this._draft[key] = this._draft[key] === Number(arg) && key !== "rating" ? 0 : Number(arg);
    else if (act === "drop_photo") { this._dropPhoto(this._draft.photo); this._draft.photo = null; }
    else if (act === "save") {
      const name = (this._draft.name ?? "").trim();
      if (!name) return this.shadowRoot.querySelector("[data-draft=name]")?.focus();
      if (await this._call("save_recipe", { name })) this._draft.name = "";
      this._html.body = null;
    } else if (act === "finish") {
      const d = this._draft;
      const data = { rating: d.rating, notes: d.notes ?? "" };
      for (const k of [...Object.keys(CRITERIA), "photo"]) if (d[k]) data[k] = d[k];
      if (d.flour?.trim()) data.flour = d.flour.trim();
      const bake = parseInt(d.bake, 10);
      if (bake) data.bake_seconds = bake;
      if (await this._call("finish", data)) { this._draft = { rating: 0, notes: "" }; this._tab = "journal"; }
    } else if (act === "dough_temp") {
      const v = parseFloat(String(this._draft.dough ?? "").replace(",", "."));
      if (!Number.isFinite(v)) return this.shadowRoot.querySelector("[data-draft=dough]")?.focus();
      if (await this._call("set_dough_temp", { temperature: v })) this._draft.dough = "";
    } else if (act === "timer_start") {
      const kind = arg;
      const v = parseFloat(String(this._draft[`t_${kind}`] ?? "").replace(",", "."));
      this._audio ??= window.AudioContext ? new AudioContext() : null;
      this._audio?.resume();
      const data = { timer: kind };
      if (Number.isFinite(v)) data.seconds = Math.round(kind === "petrissage" ? v * 60 : v);
      await this._call("timer_start", data);
    } else if (act === "adjust") await this._call("adjust", { mode: arg });
    else if (act === "start") { if (await this._call("start")) this._tab = "planning"; }
    else if (act === "reuse") { if (await this._call("reuse", { id: arg })) this._tab = "recette"; }
    else if (act === "delete_journal") await this._call(act, { id: arg });
    else if (act === "delete_recipe") await this._call(act, { key: arg });
    else if (act === "step_done" && arg) await this._call(act, { step: arg });
    else await this._call(act);
    this._render();
  }

  _recipe() { return { ...this._state.attributes.recipe, ...this._pending }; }

  _put(id, html) {
    if (this._html[id] === html) return;
    this._html[id] = html;
    this.shadowRoot.getElementById(id).innerHTML = html;
  }

  _render() {
    if (!this._config || !this._hass || this._pressing) return;
    const root = this.shadowRoot;
    if (!root.getElementById("body")) {
      root.innerHTML = `<style>${CSS}</style><ha-card><div class="hero"><div class="head" id="head"></div><svg viewBox="0 0 120 64" aria-hidden="true" id="scene"></svg></div><div id="bar"></div><div id="tabs"></div><div class="body" id="body"></div></ha-card>`;
      this._html = {};
    }
    const st = this._state;
    if (!st || !st.attributes.plan) {
      this._put("scene", scene("aucune"));
      this._put("head", '<div class="big">Pâte à pizza</div>');
      this._put("bar", ""); this._put("tabs", "");
      return this._put("body", `<p class="note">${st ? "L'intégration démarre…" : "Ajoute d'abord l'intégration « Pâte à pizza » dans Paramètres → Appareils et services."}</p>`);
    }
    const a = st.attributes;
    const active = st.state !== "aucune";
    const next = active ? a.plan.find((s) => !s.done_at) : null;
    this._put("scene", scene(st.state, a.plan.length, active ? a.plan.filter((x) => x.done_at).length : 0));
    this._put("head", this._head(st.state, a, next));
    this._put("bar", '<div class="bar"></div>');
    if (this._config.compact) {
      this._put("tabs", "");
      const cta = this._cta(st.state, a, next);
      root.getElementById("body").hidden = !cta;
      root.getElementById("body").style.display = cta ? "" : "none";
      return this._put("body", cta);
    }
    this._put("tabs", `<div class="tabs" role="tablist">${[["recette", active ? "Ingrédients" : "Recette"], ["planning", "Planning"], ["journal", "Journal"]].map(([k, l]) => `<button role="tab" data-do="tab" data-arg="${k}" aria-selected="${this._tab === k}">${l}</button>`).join("")}</div>`);
    // Ne pas effacer une saisie en cours.
    const focused = root.activeElement;
    if (focused?.matches("input:not([type=file]),textarea,select") && root.getElementById("body").contains(focused)) return;
    if (active && !next) this._prefill(a);
    if (next && a.timers[next.key]) this._draft[`t_${next.key}`] ??= num(next.key === "petrissage" ? a.timers.petrissage / 60 : a.timers[next.key]).replace(/\s/g, "");
    const html = this[`_${this._tab}`](a, st.state, active, next);
    this._put("body", html);
    for (const el of root.querySelectorAll("[data-draft]")) el.value = this._draft[el.dataset.draft] ?? "";
    this._countdown();
  }

  _head(state, a, next) {
    const text = (title, sub, cls = "") => `<div class="big">${title}</div><div class="sub${cls}">${sub}</div>`;
    if (state === "aucune") {
      const w = when(a.bake_at);
      const { balls, ball_weight: weight } = this._recipe();
      return text(`${num(balls)} pâton${balls > 1 ? "s" : ""} de ${num(weight)} g`, `${esc(a.recipe.name)}, cuisson ${w.label} à ${w.time}`);
    }
    if (!next) return text("Alors, cette pizza ?", "Note-la pour t'en souvenir");
    const w = when(next.at);
    const g = gap(next.at);
    return text(esc(next.name), `${cap(g)}, ${w.label} à ${w.time}`, g.startsWith("en retard") ? " late" : "");
  }

  _cta(state, a, next) {
    if (state === "aucune") return '<button class="cta" data-do="start">Lancer la fournée</button>';
    if (next) return `<button class="cta" data-do="step_done" data-arg="${next.key}">C'est fait : ${esc(next.name.toLowerCase())}</button>`;
    return "";
  }

  _stepper(key, [label, unit, step], a) {
    const v = this._recipe()[key];
    return `<div class="field"><span>${label}</span><span class="step"><button data-do="step" data-key="${key}" data-arg="${-step}" aria-label="Diminuer : ${label}">−</button>
      <label><input data-num="${key}" inputmode="decimal" aria-label="${label}" value="${num(v, 2).replace(/\s/g, "")}"><em>${unit}</em></label>
      <button data-do="step" data-key="${key}" data-arg="${step}" aria-label="Augmenter : ${label}">+</button></span></div>`;
  }

  _seg(key, options, label) {
    const v = this._recipe()[key];
    return `<div class="field"><span>${label}</span><span class="seg">${Object.entries(options).map(([k, l]) => `<button data-do="set" data-key="${key}" data-arg="${k}" aria-pressed="${v === k}">${l}</button>`).join("")}</span></div>`;
  }

  _ingredients(a) {
    const temp = { preferment: a.water_temps.pref, petrissage: a.water_temps.knead };
    return a.plan.filter((s) => s.items.length).map((s) => `<div class="ing"><h4>${esc(s.name)}${temp[s.key] == null ? "" : `<span>eau à ${temp[s.key]} °C</span>`}</h4><dl>${s.items.map((i) => `<dt>${esc(i.name)}</dt><dd>${esc(i.qty)}</dd>`).join("")}</dl></div>`).join("");
  }

  // Retard, température de pâte et minuteur : communs aux onglets Ingrédients et Planning.
  _alerts(a) {
    const d = a.delay;
    const late = !d ? "" : `<div class="panel" role="status"><p><b>${span(d.minutes)} de retard.</b> Sans rien changer, la levée en cours sera raccourcie d'autant.</p>
      ${d.cold ? `<button class="cta" data-do="adjust" data-arg="frigo">Raccourcir le frigo (${hours(d.cold_h)} → ${span(Math.round(d.cold_h * 60 - d.minutes))})</button>` : ""}
      <button class="${d.cold ? "ghost" : "cta"}" data-do="adjust" data-arg="repas">Décaler le repas à ${when(new Date(+new Date(a.bake_at) + d.minutes * 6e4)).time}</button>
      <button class="ghost" data-do="adjust" data-arg="garder">Garder l'horaire</button></div>`;
    const k = a.knead;
    if (!k || k.water == null) return late;
    if (k.dough_temp != null) return `${late}<p class="note">Pâte mesurée à ${num(k.dough_temp)} °C. Échauffement du pétrin retenu : ${num(a.friction.value)} °C.</p>`;
    return `${late}<div class="panel"><p><b>Température de la pâte ?</b> Mesurée à cœur en fin de pétrissage (${num(a.target_temp)} °C visés), elle règle l'eau des prochaines fournées.</p>
      <div class="row"><label class="unit"><input class="txt" inputmode="decimal" data-draft="dough" aria-label="Température de la pâte">°C</label><button class="ghost" data-do="dough_temp">Enregistrer</button></div></div>`;
  }

  _timerPanel(a, next) {
    const c = a.countdown;
    if (c) return `<div class="panel"><p>${c.kind === "petrissage" ? "Pétrissage" : "Cuisson"}</p><div class="count" id="count" role="timer"></div><button class="ghost" data-do="timer_stop">Arrêter le minuteur</button></div>`;
    const kind = next?.key;
    if (!a.timers[kind]) return "";
    const min = kind === "petrissage";
    return `<div class="panel"><div class="row"><label class="unit"><input class="txt" inputmode="decimal" data-draft="t_${kind}" aria-label="Durée du minuteur">${min ? "min" : "s"}</label><button class="ghost" data-do="timer_start" data-arg="${kind}">Lancer le minuteur</button></div></div>`;
  }

  _prefill(a) {
    const last = a.journal.find((j) => j.flour);
    this._draft.flour ??= last?.flour ?? "";
    this._draft.bake ??= String(a.timers.cuisson);
  }

  _recette(a, state, active, next) {
    const q = a.quantities;
    const total = `<p class="note">${active ? `${esc(a.recipe.name)}. ` : ""}Total : farine ${grams(q.flour)}, eau ${grams(q.water)}. Calculé pour une cuisine à ${num(a.room_temp)} °C${a.friction.measured ? `, avec ${num(a.friction.value)} °C d'échauffement mesuré` : ""}.</p>`;
    const warm = a.water_temps.too_warm ? '<p class="warn">Même avec de l\'eau glacée, la pâte finira trop chaude : passe farine et préferment 30 min au frigo avant de pétrir.</p>' : "";
    const range = !active && a.recipe.point_h > 0 && (a.room_temp < 19 || a.room_temp > 24) ? `<p class="warn">Ta cuisine est à ${num(a.room_temp)} °C : cette recette demande 19 à 24 °C pour la levée. Trouve un endroit plus ${a.room_temp < 19 ? "chaud" : "frais"}.</p>` : "";
    if (active) return this._alerts(a) + this._ingredients(a) + total + warm + this._timerPanel(a, next) + (next ? this._cta(state, a, next) : this._rate(a));
    const direct = this._recipe().method === "directe";
    const rows = (set) => Object.entries(set).filter(([, d]) => !direct || d[3]).map(([k, d]) => this._stepper(k, d, a)).join("");
    const hit = a.presets.find((p) => p.name === a.recipe.name);
    const opt = (p) => `<option value="${esc(p.key)}"${p === hit ? " selected" : ""}>${esc(p.name)}</option>`;
    const mine = a.presets.filter((p) => p.custom);
    return `<select id="preset" aria-label="Recette de départ">${hit ? "" : `<option value="" selected>${esc(a.recipe.name)}</option>`}${mine.length ? `<optgroup label="Mes recettes">${mine.map(opt).join("")}</optgroup>` : ""}<optgroup label="Points de départ">${a.presets.filter((p) => !p.custom).map(opt).join("")}</optgroup></select>
      <div>${this._stepper("balls", ["Pâtons", "", 1], a)}${this._stepper("ball_weight", ["Poids d'un pâton", "g", 10], a)}</div>
      ${this._ingredients(a)}${total}${warm}${range}
      <div><details data-open="set"${this._open.set ? " open" : ""}><summary>Réglages de la pâte</summary>${this._seg("method", METHODS, "Méthode")}${this._seg("yeast", YEASTS, "Levure")}${rows(SETTINGS)}${a.friction.measured ? `<p class="note">Échauffement du pétrin : ${num(a.friction.value)} °C, déduit de ${a.friction.count} mesure${a.friction.count > 1 ? "s" : ""}.</p><button class="link" data-do="reset_friction">${this._confirm === "reset_friction" ? "Confirmer" : "Oublier les mesures"}</button>` : ""}${this._recipe().yeast_auto ? `<p class="note">Levure ajustée toute seule à la température de la cuisine (${num(a.room_temp)} °C). La modifier fige la dose.</p>` : ""}</details>
      <details data-open="save"${this._open.save ? " open" : ""}><summary>Enregistrer cette recette</summary><div class="row"><input class="txt" data-draft="name" maxlength="60" placeholder="Nom de la recette" aria-label="Nom de la recette"><button class="ghost" data-do="save">Enregistrer</button></div>
      ${hit?.custom ? `<button class="link" data-do="delete_recipe" data-arg="${esc(hit.key)}">${this._confirm === `delete_recipe${hit.key}` ? "Confirmer la suppression" : `Supprimer « ${esc(hit.name)} »`}</button>` : ""}</details></div>
      ${this._cta(state, a)}`;
  }

  _planning(a, state, active, next) {
    const d = new Date(a.bake_at);
    const local = new Date(d - d.getTimezoneOffset() * 6e4).toISOString().slice(0, 16);
    const lateStart = !active && new Date(a.plan[0].at) < Date.now() - 6e4;
    const night = a.plan.filter((s) => !s.done_at && isNight(s.at));
    const direct = this._recipe().method === "directe";
    return `${this._alerts(a)}<label class="field"><span>Cuisson</span><input class="txt" style="width:auto" type="datetime-local" id="bake" value="${local}"></label>
      ${lateStart ? `<p class="warn">Trop court : il aurait fallu commencer ${gap(a.plan[0].at).replace("en retard de", "il y a")}. Décale la cuisson ou raccourcis les durées.</p>` : ""}
      ${night.length ? `<p class="warn">🌙 ${night.length > 1 ? "Des étapes tombent" : `« ${esc(night[0].name)} » tombe`} entre 23:00 et 07:00.${active ? "" : " Joue sur les durées ci-dessous."}</p>` : ""}
      ${active ? "" : '<button class="ghost" data-do="set_bake_time">Premier dîner possible (19:30)</button>'}
      <ol>${a.plan.map((s) => { const w = when(s.done_at ?? s.at); return `<li class="${s.done_at ? "done" : s === next ? "now" : ""}"><time datetime="${s.at}"><b>${w.time}</b><small>${w.label}</small></time><span class="dot"></span><div><b>${esc(s.name)}</b>${isNight(s.at) && !s.done_at ? " 🌙" : ""}${s.done_at ? "<p>Fait</p>" : active && s !== next ? "" : `<p>${esc(s.text)}</p>`}</div></li>`; }).join("")}</ol>
      ${active ? "" : `<details data-open="times"${this._open.times ?? night.length ? " open" : ""}><summary>Durées</summary>${Object.entries(TIMES).filter(([k, x]) => !direct || x[3] || this._recipe()[k] > 0).map(([k, x]) => this._stepper(k, x, a)).join("")}</details>`}
      ${active ? this._timerPanel(a, next) : ""}
      ${active && !next ? this._rate(a) : this._cta(state, a, next)}
      ${active ? `<div class="row">${a.plan.some((s) => s.done_at) ? '<button class="ghost" data-do="step_undo">Annuler la dernière étape</button>' : ""}<button class="ghost" data-do="cancel">${this._confirm === "cancel" ? "Confirmer l'abandon" : "Abandonner"}</button></div>` : ""}`;
  }

  _stars(key, label) {
    const r = this._draft[key] || 0;
    return `<div class="stars" role="group" aria-label="${label}">${[1, 2, 3, 4, 5].map((n) => `<button data-do="star" data-key="${key}" data-arg="${n}" class="${n <= r ? "on" : ""}" aria-label="${n} sur 5" aria-pressed="${n === r}">${n <= r ? "★" : "☆"}</button>`).join("")}</div>`;
  }

  _rate(a) {
    const d = this._draft;
    const flours = [...new Set(a.journal.map((j) => j.flour).filter(Boolean))];
    const photo = !a.photos ? "" : `${d.photo ? `<img class="photo" src="/api/image/serve/${d.photo}/512x512" alt="Photo de la fournée">` : ""}
      <div class="row"><label class="ghost pick">${this._uploading ? "Envoi…" : d.photo ? "Changer la photo" : "Ajouter une photo"}<input type="file" id="photo" accept="image/*"></label>${d.photo ? '<button class="ghost" data-do="drop_photo">Retirer</button>' : ""}</div>`;
    return `${this._stars("rating", "Note globale")}
      <div>${Object.entries(CRITERIA).map(([k, l]) => `<div class="mini"><span>${l}</span>${this._stars(k, l)}</div>`).join("")}</div>
      <label class="field"><span>Farine</span><input class="txt" style="width:62%" maxlength="60" list="flours" data-draft="flour" placeholder="Caputo Nuvola…"></label><datalist id="flours">${flours.map((f) => `<option value="${esc(f)}">`).join("")}</datalist>
      <label class="field"><span>Cuisson</span><span class="unit"><input class="txt" inputmode="numeric" data-draft="bake">s</span></label>
      <textarea class="txt" rows="3" maxlength="500" data-draft="notes" aria-label="Remarques" placeholder="Ce qu'il faut garder ou changer la prochaine fois…"></textarea>
      ${photo}
      ${d.rating ? '<button class="cta" data-do="finish">Ajouter au journal</button>' : '<p class="note">Choisis une note globale pour archiver la fournée.</p>'}`;
  }

  _journal(a, state, active, next) {
    const rate = active && !next ? this._rate(a) : "";
    if (!a.journal.length) return `${rate}<p class="note">Tes fournées notées apparaîtront ici, avec leur recette complète pour comparer et recommencer.</p>`;
    return rate + a.journal.map((j) => {
      const r = j.recipe;
      const parts = [METHODS[r.method] + (r.method === "directe" ? "" : ` ${num(r.pref_pct)} % (à ${num(r.pref_hydration)} %)`), `hydratation ${num(r.hydration)} %`, `sel ${num(r.salt)} %`, r.oil ? `huile ${num(r.oil)} %` : "", r.pref_cold_h ? `préferment au frigo ${hours(r.pref_cold_h)}` : "", r.point_h ? `pointage ${hours(r.point_h)}` : "", r.bulk_h ? `masse au frigo ${hours(r.bulk_h)}` : "", r.ball_cold_h ? `pâtons au frigo ${hours(r.ball_cold_h)}` : "", `apprêt ${hours(r.proof_h)}`].filter(Boolean);
      const marks = Object.entries(CRITERIA).filter(([k]) => j[k]).map(([k, l], i) => `${i ? l.toLowerCase() : l} ${j[k]}/5`);
      const facts = [j.flour ? esc(j.flour) : "", j.dough_temp ? `pâte à ${num(j.dough_temp)} °C` : "", j.bake_seconds ? `cuisson ${num(j.bake_seconds)} s` : ""].filter(Boolean);
      return `<div class="log"><header><span>${new Date(j.date).toLocaleDateString("fr-FR", { day: "numeric", month: "long", year: "numeric" })}</span><span class="sc" role="img" aria-label="${j.rating} sur 5">${"★".repeat(j.rating)}${"☆".repeat(5 - j.rating)}</span></header>
        ${/^[0-9a-f]{32}$/.test(j.photo ?? "") ? `<img class="photo" loading="lazy" src="/api/image/serve/${j.photo}/512x512" alt="Photo de la fournée">` : ""}
        ${marks.length ? `<p>${marks.join(", ")}</p>` : ""}${facts.length ? `<p>${facts.join(", ")}</p>` : ""}
        ${j.notes ? `<p>${esc(j.notes)}</p>` : ""}<p class="note">${esc(r.name)} : ${parts.join(", ")}</p>
        ${active ? "" : `<button class="link" data-do="reuse" data-arg="${esc(j.id)}">Refaire celle-ci</button>`}<button class="link" data-do="delete_journal" data-arg="${esc(j.id)}">${this._confirm === `delete_journal${j.id}` ? "Confirmer" : "Supprimer"}</button></div>`;
    }).join("");
  }
}

if (!customElements.get("pate-pizza-card")) {
  customElements.define("pate-pizza-card", PatePizzaCard);
  window.customCards = window.customCards || [];
  window.customCards.push({ type: "pate-pizza-card", name: "Pâte à pizza", description: "Recette, planning à rebours et journal des fournées", preview: true });
  console.info(`pate-pizza-card ${VERSION}`);
}
