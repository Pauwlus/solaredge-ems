/* SolarEdge EMS card 0.1.0 */
const TEXT = {
  en: { solar: "Solar", battery: "Battery", grid: "Grid", price: "Price", charging: "charging", discharging: "discharging", import: "import", export: "export", test: "Test mode: log only", none: "No consumers yet", missing: "SolarEdge EMS is not set up" },
  nl: { solar: "Zon", battery: "Accu", grid: "Net", price: "Prijs", charging: "laadt", discharging: "ontlaadt", import: "afname", export: "teruglevering", test: "Proefstand: alleen loggen", none: "Nog geen verbruikers", missing: "SolarEdge EMS is niet ingesteld" },
  de: { solar: "PV", battery: "Batterie", grid: "Netz", price: "Preis", charging: "lädt", discharging: "entlädt", import: "Bezug", export: "Einspeisung", test: "Testmodus: nur protokollieren", none: "Noch keine Verbraucher", missing: "SolarEdge EMS ist nicht eingerichtet" },
};
const REASONS = {
  en: { cheap: "Cheap power", solar: "Solar surplus", guarantee: "Guarantee", waiting: "Waiting", battery: "Battery discharging", ready: "Ready", unavailable: "Not available", disabled: "Smart control off", manual: "Manual", grid_limit: "Grid limit", min_on: "Minimum on time", starting: "Starting", discharging: "Battery discharging", normal: "Normal", unknown: "Unknown" },
  nl: { cheap: "Goedkope stroom", solar: "Zonoverschot", guarantee: "Garantie", waiting: "Wacht", battery: "Accu ontlaadt", ready: "Klaar", unavailable: "Niet beschikbaar", disabled: "Slim sturen uit", manual: "Handmatig", grid_limit: "Netlimiet", min_on: "Minimale aantijd", starting: "Opstarten", discharging: "Accu ontlaadt", normal: "Normaal", unknown: "Onbekend" },
  de: { cheap: "Günstiger Strom", solar: "PV-Überschuss", guarantee: "Garantie", waiting: "Wartet", battery: "Batterie entlädt", ready: "Fertig", unavailable: "Nicht verfügbar", disabled: "Steuerung aus", manual: "Manuell", grid_limit: "Netzgrenze", min_on: "Mindestlaufzeit", starting: "Startet", discharging: "Batterie entlädt", normal: "Normal", unknown: "Unbekannt" },
};
const esc = (s) => String(s).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));

class SolarEdgeEmsCard extends HTMLElement {
  setConfig(config) { this._config = config || {}; this._sig = null; if (!this.shadowRoot) this.attachShadow({ mode: "open" }); }
  getCardSize() { return 6; }
  static getStubConfig() { return {}; }

  set hass(hass) {
    const lang = this._config.language || String(hass.language || "en").slice(0, 2);
    const t = TEXT[lang] || TEXT.en, r = REASONS[lang] || REASONS.en;
    const hub = Object.values(hass.states).find((s) => s.attributes.ems_overview);
    const sig = JSON.stringify([lang, hub?.state, hub?.attributes]);
    if (sig === this._sig) return;
    this._sig = sig;
    if (!hub) { this.shadowRoot.innerHTML = `<ha-card style="padding:16px">${t.missing}</ha-card>`; return; }
    const a = hub.attributes;
    const kw = (w) => (w == null ? "–" : `${(Math.abs(w) / 1000).toLocaleString(lang, { maximumFractionDigits: 1 })} kW`);
    const tile = (color, name, value, sub) => `<div class="tile" style="border-color:${color}"><small>${name}</small><b>${value}</b><small>${sub}</small></div>`;
    const rows = a.consumers.map((c) => {
      const until = c.deadline ? new Date(c.deadline).toLocaleTimeString(lang, { hour: "2-digit", minute: "2-digit" }) : "";
      return `<div class="row ${c.running ? "on" : ""}"><div><b>${esc(c.name)}</b><small>${r[c.reason] || c.reason}${until ? ` · ⏱ ${until}` : ""}</small></div><div class="right"><b>${c.running ? "●" : "○"}</b><small>${kw(c.power)}</small></div></div>`;
    }).join("");
    this.shadowRoot.innerHTML = `<style>
      ha-card{padding:16px} header{display:flex;justify-content:space-between;align-items:center;font-size:18px;font-weight:700}
      .pill{font-size:13px;padding:4px 12px;border-radius:14px;background:var(--secondary-background-color)}
      .tiles{display:grid;grid-template-columns:repeat(4,1fr);gap:8px;margin:16px 0} .tile{border-top:4px solid;padding-top:6px;min-width:0}
      .tile b{display:block;font-size:19px} small{display:block;color:var(--secondary-text-color);font-size:12px}
      .row{display:flex;justify-content:space-between;background:var(--secondary-background-color);border-left:5px solid var(--disabled-text-color);border-radius:8px;padding:10px 14px;margin-top:8px}
      .row.on{border-left-color:var(--success-color,#43a047)} .right{text-align:right} footer{margin-top:12px;color:var(--warning-color);font-size:13px}
    </style><ha-card>
      <header><span>${esc(this._config.title || "SolarEdge EMS")}</span><span class="pill">${r[hub.state] || hub.state}</span></header>
      <div class="tiles">
        ${tile("#ffc53d", t.solar, kw(a.solar), "")}
        ${tile("#4dd4ac", t.battery, a.soc == null ? "–" : `${Math.round(a.soc)}%`, `${a.battery >= 0 ? t.charging : t.discharging} ${kw(a.battery)}`)}
        ${tile("#5aa9ff", t.grid, kw(a.grid), a.grid >= 0 ? t.import : t.export)}
        ${tile("#c49bff", t.price, a.price == null ? "–" : a.price.toFixed(2), "/kWh")}
      </div>${rows || `<small>${t.none}</small>`}
      ${a.test_mode ? `<footer>${t.test}</footer>` : ""}</ha-card>`;
  }
}
customElements.define("solaredge-ems-card", SolarEdgeEmsCard);
window.customCards = window.customCards || [];
window.customCards.push({ type: "solaredge-ems-card", name: "SolarEdge EMS", preview: true });
