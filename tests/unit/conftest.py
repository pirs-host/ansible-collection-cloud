import json
import os
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

# make `ansible_collections.pirs.cloud` importable from a checkout: .../ansible_collections/pirs/cloud
ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "..", "..", ".."))
sys.path.insert(0, ROOT)
COLLECTIONS = ROOT

TOKEN = "pirs_unittesttokenunittesttokenunittest"


class Mock:
    def __init__(self):
        self.servers, self.keys, self.log, self.idem = {}, [], [], {}
        self.balance, self.ready_after, self.n, self.reads, self.next_key = 100000, 1, 0, {}, 1
        self.has_keys = True
        self.projects, self.next_project, self.firewalls, self.ssh_closed, self.ghost = [], 1, {}, False, False


def make_handler(m):
    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def send(self, status, obj):
            body = json.dumps(obj).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def handle_any(self, method):
            n = int(self.headers.get("Content-Length") or 0)
            body = json.loads(self.rfile.read(n) or b"{}") if n else {}
            p = self.path.split("?")[0].replace("/api/v1", "", 1)
            m.log.append((method, p, body, self.headers.get("Idempotency-Key")))
            if self.headers.get("Authorization") != "Bearer " + TOKEN:
                return self.send(401, {"error": "auth"})
            if method == "GET" and p == "/plans":
                return self.send(200, {"currency": "USD", "units": "cents", "systems": {"debian": "Debian"},
                                       "plans": [{"id": "start", "line": "regular",
                                                  "regions": {"de": {"price_month": 690, "in_stock": True},
                                                              "fr": {"price_month": 590, "in_stock": False}}}]})
            if method == "GET" and p == "/servers":
                return self.send(200, {"servers": list(m.servers.values())})
            if method == "POST" and p == "/servers":
                k = self.headers.get("Idempotency-Key")
                if k in m.idem:
                    return self.send(200, m.idem[k])
                if m.balance < 690:
                    return self.send(400, {"error": "not_enough_balance"})
                m.balance -= 690
                m.n += 1
                sid = "srv%04d" % m.n
                s = {"id": sid, "name": body.get("name") or "server-%d" % m.n, "plan": body["plan"], "os": body.get("os", "ubuntu"),
                     "region": body.get("region", "de"), "ip": "203.0.113.%d" % (9 + m.n), "status": "create", "auto_renew": True,
                     "project": None, "tags": [t.lower().replace(" ", "-") for t in body.get("tags", [])]}
                if body.get("project_id"):
                    pr = next((x for x in m.projects if x["id"] == body["project_id"]), None)
                    if not pr:
                        return self.send(404, {"error": "bad_project"})
                    s["project"] = {"id": pr["id"], "name": pr["name"], "color": pr["color"]}
                m.servers[sid] = s
                if k:
                    m.idem[k] = dict(s)
                return self.send(200, s)
            if p == "/projects" and method == "GET":
                return self.send(200, {"projects": m.projects, "colors": ["blue", "teal"]})
            if p == "/projects" and method == "POST":
                if any(x["name"].lower() == body["name"].lower() for x in m.projects):
                    return self.send(409, {"error": "project_exists"})
                pr = {"id": m.next_project, "name": body["name"], "color": body.get("color") or None, "created": "now", "servers": 0}
                m.next_project += 1
                m.projects.append(pr)
                return self.send(200, pr)
            if p.startswith("/projects/"):
                pr = next((x for x in m.projects if str(x["id"]) == p.split("/")[2]), None)
                if not pr:
                    return self.send(404, {"error": "not_found"})
                if method == "PATCH":
                    if "name" in body:
                        pr["name"] = body["name"]
                    if "color" in body:
                        pr["color"] = body["color"] or None
                    return self.send(200, pr)
                m.projects.remove(pr)
                for sv in m.servers.values():
                    if sv.get("project") and sv["project"]["id"] == pr["id"]:
                        sv["project"] = None
                return self.send(200, {"ok": True})
            if p.endswith("/firewall"):
                sid = p.split("/")[2]
                if sid not in m.servers:
                    return self.send(404, {"error": "not_found"})
                if method == "PUT":
                    if m.ssh_closed and not body.get("confirm"):
                        return self.send(409, {"error": "ssh_closed"})
                    m.firewalls[sid] = {"policy": body["policy"], "rules": body["rules"], "ping": body["ping"]}
                fw = m.firewalls.get(sid, {"policy": "open", "rules": [], "ping": True})
                return self.send(200, dict(fw, available=True, state="applied"))
            if p.startswith("/servers/"):
                parts = p.split("/")
                sid = parts[2]
                s = m.servers.get(sid)
                if not s:
                    return self.send(404, {"error": "not_found"})
                if len(parts) == 4 and parts[3] == "actions":
                    s["status"] = {"power_off": "stopping", "power_on": "starting", "reboot": "reboot"}[body["action"]]
                    m.reads[sid] = 0
                    s["_to"] = {"stopping": "off"}.get(s["status"], "run")
                    return self.send(200, s)
                if method == "GET":
                    m.reads[sid] = m.reads.get(sid, 0) + 1
                    if s["status"] in ("create", "stopping", "starting", "reboot") and m.reads[sid] > m.ready_after:
                        s["status"] = s.pop("_to", "run")
                    return self.send(200, s)
                if method == "PATCH":
                    s.update({k: v for k, v in body.items() if k in ("name", "auto_renew")})
                    if "project_id" in body:
                        pr = next((x for x in m.projects if x["id"] == body["project_id"]), None)
                        s["project"] = {"id": pr["id"], "name": pr["name"], "color": pr["color"]} if pr else None
                    if "tags" in body:
                        s["tags"] = [t.lower().replace(" ", "-") for t in body["tags"]]
                    return self.send(200, s)
                if method == "DELETE":
                    if m.ghost:
                        m.ghost = False
                        return self.send(200, {"ok": True})
                    del m.servers[sid]
                    return self.send(200, {"ok": True})
            if p == "/ssh-keys" or p.startswith("/ssh-keys/"):
                if not m.has_keys:
                    return self.send(404, {})
                if method == "GET":
                    return self.send(200, m.keys)
                if method == "POST":
                    from ansible_collections.pirs.cloud.plugins.module_utils.pirs import ssh_fingerprint
                    k = {"id": m.next_key, "name": body["name"], "fingerprint": ssh_fingerprint(body["public_key"]), "created": "now"}
                    m.next_key += 1
                    m.keys.append(k)
                    return self.send(200, k)
                if method == "DELETE":
                    m.keys[:] = [k for k in m.keys if str(k["id"]) != p.split("/")[2]]
                    return self.send(200, {"ok": True})
            return self.send(404, {"error": "not_found"})

        do_GET = lambda self: self.handle_any("GET")
        do_POST = lambda self: self.handle_any("POST")
        do_PATCH = lambda self: self.handle_any("PATCH")
        do_PUT = lambda self: self.handle_any("PUT")
        do_DELETE = lambda self: self.handle_any("DELETE")
    return H


@pytest.fixture
def mock():
    m = Mock()
    srv = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(m))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    m.url = "http://127.0.0.1:%d/api/v1" % srv.server_address[1]
    yield m
    srv.shutdown()
