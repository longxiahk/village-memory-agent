#!/usr/bin/env python3
"""Village Memory Agent — a personal agent that lives on a Fly.io Sprite.

Keeps a family's village stories: add a memory (who / when / what happened),
then ask questions and get answers grounded only in those memories, with the
source memory quoted back. Semantic reranking goes through the Pinecone
Sprites connector when available; the Pinecone key never enters the Sprite.
Without a connector it falls back to local keyword scoring, so the demo
always runs. No LLM API key is required.
"""
import json, os, re, urllib.request
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

DATA = Path(os.environ.get("MEMORY_FILE", Path(__file__).with_name("memories.json")))
GATEWAY = os.environ.get("PINECONE_GATEWAY_BASE", "").rstrip("/")  # set from `sprite-env connectors find pinecone`

SEED = [
    {"who": "Grandmother", "when": "1968", "text": "The old camphor tree by the village gate was where everyone gathered after harvest. Grandmother said the tree was already old when she was a child."},
    {"who": "Father", "when": "1985", "text": "Father walked six kilometres to the county town to buy his first bicycle, then rode it home in the rain, carrying it over the flooded bridge."},
    {"who": "Grandmother", "when": "1974", "text": "During the flood year, the whole village moved the grain store to the temple on the hill. Nobody lost a single sack."},
    {"who": "Mother", "when": "1992", "text": "Mother kept the family's seed rice in a clay jar under the bed, and would not let anyone cook from it, even in the lean spring months."},
]

def load():
    if DATA.exists():
        return json.loads(DATA.read_text())
    DATA.write_text(json.dumps(SEED, ensure_ascii=False, indent=2))
    return list(SEED)

def save(memories):
    DATA.write_text(json.dumps(memories, ensure_ascii=False, indent=2))

def tokens(s):
    return set(re.findall(r"[a-z0-9]+|[\u4e00-\u9fff]", s.lower()))

def local_rank(question, memories):
    q = tokens(question)
    scored = []
    for m in memories:
        score = len(q & tokens(m["who"] + " " + m["when"] + " " + m["text"]))
        scored.append((score, m))
    return [m for s, m in sorted(scored, key=lambda x: -x[0]) if s > 0][:3]

def pinecone_rerank(question, memories):
    """Rerank candidate memories via the Pinecone Sprites connector (key stays off-Sprite)."""
    if not GATEWAY or not memories:
        return None
    body = json.dumps({
        "model": "bge-reranker-v2-m3",
        "query": question,
        "documents": [f'{m["who"]} ({m["when"]}): {m["text"]}' for m in memories],
        "top_n": 3,
        "return_documents": False,
    }).encode()
    req = urllib.request.Request(GATEWAY + "/rerank", data=body,
                                 headers={"Content-Type": "application/json"})  # no Authorization: gateway adds it
    with urllib.request.urlopen(req, timeout=20) as r:
        result = json.loads(r.read())
    return [memories[item["index"]] for item in result.get("data", [])]

def ask(question, memories):
    candidates = local_rank(question, memories) or memories[:3]
    via = "local keyword match"
    try:
        ranked = pinecone_rerank(question, candidates)
        if ranked:
            candidates, via = ranked, "Pinecone connector rerank (key off-Sprite)"
    except Exception:
        pass  # connector not attached yet; local ranking still answers
    if not candidates:
        return {"answer": "I don't have a memory about that yet. Add one and I'll keep it safe.",
                "sources": [], "via": via}
    top = candidates[0]
    return {"answer": f'{top["who"]} told it this way ({top["when"]}): {top["text"]}',
            "sources": candidates, "via": via}

PAGE = """<!doctype html><meta charset=utf-8><title>Village Memory Agent</title>
<style>body{font-family:system-ui;max-width:640px;margin:40px auto;padding:0 16px;line-height:1.6}
input,textarea{width:100%;padding:8px;margin:4px 0}button{padding:8px 18px}.card{border:1px solid #ddd;border-radius:10px;padding:12px;margin:10px 0}</style>
<h1>🏮 Village Memory Agent</h1>
<p>A personal agent living on a Fly.io Sprite, keeping a family's village stories alive.
Ask it something, or give it a new memory to keep.</p>
<input id=q placeholder="Ask: what happened in the flood year?">
<button onclick="ask()">Ask</button><div id=out></div>
<h3>Add a memory</h3>
<input id=who placeholder="Who told it?"><input id=when placeholder="When? (year)">
<textarea id=text placeholder="What happened?"></textarea>
<button onclick="add()">Keep this memory</button><div id=list></div>
<script>
async function ask(){const r=await fetch('/api/ask',{method:'POST',headers:{'Content-Type':'application/json'},
body:JSON.stringify({question:q.value})});const d=await r.json();
out.innerHTML='<div class=card>'+d.answer+'<br><small>via '+d.via+'</small></div>'}
async function add(){await fetch('/api/memories',{method:'POST',headers:{'Content-Type':'application/json'},
body:JSON.stringify({who:who.value,when:when.value,text:text.value})});load()}
async function load(){const d=await (await fetch('/api/memories')).json();
list.innerHTML=d.map(m=>'<div class=card><b>'+m.who+'</b> · '+m.when+'<br>'+m.text+'</div>').join('')}
load()
</script>"""

class Handler(BaseHTTPRequestHandler):
    def _json(self, obj, code=200):
        body = json.dumps(obj, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.end_headers(); self.wfile.write(body)

    def do_GET(self):
        if self.path == "/":
            body = PAGE.encode()
            self.send_response(200); self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers(); self.wfile.write(body)
        elif self.path == "/api/memories":
            self._json(load())
        elif self.path == "/connected":
            self._json({"pinecone_connector_gateway_configured": bool(GATEWAY),
                        "raw_api_keys_in_environment": [k for k in os.environ if "KEY" in k or "TOKEN" in k]})
        else:
            self._json({"error": "not found"}, 404)

    def do_POST(self):
        payload = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
        if self.path == "/api/ask":
            self._json(ask(payload.get("question", ""), load()))
        elif self.path == "/api/memories":
            memories = load()
            memories.append({"who": payload.get("who", "Someone"), "when": payload.get("when", ""),
                             "text": payload.get("text", "")})
            save(memories); self._json({"ok": True, "count": len(memories)})
        else:
            self._json({"error": "not found"}, 404)

    def log_message(self, *args):
        pass

if __name__ == "__main__":
    port = int(os.environ.get("PORT", "8080"))
    print(f"Village Memory Agent on :{port} (connector: {'on' if GATEWAY else 'local fallback'})")
    HTTPServer(("0.0.0.0", port), Handler).serve_forever()
