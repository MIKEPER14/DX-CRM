/* DX-CRM — chat do website. Uso: <script async src=".../api/v1/public/chat.js" data-chat="dxc_..."></script>
   Sem cookies. Guarda apenas um identificador aleatório da conversa no localStorage deste site. */
(function () {
  var s = document.currentScript || document.querySelector("script[data-chat]");
  if (!s || window.__dxChat) return;
  window.__dxChat = true;
  var key = s.getAttribute("data-chat");
  var base = s.src.split("/api/v1/public/")[0] + "/api/v1/public/chat/" + encodeURIComponent(key);
  var storeKey = "dx_chat_" + key;
  var cfg = null, open = false, last = null, timer = null, seen = {};

  function token() {
    var t = null;
    try { t = localStorage.getItem(storeKey); } catch (e) {}
    if (!t || !/^[A-Za-z0-9_-]{24,64}$/.test(t)) {
      var a = new Uint8Array(24); (window.crypto || window.msCrypto).getRandomValues(a);
      t = Array.prototype.map.call(a, function (b) { return ("0" + b.toString(16)).slice(-2); }).join("");
      try { localStorage.setItem(storeKey, t); } catch (e) {}
    }
    return t;
  }
  function el(tag, css, text) { var e = document.createElement(tag); if (css) e.style.cssText = css; if (text) e.textContent = text; return e; }
  function visitorId() { try { var v = JSON.parse(localStorage.getItem("dx_vid") || "null"); return v && (v.v || v.id || v); } catch (e) { return null; } }

  function build() {
    var color = cfg.color || "#FF6600";
    var btn = el("button", "position:fixed;right:20px;bottom:20px;z-index:2147483000;width:56px;height:56px;border-radius:50%;border:0;cursor:pointer;box-shadow:0 6px 20px rgba(0,0,0,.2);color:#fff;font-size:24px;background:" + color, "💬");
    btn.setAttribute("aria-label", cfg.title || "Chat");
    var panel = el("div", "position:fixed;right:20px;bottom:88px;z-index:2147483000;width:340px;max-width:calc(100vw - 40px);height:460px;max-height:calc(100vh - 120px);display:none;flex-direction:column;background:#fff;border-radius:14px;box-shadow:0 12px 40px rgba(0,0,0,.25);font:14px/1.4 system-ui,sans-serif;color:#111;overflow:hidden");
    var head = el("div", "padding:12px 14px;color:#fff;font-weight:600;background:" + color, cfg.title || "Fale connosco");
    if (cfg.demo) head.textContent += " (DEMONSTRAÇÃO)";
    var list = el("div", "flex:1;overflow-y:auto;padding:12px;background:#f7f7f8");
    var form = el("form", "display:flex;flex-direction:column;gap:6px;padding:10px;border-top:1px solid #eee");
    var name = el("input", "padding:8px;border:1px solid #ddd;border-radius:8px"); name.placeholder = "Nome"; name.maxLength = 120;
    var email = el("input", "padding:8px;border:1px solid #ddd;border-radius:8px"); email.placeholder = "Email"; email.type = "email"; email.maxLength = 200;
    var trap = el("input", "position:absolute;left:-9999px"); trap.tabIndex = -1; trap.autocomplete = "off"; trap.name = "website";
    var row = el("div", "display:flex;gap:6px");
    var input = el("textarea", "flex:1;padding:8px;border:1px solid #ddd;border-radius:8px;resize:none;height:40px;font:inherit"); input.placeholder = "Escreva a sua mensagem…"; input.maxLength = 2000;
    var send = el("button", "border:0;border-radius:8px;padding:0 14px;color:#fff;cursor:pointer;background:" + color, "Enviar"); send.type = "submit";
    var err = el("div", "color:#b91c1c;font-size:12px;display:none");
    var note = el("div", "color:#666;font-size:11px", "Ao enviar, os seus dados são tratados para responder ao seu pedido.");
    row.appendChild(input); row.appendChild(send);
    if (cfg.ask_contact) { form.appendChild(name); form.appendChild(email); }
    form.appendChild(trap); form.appendChild(row); form.appendChild(err); form.appendChild(note);
    panel.appendChild(head); panel.appendChild(list); panel.appendChild(form);
    document.body.appendChild(panel); document.body.appendChild(btn);
    if (cfg.greeting) add({ id: "greet", from: "team", text: cfg.greeting });

    function add(m) {
      if (seen[m.id]) return; seen[m.id] = 1;
      var mine = m.from === "visitor";
      var b = el("div", "max-width:80%;margin:4px 0;padding:8px 10px;border-radius:12px;white-space:pre-wrap;word-wrap:break-word;" + (mine ? "margin-left:auto;color:#fff;background:" + color : "background:#fff;border:1px solid #eee"), m.text || "");
      list.appendChild(b); list.scrollTop = list.scrollHeight;
      if (m.at && (!last || m.at > last)) last = m.at;
    }
    function poll() {
      var u = base + "/messages?token=" + token() + (last ? "&after=" + encodeURIComponent(last) : "");
      fetch(u).then(function (r) { return r.ok ? r.json() : { messages: [] }; }).then(function (d) { (d.messages || []).forEach(add); }).catch(function () {});
    }
    btn.onclick = function () {
      open = !open; panel.style.display = open ? "flex" : "none";
      clearInterval(timer);
      if (open) { poll(); timer = setInterval(poll, 5000); input.focus(); }
    };
    input.addEventListener("keydown", function (e) { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); form.requestSubmit ? form.requestSubmit() : form.onsubmit(e); } });
    form.onsubmit = function (e) {
      e.preventDefault(); err.style.display = "none";
      var text = input.value.trim(); if (!text) return;
      var body = { token: token(), text: text, website: trap.value, visitor_id: visitorId() };
      if (cfg.ask_contact) { body.name = name.value.trim(); body.email = email.value.trim(); }
      send.disabled = true;
      fetch(base + "/messages", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) })
        .then(function (r) { return r.json().then(function (d) { return { ok: r.ok, d: d }; }); })
        .then(function (x) {
          if (!x.ok) { err.textContent = x.d.detail || "Não foi possível enviar."; err.style.display = "block"; return; }
          input.value = ""; if (x.d.message) add(x.d.message);
          if (cfg.ask_contact) { name.style.display = "none"; email.style.display = "none"; }
        })
        .catch(function () { err.textContent = "Sem ligação. Tente novamente."; err.style.display = "block"; })
        .then(function () { send.disabled = false; });
    };
  }
  fetch(base + "/config").then(function (r) { return r.ok ? r.json() : null; }).then(function (c) {
    if (!c) return; cfg = c;
    if (document.body) build(); else document.addEventListener("DOMContentLoaded", build);
  }).catch(function () {});
})();
