# -*- coding: utf-8 -*-
# Small client of the PIRS public API v1 for the pirs.cloud collection. Standard library and Ansible only.
from __future__ import absolute_import, division, print_function
__metaclass__ = type

import json
import os
import time

from ansible.module_utils.basic import env_fallback
from ansible.module_utils.common.text.converters import to_text
from ansible.module_utils.urls import open_url
from ansible.module_utils.six.moves.urllib.error import HTTPError, URLError
from ansible.module_utils.six.moves.urllib.parse import quote

DEFAULT_URL = "https://pirs.host/api/v1"

MESSAGES = {
    "auth": "the API key was not accepted (wrong, revoked, or the account is blocked); create a new key in the PIRS panel, API, Keys",
    "read_only": "this API key is read-only; use a key with full access to create, change or delete resources",
    "forbidden_role": "the team member who created this key may not do this; use a key of the account owner or a wider role",
    "too_many": "rate limit reached (30 changes or 240 reads per minute per key); retry later",
    "not_found": "not found",
    "bad_plan": "unknown plan or plan not available for this order",
    "bad_order": "the order was refused: check plan, months, os and region against GET /plans",
    "sold_out": "sold out: no capacity or no free IP address for this plan and region right now; try another region or later",
    "no_free_ip": "no free IP address on the hosts of this region right now",
    "not_enough_balance": "not enough money on the PIRS balance; top it up in the panel (the API pays from the balance only)",
    "busy": "the server is busy with another operation; retry in a minute",
    "suspended": "the server is suspended (for example after an abuse complaint); contact PIRS support",
    "idempotency_conflict": "the same Idempotency-Key was already used with a different order",
    "bad_key": "the SSH public key is not valid (one line: type, key, optional comment)",
    "key_exists": "an SSH key with the same fingerprint already exists",
    "too_many_keys": "limit reached: at most 20 SSH keys per account",
    "ssh_closed": "the firewall would close SSH (port 22) for everyone or for the address of this request; set confirm_ssh_close: true if that is intended",
    "firewall_unavailable": "this server has no firewall: only cloud servers on PIRS hosts have one",
    "bad_project": "unknown project id",
    "bad_project_name": "the project name is empty or not valid (1 to 40 printable characters)",
    "bad_color": "unknown project colour",
    "project_exists": "a project with this name already exists (names are compared without case)",
    "too_many_projects": "limit reached: at most 50 projects per account",
    "bad_tag": "a tag is not valid (letters, digits, _ . : / - only)",
    "too_many_tags": "at most 10 tags per server",
    "bad_ports": "ports must look like 22, 80,443 or 8000-8100 (up to 10 items, 1 to 65535)",
    "bad_source": "a source must be an IPv4 address or network such as 203.0.113.0/24",
    "ipv4_only": "firewall sources must be IPv4",
    "bad_rule": "a firewall rule is not valid",
    "bad_proto": "the protocol must be tcp, udp or both",
    "bad_policy": "the firewall policy must be open or allowlist",
    "too_many_rules": "at most 40 firewall rules per server",
}

ARGUMENT_SPEC = dict(
    api_key=dict(type="str", no_log=True, fallback=(env_fallback, ["PIRS_API_KEY"])),
    api_url=dict(type="str", default=DEFAULT_URL, fallback=(env_fallback, ["PIRS_ENDPOINT"])),
)


class PirsError(Exception):
    def __init__(self, message, status=None, code=None):
        Exception.__init__(self, message)
        self.status, self.code = status, code


def checked_items(response, field):
    items = response.get(field) if isinstance(response, dict) else None
    if not isinstance(items, list):
        raise PirsError("PIRS API returned no %s array" % field)
    seen = set()
    for item in items:
        sid = item.get("id") if isinstance(item, dict) else None
        if not isinstance(sid, str) or not sid or sid in seen:
            raise PirsError("PIRS API returned a missing or repeated ID in %s" % field)
        seen.add(sid)
    return items


class PirsClient(object):
    def __init__(self, api_key, api_url=None, retries=3, retry_wait=1.0, timeout=60, user_agent="ansible-pirs.cloud/0.3.0"):
        if not api_key:
            raise PirsError("PIRS API key is missing: set the PIRS_API_KEY environment variable (or the api_key option)")
        if not api_key.startswith("pirs_"):
            raise PirsError('A PIRS API key starts with "pirs_"; check that you did not pass something else')
        self.key = api_key
        self.url = (api_url or DEFAULT_URL).rstrip("/")
        self.retries, self.retry_wait, self.timeout, self.ua = retries, retry_wait, timeout, user_agent

    def request(self, method, path, body=None, idem_key=None):
        data = json.dumps(body) if body is not None else None
        headers = {"Authorization": "Bearer " + self.key, "Accept": "application/json", "User-Agent": self.ua}
        if data is not None:
            headers["Content-Type"] = "application/json"
        if idem_key:
            headers["Idempotency-Key"] = idem_key
        retryable = method in ("GET", "PUT") or bool(idem_key)
        attempt = 0
        while True:
            last = None
            try:
                # use_proxy / validate_certs stay at the Ansible defaults
                resp = open_url(self.url + path, method=method, data=data, headers=headers, timeout=self.timeout)
                raw = resp.read()
                return json.loads(to_text(raw)) if raw else {}
            except ValueError:
                raise PirsError("PIRS API returned invalid JSON for %s %s" % (method, path))
            except HTTPError as e:
                raw = to_text(e.read() or b"")
                try:
                    code = json.loads(raw).get("error", "")
                except (ValueError, AttributeError):
                    code = ""
                msg = MESSAGES.get(code, "the API returned an error")
                if e.code == 404 and not code and "/ssh-keys" in path:
                    msg = "the PIRS API does not offer SSH key endpoints on this server yet; add the key in the panel"
                last = PirsError("PIRS API: %s (%s %s: HTTP %s, error code %r)" % (msg, method, path, e.code, code), e.code, code)
                if e.code != 429 and e.code < 500:
                    raise last
            except (URLError, OSError) as e:
                # the request (and so the key) is never part of the message
                last = PirsError("PIRS API: cannot reach %s %s: %s" % (method, path, getattr(e, "reason", e)))
            if not retryable or attempt >= self.retries:
                raise last
            time.sleep(self.retry_wait * (2 ** attempt))
            attempt += 1

    # servers
    def servers(self):
        return checked_items(self.request("GET", "/servers"), "servers")

    def server(self, sid):
        return self.request("GET", "/servers/" + quote(sid, safe=""))

    def create_server(self, order, idem_key):
        s = self.request("POST", "/servers", order, idem_key=idem_key)
        if not s.get("id"):
            raise PirsError("PIRS API: the order was not completed (no server id in the answer); check the balance in the panel")
        return s

    def patch_server(self, sid, **fields):
        return self.request("PATCH", "/servers/" + quote(sid, safe=""), fields)

    def action(self, sid, action):
        return self.request("POST", "/servers/%s/actions" % quote(sid, safe=""), {"action": action})

    def delete_server(self, sid):
        return self.request("DELETE", "/servers/" + quote(sid, safe=""))

    # projects, tags, firewall
    def projects(self):
        return self.request("GET", "/projects").get("projects", [])

    def create_project(self, name, color=None):
        body = {"name": name}
        if color:
            body["color"] = color
        return self.request("POST", "/projects", body)

    def patch_project(self, pid, **fields):
        return self.request("PATCH", "/projects/%d" % int(pid), fields)

    def delete_project(self, pid):
        return self.request("DELETE", "/projects/%d" % int(pid))

    def firewall(self, sid):
        return self.request("GET", "/servers/%s/firewall" % quote(sid, safe=""))

    def set_firewall(self, sid, policy, rules, ping, confirm):
        return self.request("PUT", "/servers/%s/firewall" % quote(sid, safe=""),
                            {"policy": policy, "rules": rules, "ping": ping, "confirm": confirm})

    # ssh keys
    def ssh_keys(self):
        r = self.request("GET", "/ssh-keys")
        return r.get("keys", []) if isinstance(r, dict) else r

    def add_ssh_key(self, name, public_key):
        return self.request("POST", "/ssh-keys", {"name": name, "public_key": public_key})

    def delete_ssh_key(self, kid):
        return self.request("DELETE", "/ssh-keys/%s" % int(kid))


BUSY = ("create", "install", "reboot", "starting", "stopping", "resize", "restore")


def wait_status(client, sid, want, timeout, interval=5.0, sleep=time.sleep, clock=time.time):
    """Poll until the server reaches `want`. Raises PirsError on a failed state or the timeout; returns the server."""
    end = clock() + timeout
    last = None
    while True:
        try:
            last = client.server(sid)
        except PirsError as e:
            if e.status is not None and e.status < 500 and e.status != 429:
                raise
        if last is not None:
            st = last.get("status")
            if st == want:
                return last
            if st == "suspended":
                raise PirsError("the server was suspended (%s); contact PIRS support" % (last.get("suspend_reason") or "no reason given"))
            if st not in BUSY:
                raise PirsError("the server status is %r instead of %r: provisioning most likely failed, see the panel" % (st, want))
        if clock() >= end:
            raise PirsError("timed out waiting for status %r (last status %r); raise wait_timeout or check the panel" % (want, last and last.get("status")))
        sleep(interval)


def ssh_fingerprint(public_key):
    import base64
    import hashlib
    parts = public_key.strip().split()
    if len(parts) < 2:
        raise ValueError("not an ssh public key")
    blob = base64.b64decode(parts[1])
    return "SHA256:" + base64.b64encode(hashlib.sha256(blob).digest()).decode().rstrip("=")


def clean_tag(tag):
    """A tag as the API keeps it: lower case, spaces become dashes, edge punctuation dropped, 32 characters."""
    import re
    t = "-".join(str(tag or "").strip().lower().split())
    t = t.strip(".:/-_")[:32].strip(".:/-_")
    if not t or not re.match(r"^[\w.:/-]+$", t, re.UNICODE):
        raise PirsError("tag %r is not valid: use letters, digits and _ . : / -" % tag)
    return t


def clean_tags(tags):
    out = []
    for x in tags or []:
        t = clean_tag(x)
        if t not in out:
            out.append(t)
    if len(out) > 10:
        raise PirsError("at most 10 tags per server")
    return out


def clean_ports(raw):
    """22, "80, 443", "8000-8100", a list: kept as the API keeps it, "80,443,8000-8100"."""
    import re
    if isinstance(raw, (list, tuple)):
        raw = ",".join(str(x) for x in raw)
    items = [x.strip() for x in str(raw if raw is not None else "").replace(";", ",").split(",") if x.strip()]
    if not items or len(items) > 10:
        raise PirsError("ports must be 1 to 10 ports or ranges such as 22, 80,443 or 8000-8100")
    out = []
    for x in items:
        m = re.match(r"^(\d{1,5})(?:\s*[-:]\s*(\d{1,5}))?$", x)
        if not m:
            raise PirsError("%r is not a port or a range like 8000-8100" % x)
        lo, hi = int(m.group(1)), int(m.group(2) or m.group(1))
        if not 1 <= lo <= hi <= 65535:
            raise PirsError("%r is out of range 1-65535" % x)
        v = str(lo) if lo == hi else "%d-%d" % (lo, hi)
        if v not in out:
            out.append(v)
    return ",".join(out)


def clean_sources(raw):
    """IPv4 addresses and networks; empty means from anywhere. 203.0.113.5/24 is kept as 203.0.113.0/24."""
    import ipaddress
    if raw is None:
        return []
    if not isinstance(raw, (list, tuple)):
        raw = str(raw).replace(";", ",").replace(" ", ",").split(",")
    out = []
    for x in raw:
        x = str(x or "").strip()
        if x.lower() in ("", "any", "*", "0.0.0.0/0"):
            if x:
                return []
            continue
        try:
            net = ipaddress.ip_network(x, strict=False)
        except ValueError:
            raise PirsError("%r is not an IPv4 address or network" % x)
        if net.version != 4:
            raise PirsError("firewall sources must be IPv4: %r" % x)
        if net.prefixlen == 0:
            return []
        v = str(net.network_address) if net.prefixlen == 32 else str(net)
        if v not in out:
            out.append(v)
    if len(out) > 10:
        raise PirsError("at most 10 sources per rule")
    return out


def clean_rules(rules):
    """The rules as the API stores them (same cleaning, same merging of identical proto, ports and sources)."""
    out = []
    for r in rules or []:
        proto = str(r.get("proto") or "tcp").strip().lower()
        if proto in ("tcp+udp", "tcp/udp", "any"):
            proto = "both"
        if proto not in ("tcp", "udp", "both"):
            raise PirsError("proto must be tcp, udp or both, not %r" % proto)
        note = " ".join(str(r.get("note") or "").split())[:40]
        c = {"proto": proto, "ports": clean_ports(r.get("ports")), "sources": clean_sources(r.get("sources")), "note": note}
        if not any(x["proto"] == c["proto"] and x["ports"] == c["ports"] and x["sources"] == c["sources"] for x in out):
            out.append(c)
    if len(out) > 40:
        raise PirsError("at most 40 firewall rules per server")
    return out


def find_project(client, ref):
    """A project by id (digits) or by name (without case); None if there is none."""
    ref = str(ref).strip()
    rows = client.projects()
    if ref.isdigit():
        hit = [p for p in rows if p["id"] == int(ref)]
        if hit:
            return hit[0]
    hit = [p for p in rows if p["name"].casefold() == ref.casefold()]
    return hit[0] if hit else None


def delete_and_verify(client, sid, timeout, interval=2.0, sleep=time.sleep, clock=time.time):
    """Delete a server and make sure it is gone: the API answers ok to a delete of a server still being created and then
    the creation finishes and the server is back, so it waits out `create` first and reads the id again afterwards."""
    end = clock() + timeout
    for _ in range(5):
        while True:
            try:
                s = client.server(sid)
            except PirsError as e:
                if e.status == 404:
                    return
                raise
            if s.get("status") != "create":
                break
            if clock() >= end:
                raise PirsError("timed out waiting for server %s to finish creating before it can be deleted" % sid)
            sleep(interval)
        try:
            client.delete_server(sid)
        except PirsError as e:
            if e.status != 404:
                raise
        sleep(interval)
        try:
            client.server(sid)
        except PirsError as e:
            if e.status == 404:
                return
            raise
    raise PirsError("server %s is still there after several delete requests; check the panel" % sid)
