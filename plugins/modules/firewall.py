#!/usr/bin/python
# -*- coding: utf-8 -*-
from __future__ import absolute_import, division, print_function
__metaclass__ = type

DOCUMENTATION = r'''
---
module: firewall
short_description: Manage the inbound firewall of a PIRS cloud server
version_added: "0.2.0"
description:
  - Sets the complete firewall of a cloud server on a PIRS host (policy, rules and ping). Only cloud servers have one
    (not "Traffic" VPS, dedicated servers or game containers).
  - The module replaces the whole rule list. It is idempotent, comparing the rules as the API stores them.
  - A set that closes SSH (port 22) for everyone, or for the address the request comes from, is refused by the API unless O(confirm_ssh_close=true).
extends_documentation_fragment:
  - pirs.cloud.pirs
options:
  server:
    description: Server id or name.
    type: str
    required: true
  state:
    description: V(present) applies O(policy) and O(rules). V(absent) puts the firewall back to V(open) with no rules and ping on.
    type: str
    choices: [present, absent]
    default: present
  policy:
    description: V(open) allows everything; V(allowlist) lets in only the rules (and ping when O(ping) is true). Required with V(present).
    type: str
    choices: [open, allowlist]
  ping:
    description: Answer ping (ICMP) under V(allowlist).
    type: bool
    default: true
  rules:
    description: Up to 40 rules.
    type: list
    elements: dict
    default: []
    suboptions:
      proto:
        description: Protocol.
        type: str
        choices: [tcp, udp, both]
        default: tcp
      ports:
        description: A port, a list, or a string such as V(22), V(80,443) or V(8000-8100) (up to 10 items).
        type: raw
        required: true
      sources:
        description: IPv4 addresses or networks allowed in (up to 10). Empty means from anywhere.
        type: list
        elements: str
        default: []
      note:
        description: Label, up to 40 characters.
        type: str
        default: ''
  confirm_ssh_close:
    description: Allow a set that closes SSH.
    type: bool
    default: false
author:
  - PIRS
'''

EXAMPLES = r'''
- name: Only SSH from the office, web from anywhere
  pirs.cloud.firewall:
    server: web-1
    policy: allowlist
    rules:
      - ports: 22
        sources: [203.0.113.0/24]
      - ports: "80,443"
        proto: both
        note: web

- name: Back to open
  pirs.cloud.firewall:
    server: web-1
    state: absent
'''

RETURN = r'''
firewall:
  description: The firewall after the call (policy, rules, ping, state).
  returned: always
  type: dict
'''

from ansible.module_utils.basic import AnsibleModule
from ansible_collections.pirs.cloud.plugins.module_utils.pirs import ARGUMENT_SPEC, PirsClient, PirsError, clean_rules


def pick(f):
    return {"policy": f.get("policy"), "ping": bool(f.get("ping")), "rules": f.get("rules") or []}


def main():
    spec = dict(ARGUMENT_SPEC)
    spec.update(
        server=dict(type="str", required=True), state=dict(type="str", default="present", choices=["present", "absent"]),
        policy=dict(type="str", choices=["open", "allowlist"]), ping=dict(type="bool", default=True),
        rules=dict(type="list", elements="dict", default=[], options=dict(
            proto=dict(type="str", default="tcp", choices=["tcp", "udp", "both"]), ports=dict(type="raw", required=True),
            sources=dict(type="list", elements="str", default=[]), note=dict(type="str", default=""))),
        confirm_ssh_close=dict(type="bool", default=False),
    )
    module = AnsibleModule(argument_spec=spec, supports_check_mode=True, required_if=[("state", "present", ["policy"])])
    p = module.params
    try:
        client = PirsClient(p["api_key"], p["api_url"])
        sid = p["server"]
        try:
            client.server(sid)
        except PirsError as e:
            if e.status != 404:
                raise
            hits = [s for s in client.servers() if s.get("name") == sid]
            if len(hits) != 1:
                module.fail_json(msg="no server %r" % sid if not hits else "%d servers are named %r; use the id" % (len(hits), sid))
            sid = hits[0]["id"]
        cur = client.firewall(sid)
        if not cur.get("available", True):
            module.fail_json(msg="this server has no firewall: only cloud servers on PIRS hosts have one (%s)" % cur.get("reason", ""))
        if p["state"] == "absent":
            want = {"policy": "open", "ping": True, "rules": []}
        else:
            want = {"policy": p["policy"], "ping": p["ping"], "rules": clean_rules(p["rules"])}
        have = pick(cur)
        if have == want:
            module.exit_json(changed=False, firewall=cur)
        if module.check_mode:
            module.exit_json(changed=True, firewall=dict(cur, **want))
        out = client.set_firewall(sid, want["policy"], want["rules"], want["ping"], p["confirm_ssh_close"] or p["state"] == "absent")
        module.exit_json(changed=True, firewall=out)
    except PirsError as e:
        module.fail_json(msg=str(e))


if __name__ == "__main__":
    main()
