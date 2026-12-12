"""Local review UI: approve / reject / correct rules per rule, feature or module.

Binds to 127.0.0.1 only, checks the Host header (DNS-rebinding) and requires a custom
header on writes (CSRF). Writes go straight to .specguard/spec.json so approvals are
committed and reviewed like code.
"""
from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from . import gitutil, spec as specmod

PAGE = r"""<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><title>SpecGuard review</title>
<meta name="viewport" content="width=device-width,initial-scale=1">
<style>
:root{--bg:#f7f7f5;--card:#fff;--ink:#1d1d1b;--mute:#6b6b66;--line:#e4e4df;--ok:#1f7a4d;--warn:#b25e09;--bad:#b42318;--acc:#2f5bd3}
*{box-sizing:border-box}body{margin:0;font:14px/1.45 system-ui,-apple-system,Segoe UI,sans-serif;background:var(--bg);color:var(--ink)}
header{position:sticky;top:0;background:var(--card);border-bottom:1px solid var(--line);padding:12px 20px;display:flex;gap:12px;align-items:center;flex-wrap:wrap;z-index:2}
h1{font-size:16px;margin:0 12px 0 0}input,select,button{font:inherit}input,select{padding:6px 8px;border:1px solid var(--line);border-radius:6px;background:#fff}
button{padding:5px 10px;border-radius:6px;border:1px solid var(--line);background:#fff;cursor:pointer}button:hover{border-color:var(--ink)}
button.ok{color:var(--ok)}button.bad{color:var(--bad)}main{max-width:1100px;margin:0 auto;padding:16px 20px 60px}
.feat{background:var(--card);border:1px solid var(--line);border-radius:10px;margin:14px 0;overflow:hidden}
.fh{display:flex;justify-content:space-between;align-items:center;padding:10px 14px;border-bottom:1px solid var(--line);gap:8px;flex-wrap:wrap}
.fh h2{font-size:15px;margin:0}.bar{height:6px;background:var(--line);border-radius:3px;width:120px;overflow:hidden;display:inline-block;vertical-align:middle}
.bar i{display:block;height:100%;background:var(--ok)}.rule{display:grid;grid-template-columns:110px 1fr auto;gap:10px;padding:10px 14px;border-top:1px solid var(--line)}
.rule:first-of-type{border-top:0}.st{font-size:12px;font-weight:600;padding:2px 8px;border-radius:10px;display:inline-block}
.approved{background:#e3f4ea;color:var(--ok)}.proposed{background:#eef1fb;color:var(--acc)}.needs_review,.missing{background:#fdf0e1;color:var(--warn)}.rejected{background:#f3f3f1;color:var(--mute)}
.exp{font-weight:500}.obs{color:var(--mute);font-size:12.5px}code,pre{font:12px/1.4 ui-monospace,Menlo,monospace}pre{background:#f3f3f1;padding:8px;border-radius:6px;white-space:pre-wrap;margin:6px 0 0;max-height:160px;overflow:auto}
.acts{display:flex;gap:6px;align-items:flex-start}.meta{font-size:12px;color:var(--mute)}.stats{color:var(--mute)}
details summary{cursor:pointer;color:var(--mute);font-size:12px}
</style></head><body>
<header><h1>SpecGuard · Expected Outcome Spec</h1>
<input id="q" placeholder="Search rules, files, symbols" size="30">
<select id="fs"><option value="">All statuses</option><option>proposed</option><option>approved</option><option>needs_review</option><option>missing</option><option>rejected</option></select>
<label class="meta">Reviewer <input id="who" size="14"></label><span class="stats" id="stats"></span></header>
<main id="m">Loading…</main>
<script>
let data={rules:{}};const $=s=>document.querySelector(s);
const esc=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
async function load(){const r=await fetch('/api/spec');data=await r.json();if(!$('#who').value)$('#who').value=data.reviewer||'';render()}
async function act(body){if(!$('#who').value.trim()){alert('Enter your name as reviewer first');return}
body.reviewer=$('#who').value.trim();const r=await fetch('/api/action',{method:'POST',headers:{'Content-Type':'application/json','X-SpecGuard':'1'},body:JSON.stringify(body)});
if(!r.ok){alert(await r.text());return}await load()}
function render(){const q=$('#q').value.toLowerCase(),fs=$('#fs').value;const g={};
for(const[id,r]of Object.entries(data.rules)){if(fs&&r.status!==fs)continue;
const hay=(id+' '+r.observed+' '+(r.expected||'')+' '+r.file+' '+r.symbol+' '+r.feature).toLowerCase();if(q&&!hay.includes(q))continue;(g[r.feature]??=[]).push([id,r])}
const s=data.stats;$('#stats').textContent=`${s.total} rules · ${s.by_status.approved||0} approved · ${s.by_status.proposed||0} to review · ${(s.by_status.needs_review||0)+(s.by_status.missing||0)} drifted · ${s.review_progress}% reviewed`;
const out=[];for(const f of Object.keys(g).sort()){const rs=g[f].sort((a,b)=>(a[1].file+a[1].line).localeCompare(b[1].file+b[1].line,undefined,{numeric:true}));
const fsx=s.by_feature[f]||{total:1,approved:0};const pct=Math.round(100*fsx.approved/fsx.total);
out.push(`<section class="feat"><div class="fh"><h2>${esc(f)} <span class="meta">${rs.length} rules</span></h2><div><span class="bar"><i style="width:${pct}%"></i></span> <span class="meta">${pct}% approved</span>
<button class="ok" onclick='act({action:"approve",feature:${JSON.stringify(f)},status:"proposed"})'>Approve all proposed</button></div></div>`);
for(const[id,r]of rs){const exp=r.expected||r.description||r.observed;
out.push(`<div class="rule"><div><span class="st ${r.status}">${r.status.replace('_',' ')}</span><div class="meta">${esc(r.kind)}</div><div class="meta"><code>${id}</code></div></div>
<div><div class="exp">${esc(exp)}${r.known_bug?' <b style="color:var(--bad)">(known bug)</b>':''}</div>
${r.expected&&r.expected!==r.observed?`<div class="obs">Code now: ${esc(r.observed)}</div>`:''}
<div class="meta"><code>${esc(r.file)}:${r.line}</code> · ${esc(r.symbol)}${r.approved_by?` · approved by ${esc(r.approved_by)}`:''}</div>
<details><summary>evidence</summary><pre>${esc(r.code)}</pre></details></div>
<div class="acts"><button class="ok" onclick='act({action:"approve",ids:[${JSON.stringify(id)}]})'>Approve</button>
<button onclick='edit(${JSON.stringify(id)})'>Correct…</button><button class="bad" onclick='act({action:"reject",ids:[${JSON.stringify(id)}]})'>Reject</button></div></div>`)}
out.push('</section>')}$('#m').innerHTML=out.join('')||'<p>No rules match.</p>'}
function edit(id){const r=data.rules[id];const t=prompt('What SHOULD happen? (approved wording)',r.expected||r.description||r.observed);if(t===null)return;
const bug=confirm('Does the current code violate this expectation (known bug)?');act({action:'edit',ids:[id],expected:t,known_bug:bug})}
$('#q').oninput=render;$('#fs').onchange=render;load();
</script></body></html>"""


def make_handler(repo: str, default_reviewer: str):
    lock = threading.Lock()

    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def _host_ok(self) -> bool:
            host = (self.headers.get("Host") or "").split(":")[0]
            return host in ("127.0.0.1", "localhost")

        def _send(self, code: int, body, ctype="application/json"):
            raw = body.encode() if isinstance(body, str) else json.dumps(body).encode()
            self.send_response(code)
            self.send_header("Content-Type", ctype + "; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            self.wfile.write(raw)

        def do_GET(self):
            if not self._host_ok():
                return self._send(403, {"error": "bad host"})
            if self.path == "/":
                return self._send(200, PAGE, "text/html")
            if self.path == "/api/spec":
                sp = specmod.load(repo)
                return self._send(200, {"rules": sp["rules"], "stats": specmod.stats(sp), "reviewer": default_reviewer})
            return self._send(404, {"error": "not found"})

        def do_POST(self):
            if not self._host_ok() or self.headers.get("X-SpecGuard") != "1":
                return self._send(403, {"error": "forbidden"})
            if self.path != "/api/action":
                return self._send(404, {"error": "not found"})
            try:
                n = int(self.headers.get("Content-Length") or 0)
                if n > 1_000_000:
                    return self._send(413, {"error": "too large"})
                body = json.loads(self.rfile.read(n) or b"{}")
            except (ValueError, json.JSONDecodeError):
                return self._send(400, {"error": "bad json"})
            who = str(body.get("reviewer") or "").strip()
            if not who:
                return self._send(400, {"error": "reviewer required"})
            with lock:
                sp = specmod.load(repo)
                ids = body.get("ids") or specmod.select(sp, feature=body.get("feature"), file=body.get("file"),
                                                         status=body.get("status"))
                commit = gitutil.head_sha(repo) if gitutil.is_repo(repo) else ""
                a = body.get("action")
                if a == "approve":
                    done = specmod.approve(sp, ids, who, commit)
                elif a == "reject":
                    done = specmod.reject(sp, ids, who, body.get("note", ""))
                elif a == "edit" and len(ids) == 1 and str(body.get("expected") or "").strip():
                    done = ids if specmod.edit(sp, ids[0], who, str(body["expected"]).strip()[:1000],
                                               bool(body.get("known_bug")), commit) else []
                else:
                    return self._send(400, {"error": "unknown action"})
                specmod.save(repo, sp)
            return self._send(200, {"updated": done})

    return H


def serve(repo: str, port: int, reviewer: str) -> None:
    srv = ThreadingHTTPServer(("127.0.0.1", port), make_handler(repo, reviewer))
    print(f"SpecGuard review UI on http://127.0.0.1:{srv.server_address[1]}  (Ctrl+C to stop)")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
