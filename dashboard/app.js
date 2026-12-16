"use strict";
// Dashboard client. No framework and no CDN: a local gateway has to work offline.
var POLL = 2000;
var LABELS = {
  claude: "Claude Code", codex: "Codex CLI", cursor: "Cursor", cline: "Cline",
  copilot: "GitHub Copilot", opencode: "OpenCode", gemini: "Gemini CLI",
  antigravity: "Antigravity", windsurf: "Windsurf", zed: "Zed", aider: "Aider"
};
var RAILS = {
  code_diet: ["Context compression", "Trims repeated tool logs and long file dumps before they cost a token."],
  anti_loop: ["2-strike breaker", "Bans a strategy after two identical failures and forces a pivot."],
  redact: ["Secret redaction", "Strips keys, tokens, and connection strings on the way out."],
  auto_spec: ["Senior instruction set", "Injects the pillars as a system message on every request."]
};
var last = null;
var failures = 0;

function el(id){ return document.getElementById(id); }

function num(n){
  if (n >= 1000000) return (n / 1000000).toFixed(1).replace(/\.0$/, "") + "M";
  if (n >= 1000) return (n / 1000).toFixed(1).replace(/\.0$/, "") + "k";
  return String(n);
}

function secs(s){
  if (s < 60) return s + "s";
  if (s < 3600) return Math.floor(s / 60) + "m";
  return Math.floor(s / 3600) + "h " + Math.floor((s % 3600) / 60) + "m";
}

function toast(msg, bad){
  var t = el("toast");
  t.textContent = msg;
  t.className = "toast up" + (bad ? " bad" : "");
  clearTimeout(toast.timer);
  toast.timer = setTimeout(function(){ t.className = "toast"; }, 4200);
}

function api(path, body){
  var post = body !== undefined && body !== null;
  var opts = { method: post ? "POST" : "GET", headers: { "Content-Type": "application/json" } };
  if (post) opts.body = JSON.stringify(body);
  return fetch(path, opts).then(function(res){
    if (!res.ok && res.status >= 500) throw new Error("gateway returned " + res.status);
    return res.json();
  });
}

function setLive(ok){
  el("live-dot").className = "dot " + (ok ? "live" : "down");
  el("live-text").textContent = ok ? "gateway live" : "gateway unreachable";
  el("route").classList.toggle("paused", !ok);
}

function renderMetrics(s){
  var t = s.telemetry || {};
  el("m-req").textContent = num(t.requests || 0);
  el("m-saved").innerHTML = "<i>" + num(t.tokens_saved || 0) + "</i>";
  el("m-secrets").textContent = num(t.blocked_secrets || 0);
  el("m-fallback").textContent = num(t.fallbacks || 0);
  el("m-findings").textContent = num(t.findings || 0);
  el("m-up").textContent = secs(s.uptime || 0);
  el("ver").textContent = s.version;
  el("build").textContent = "gateway " + s.version;
  el("port-pill").textContent = ":" + s.port;
  el("base-url").textContent = s.base;
  el("mcp-url").textContent = s.mcp;
  el("local-key").textContent = s.local_key;
  var on = Object.keys(s.guardrails).filter(function(k){ return s.guardrails[k]; }).length;
  el("rail-count").textContent = on + " of 4 guardrails on";
  var ready = (s.providers || []).filter(function(p){ return p.ready; });
  var primary = ready.filter(function(p){ return p.name === s.provider; })[0] || ready[0];
  el("route-provider").textContent = primary ? primary.name : "no provider";
  el("route-model").textContent = primary ? primary.model : "add one below";
}

function toolCard(tool, s){
  var card = document.createElement("div");
  card.className = "card";
  var auto = tool.auto;
  card.innerHTML =
    '<h3>' + (LABELS[tool.name] || tool.name) +
    '<span class="tag ' + (auto ? "auto" : "") + '">' + (auto ? "auto" : "manual") + '</span></h3>' +
    '<p>' + (tool.detail || tool.copy ||
      "Copy the one-line setup into the tool's settings.") + '</p>';
  var row = document.createElement("div");
  row.className = "row";
  var act = document.createElement("button");
  act.className = "btn " + (auto ? "key" : "");
  act.textContent = auto ? "Configure" : "Copy setup line";
  act.addEventListener("click", function(){
    if (!auto){
      copy(tool.copy, "Setup line copied.");
      return;
    }
    act.disabled = true;
    act.textContent = "Writing";
    api("/api/configure/" + tool.name, {}).then(function(out){
      var wrote = (out.targets || []).filter(function(t){ return t.action !== "copy"; });
      toast(LABELS[tool.name] + ": " + wrote.map(function(t){
        return t.action + " " + t.target.split("/").slice(-2).join("/");
      }).join(", "), !out.ok);
      act.disabled = false;
      act.textContent = "Configure again";
    }).catch(function(err){
      toast(String(err), true);
      act.disabled = false;
      act.textContent = "Configure";
    });
  });
  row.appendChild(act);
  if (auto && tool.copy){
    var alt = document.createElement("button");
    alt.className = "btn ghost";
    alt.textContent = "Copy line";
    alt.addEventListener("click", function(){ copy(tool.copy, "Setup line copied."); });
    row.appendChild(alt);
  }
  card.appendChild(row);
  return card;
}

function renderTools(s){
  var host = el("tools");
  host.textContent = "";
  (s.tools || []).forEach(function(tool){ host.appendChild(toolCard(tool, s)); });
  el("tool-count").textContent = (s.tools || []).length + " tools supported";
}

function providerRow(p, s){
  var tr = document.createElement("tr");
  var where = p.keyed ? "key on file" : (p.env ? "set " + p.env : "local endpoint");
  tr.innerHTML =
    '<td><b>' + p.name + '</b>' + (p.free ? ' <span class="tag">free tier</span>' : '') +
      (p.name === s.provider ? ' <span class="tag auto">primary</span>' : '') + '</td>' +
    '<td class="mono">' + p.model + '</td>' +
    '<td><span class="state ' + (p.ready ? "on" : "off") + '">' +
      (p.ready ? "ready" : where) + '</span></td>';
  var cell = document.createElement("td");
  cell.style.textAlign = "right";
  var test = document.createElement("button");
  test.className = "btn ghost";
  test.textContent = "Test";
  test.addEventListener("click", function(){ runTest(p.name, test); });
  cell.appendChild(test);
  tr.appendChild(cell);
  return tr;
}

function renderProviders(s){
  var body = el("providers");
  body.textContent = "";
  (s.providers || []).forEach(function(p){ body.appendChild(providerRow(p, s)); });
  var sel = el("p-name");
  if (sel.options.length === (s.providers || []).length) return;
  sel.textContent = "";
  (s.providers || []).forEach(function(p){
    var o = document.createElement("option");
    o.value = p.name;
    o.textContent = p.name + (p.free ? " (free tier)" : "");
    sel.appendChild(o);
  });
}

function renderRails(s){
  var host = el("rails");
  host.textContent = "";
  Object.keys(RAILS).forEach(function(key){
    var meta = RAILS[key];
    var row = document.createElement("div");
    row.className = "sw";
    row.innerHTML = '<div><b>' + meta[0] + '</b><small>' + meta[1] + '</small></div>';
    var btn = document.createElement("button");
    btn.className = "toggle";
    btn.type = "button";
    btn.setAttribute("aria-pressed", s.guardrails[key] ? "true" : "false");
    btn.setAttribute("aria-label", meta[0]);
    btn.addEventListener("click", function(){
      var next = btn.getAttribute("aria-pressed") !== "true";
      btn.setAttribute("aria-pressed", next ? "true" : "false");
      var patch = {};
      patch[key] = next;
      api("/api/guardrails", patch).then(function(out){
        last.guardrails = out.guardrails;
        renderMetrics(last);
        toast(meta[0] + (next ? " on" : " off"));
      }).catch(function(err){ toast(String(err), true); });
    });
    row.appendChild(btn);
    host.appendChild(row);
  });
}

function copy(text, msg){
  function fallback(){
    var ta = document.createElement("textarea");
    ta.value = text;
    ta.setAttribute("readonly", "");
    ta.style.position = "fixed";
    ta.style.opacity = "0";
    document.body.appendChild(ta);
    ta.select();
    try { document.execCommand("copy"); toast(msg); }
    catch (err) { toast("Copy failed, select it by hand.", true); }
    document.body.removeChild(ta);
  }
  if (!navigator.clipboard || !navigator.clipboard.writeText){
    fallback();
    return;
  }
  navigator.clipboard.writeText(text).then(function(){ toast(msg); }, fallback);
}

function runTest(name, btn){
  var label = btn.textContent;
  btn.disabled = true;
  btn.textContent = "Testing";
  api("/api/provider/test", { name: name }).then(function(out){
    toast(out.ok ? name + " answered" : name + ": " + out.error, !out.ok);
  }).catch(function(err){
    toast(String(err), true);
  }).then(function(){
    btn.disabled = false;
    btn.textContent = label;
  });
}

function saveProvider(test){
  var body = {
    name: el("p-name").value,
    key: el("p-key").value,
    model: el("p-model").value,
    primary: true
  };
  if (body.name === "ollama") body.enabled = true;
  api("/api/provider", body).then(function(out){
    if (!out.ok){
      toast(out.error || "could not save", true);
      return;
    }
    el("p-key").value = "";
    toast(out.provider + " saved" + (out.ready ? " and ready" : ""));
    pull();
    if (test) runTest(out.provider, el("p-test"));
  }).catch(function(err){ toast(String(err), true); });
}

function paint(s){
  last = s;
  renderMetrics(s);
  renderTools(s);
  renderProviders(s);
  if (!el("rails").childElementCount) renderRails(s);
}

function pull(){
  return api("/api/state").then(function(s){
    failures = 0;
    setLive(true);
    paint(s);
  }).catch(function(){
    failures += 1;
    if (failures > 1) setLive(false);
  });
}

document.addEventListener("click", function(ev){
  var id = ev.target.getAttribute && ev.target.getAttribute("data-copy");
  if (id) copy(el(id).textContent, "Copied.");
});
el("refresh").addEventListener("click", function(){ pull().then(function(){ toast("Refreshed."); }); });
el("p-save").addEventListener("click", function(){ saveProvider(true); });
el("p-test").addEventListener("click", function(){ runTest(el("p-name").value, el("p-test")); });
el("rotate").addEventListener("click", function(){
  api("/api/key/rotate", {}).then(function(out){
    el("local-key").textContent = out.local_key;
    toast("New local key issued. Reconfigure any tool that stored the old one.");
  }).catch(function(err){ toast(String(err), true); });
});

pull();
setInterval(pull, POLL);
