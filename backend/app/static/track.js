/*! DX-CRM tracking — by Digital Xperience
 * Instalação: <script async src="https://SEU-CRM/api/v1/public/track.js" data-site="CHAVE"></script>
 * Respeita o consentimento: sem consentimento não grava identificadores nem envia dados (quando o site o exige).
 * Consentimento: window.dxTrack('consent', {analytics: true, ads: true}) ou Google Consent Mode
 * (gtag('consent', 'update', {analytics_storage: 'granted', ad_storage: 'granted'})).
 */
(function (w, d) {
  "use strict";
  var script = d.currentScript || d.querySelector("script[data-site][src*='track.js']");
  if (!script) return;
  var SITE = script.getAttribute("data-site");
  var BASE = script.src.replace(/\/track\.js.*$/, "");
  var KEYS = ["utm_source", "utm_medium", "utm_campaign", "utm_content", "utm_term", "gclid", "gbraid", "wbraid",
    "fbclid", "campaign_id", "ad_id", "adset_id"];
  var TTL = 90 * 24 * 3600 * 1000;
  var cfg = null, consent = { analytics: false, ads: false }, started = false;
  var queue = (w.dxTrack && w.dxTrack.q) || [];

  function store(k, v) { try { if (v === null) localStorage.removeItem(k); else localStorage.setItem(k, JSON.stringify(v)); } catch (e) {} }
  function load(k) { try { var v = JSON.parse(localStorage.getItem(k) || "null"); return v && v.exp && v.exp < Date.now() ? null : v; } catch (e) { return null; } }
  function rid() { var a = new Uint8Array(16); (w.crypto || w.msCrypto).getRandomValues(a); return Array.prototype.map.call(a, function (b) { return ("0" + b.toString(16)).slice(-2); }).join(""); }

  function params() {
    var out = {}, q = new URLSearchParams(w.location.search);
    KEYS.forEach(function (k) { var v = q.get(k); if (v) out[k] = v.slice(0, 500); });
    return out;
  }
  function allowed() { return cfg && (!cfg.require_consent || consent.analytics); }

  function visitor() {
    var v = load("dx_vid");
    if (!v) { v = { id: rid(), exp: Date.now() + TTL }; store("dx_vid", v); }
    return v.id;
  }

  function touch() {
    var p = params(), sessionSeen = false;
    try { sessionSeen = sessionStorage.getItem("dx_seen") === "1"; } catch (e) {}
    var hasParams = Object.keys(p).length > 0;
    if (sessionSeen && !hasParams) return; // só regista entradas (landing) e novas campanhas
    try { sessionStorage.setItem("dx_seen", "1"); } catch (e) {}
    p.landing_page = (w.location.origin + w.location.pathname).slice(0, 500);
    if (d.referrer && d.referrer.indexOf(w.location.host) === -1) p.referrer = d.referrer.slice(0, 500);
    var last = { p: p, exp: Date.now() + TTL };
    if (!load("dx_first")) store("dx_first", last);
    store("dx_last", last);
    var body = JSON.stringify({ visitor_id: visitor(), attribution: p, consent: consent });
    var url = BASE + "/t/" + encodeURIComponent(SITE) + "/collect";
    if (navigator.sendBeacon) navigator.sendBeacon(url, new Blob([body], { type: "text/plain" }));
    else fetch(url, { method: "POST", body: body, keepalive: true, mode: "no-cors", headers: { "Content-Type": "text/plain" } });
  }

  // Preenche campos ocultos nos formulários do site para que a lead chegue ao CRM com a origem.
  function decorate(root) {
    if (!allowed()) return;
    var last = load("dx_last"), vid = visitor();
    var values = { dx_visitor_id: vid };
    if (last && last.p) KEYS.concat(["landing_page", "referrer"]).forEach(function (k) { if (last.p[k]) values[k] = last.p[k]; });
    Array.prototype.forEach.call((root || d).querySelectorAll("form"), function (f) {
      if (f.getAttribute("data-dx-ignore") !== null) return;
      Object.keys(values).forEach(function (k) {
        var el = f.querySelector("input[name='" + k + "']");
        if (!el) { el = d.createElement("input"); el.type = "hidden"; el.name = k; f.appendChild(el); }
        if (!el.value) el.value = values[k];
      });
    });
  }

  function start() {
    if (started || !allowed()) return;
    started = true;
    visitor(); touch(); decorate();
    if (w.MutationObserver) new MutationObserver(function () { decorate(); }).observe(d.documentElement, { childList: true, subtree: true });
  }

  function setConsent(c) {
    if (!c) return;
    if (typeof c.analytics === "boolean") consent.analytics = c.analytics;
    if (typeof c.ads === "boolean") consent.ads = c.ads;
    if (cfg && cfg.require_consent && !consent.analytics) { store("dx_vid", null); store("dx_first", null); store("dx_last", null); started = false; return; }
    start();
  }

  // Google Consent Mode (dataLayer).
  function readConsentMode() {
    var dl = w.dataLayer || [];
    for (var i = 0; i < dl.length; i++) {
      var e = dl[i];
      if (e && e[0] === "consent" && (e[1] === "default" || e[1] === "update") && e[2]) {
        if (e[2].analytics_storage) consent.analytics = e[2].analytics_storage === "granted";
        if (e[2].ad_storage) consent.ads = e[2].ad_storage === "granted";
      }
    }
  }

  function api(cmd, arg) {
    if (cmd === "consent") setConsent(arg);
    else if (cmd === "get") return allowed() ? { visitor_id: visitor(), first: (load("dx_first") || {}).p, last: (load("dx_last") || {}).p } : null;
    else if (cmd === "decorate") decorate(arg);
  }
  w.dxTrack = api;

  fetch(BASE + "/t/" + encodeURIComponent(SITE) + "/config", { credentials: "omit" })
    .then(function (r) { return r.ok ? r.json() : null; })
    .then(function (c) {
      if (!c) return;
      cfg = c;
      readConsentMode();
      if (w.dataLayer && w.dataLayer.push) {
        var orig = w.dataLayer.push;
        w.dataLayer.push = function () { var r = orig.apply(this, arguments); var before = consent.analytics; readConsentMode(); if (consent.analytics !== before) setConsent(consent); return r; };
      }
      queue.forEach(function (a) { api(a[0], a[1]); });
      start();
    })
    .catch(function () {});
})(window, document);
