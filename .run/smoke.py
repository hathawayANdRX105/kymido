import json, sys, time, urllib.request
H = {"content-type": "application/json", "authorization": "Bearer local-dev"}
def post(path, body, timeout=20):
    req = urllib.request.Request("http://127.0.0.1:3000"+path, data=json.dumps(body).encode(), method="POST", headers=H)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.load(r)
def run(model, cwd):
    s = post("/api/harness/session", {"cwd": cwd})
    sid = s["session_id"]
    body = {"session_id": sid, "text": "Reply with exactly: OK", "model": model, "thinking": "off", "context_window": 131072}
    req = urllib.request.Request("http://127.0.0.1:3000/api/harness/prompt", data=json.dumps(body).encode(), method="POST", headers=H)
    done, err, finals, calls = None, None, [], []
    t0 = time.time()
    try:
        with urllib.request.urlopen(req, timeout=180) as r:
            for raw in r:
                line = raw.decode("utf-8", "replace").strip()
                if not line: continue
                try: e = json.loads(line)
                except ValueError: continue
                if e.get("type") == "done": done = e.get("stop_reason")
                elif e.get("type") == "error": err = e.get("message")
                elif e.get("type") == "final": finals.append(e.get("text"))
                elif e.get("type") == "tool_start": calls.append(e.get("name"))
    except urllib.error.HTTPError as e:
        err = f"http {e.code}: {e.read().decode()[:300]}"
    print(f"[{model}] sid={sid} done={done} {time.time()-t0:.1f}s calls={calls} final={str(finals)[:160]} err={err}", flush=True)
if __name__ == "__main__":
    cwd = sys.argv[1]
    for m in sys.argv[2:]:
        run(m, cwd)
