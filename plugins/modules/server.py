#!/usr/bin/python
# -*- coding: utf-8 -*-
from __future__ import absolute_import, division, print_function
__metaclass__ = type

DOCUMENTATION = r'''
---
module: server
short_description: Create, change and delete PIRS servers
version_added: "0.1.0"
description:
  - Orders a PIRS server (paid from the account balance), waits until it runs, and changes or removes it.
  - The server is found by O(id), or else by O(name). The API does not keep names unique; if two servers share a name the module fails and asks for O(id).
  - Plan, region and system cannot be changed in place; if they differ from the existing server the module
    only warns. Delete the server and order a new one for that.
extends_documentation_fragment:
  - pirs.cloud.pirs
options:
  state:
    description:
      - V(present) orders the server if it does not exist.
      - V(running) is V(present) and powered on, V(stopped) is V(present) and powered off.
      - V(restarted) reboots (always reports a change).
      - V(absent) deletes it (the server is gone at once and is not refunded by the module).
    type: str
    choices: [present, running, stopped, restarted, absent]
    default: present
  id:
    description: Server id; takes precedence over O(name).
    type: str
  name:
    description:
      - Server name, 1 to 24 characters of letters, digits, C(-), C(_), C(.) (the API drops other characters).
      - Required unless O(id) is given. When ordering without a name the API picks C(server-N).
    type: str
  plan:
    description: Plan id such as V(start). Required to order. See GET /plans.
    type: str
  region:
    description: Country code such as V(de), V(pl), V(nl), V(fr).
    type: str
  os:
    description: Operating system key such as V(ubuntu) or V(debian).
    type: str
  months:
    description: Months paid at the order (the plan's terms, for example 1, 3, 12). Used only when ordering.
    type: int
    default: 1
  auto_renew:
    description: Renew from the balance when the paid period ends. Changed in place.
    type: bool
  project:
    description:
      - A project of the account, by id or by name (see M(pirs.cloud.project)). V(none) takes the server out of its project.
      - Changed in place. Leave it out to keep what the server has.
    type: str
  tags:
    description:
      - The complete list of tags (up to 10). Tags are stored lower case with dashes for spaces; the module compares them that way.
      - An empty list removes all tags. Leave it out to keep what the server has.
    type: list
    elements: str
  wait:
    description: Wait until the server is running after ordering or powering on.
    type: bool
    default: true
  wait_timeout:
    description: Seconds to wait.
    type: int
    default: 900
author:
  - PIRS
'''

EXAMPLES = r'''
- name: Web server in Germany
  pirs.cloud.server:
    name: web-1
    plan: start
    region: de
    os: debian
    auto_renew: true
  register: web

- name: Use its address
  ansible.builtin.debug:
    msg: "{{ web.server.ip }}"

- name: Into a project, with tags
  pirs.cloud.server:
    name: web-1
    project: Shop
    tags: [web, "env:prod"]

- name: Power off
  pirs.cloud.server:
    name: web-1
    state: stopped

- name: Delete
  pirs.cloud.server:
    name: web-1
    state: absent
'''

RETURN = r'''
server:
  description: The server as the API describes it (no password; log in with an SSH key). Empty after deletion.
  returned: always
  type: dict
  sample: {"id": "svfam676", "name": "web-1", "plan": "start", "region": "de", "os": "debian", "ip": "203.0.113.10", "status": "run", "auto_renew": true}
'''

import re
import uuid

from ansible.module_utils.basic import AnsibleModule
from ansible_collections.pirs.cloud.plugins.module_utils.pirs import ARGUMENT_SPEC, BUSY, PirsClient, PirsError, clean_tags, delete_and_verify, find_project, wait_status

NAME_RE = re.compile(r"^[A-Za-z0-9._-]{1,24}$")


def find(client, module):
    sid, name = module.params["id"], module.params["name"]
    if sid:
        try:
            return client.server(sid)
        except PirsError as e:
            if e.status == 404:
                return None
            raise
    matches = [s for s in client.servers() if s.get("name") == name and s.get("status") != "deleted"]
    if len(matches) > 1:
        module.fail_json(msg="%d servers are named %r (ids: %s); pass id to choose one" % (len(matches), name, ", ".join(s["id"] for s in matches)))
    return matches[0] if matches else None


def main():
    spec = dict(ARGUMENT_SPEC)
    spec.update(
        state=dict(type="str", default="present", choices=["present", "running", "stopped", "restarted", "absent"]),
        id=dict(type="str"), name=dict(type="str"), plan=dict(type="str"), region=dict(type="str"), os=dict(type="str"),
        months=dict(type="int", default=1), auto_renew=dict(type="bool"),
        project=dict(type="str"), tags=dict(type="list", elements="str"),
        wait=dict(type="bool", default=True), wait_timeout=dict(type="int", default=900),
    )
    module = AnsibleModule(argument_spec=spec, required_one_of=[["id", "name"]], supports_check_mode=True)
    p = module.params
    if p["name"] and not NAME_RE.match(p["name"]):
        module.fail_json(msg="name must be 1 to 24 characters of letters, digits, '-', '_' or '.' (the PIRS API removes anything else)")
    try:
        client = PirsClient(p["api_key"], p["api_url"])
        run(module, client)
    except PirsError as e:
        module.fail_json(msg=str(e))


def run(module, client):
    p, state = module.params, module.params["state"]
    cur = find(client, module)
    changed = False
    want_project = None              # a project dict, or {"id": 0} for «none»
    if p["project"] is not None and state != "absent":
        if str(p["project"]).strip().lower() in ("none", "", "0"):
            want_project = {"id": 0}
        else:
            want_project = find_project(client, p["project"])
            if want_project is None:
                module.fail_json(msg="there is no project %r; create it with pirs.cloud.project first" % p["project"])

    if state == "absent":
        if cur is None:
            module.exit_json(changed=False, server={})
        if not module.check_mode:
            delete_and_verify(client, cur["id"], p["wait_timeout"])
        module.exit_json(changed=True, server={})

    if cur is None:
        if not p["plan"]:
            module.fail_json(msg="plan is required to order a server (the server %r does not exist)" % (p["name"] or p["id"]))
        if p["id"]:
            module.fail_json(msg="no server with id %r" % p["id"])
        if module.check_mode:
            module.exit_json(changed=True, server={"name": p["name"], "plan": p["plan"], "status": "would be created"})
        order = {"plan": p["plan"], "months": p["months"]}
        if want_project:
            order["project_id"] = want_project["id"]
        if p["tags"]:
            order["tags"] = clean_tags(p["tags"])
        for k in ("os", "region", "name"):
            if p[k]:
                order[k] = p[k]
        cur = client.create_server(order, "ansible-" + uuid.uuid4().hex)
        changed = True
        if p["wait"] or state in ("stopped", "restarted"):
            cur = wait_status(client, cur["id"], "run", p["wait_timeout"])
    else:
        for key, label in (("plan", "plan"), ("region", "region"), ("os", "os")):
            if p[key] and cur.get(key) != p[key]:
                module.warn("%s of server %s is %r, not %r; it cannot be changed in place (delete and order again)" % (label, cur["id"], cur.get(key), p[key]))

    patch = {}
    if p["auto_renew"] is not None and bool(cur.get("auto_renew")) != p["auto_renew"]:
        patch["auto_renew"] = p["auto_renew"]
    if p["id"] and p["name"] and cur.get("name") != p["name"]:
        patch["name"] = p["name"]
    if want_project is not None and ((cur.get("project") or {}).get("id") or 0) != want_project["id"]:
        patch["project_id"] = want_project["id"]
    if p["tags"] is not None and sorted(clean_tags(p["tags"])) != sorted(cur.get("tags") or []):
        patch["tags"] = clean_tags(p["tags"])
    if patch:
        changed = True
        if not module.check_mode:
            cur = client.patch_server(cur["id"], **patch)

    st = cur.get("status")
    if state == "running":
        if st == "off":
            changed = True
            if not module.check_mode:
                client.action(cur["id"], "power_on")
        if not module.check_mode and p["wait"] and (changed or st in BUSY):
            cur = wait_status(client, cur["id"], "run", p["wait_timeout"])
    elif state == "stopped":
        if st != "off":
            changed = True
            if not module.check_mode:
                if st in BUSY and st != "stopping":
                    cur = wait_status(client, cur["id"], "run", p["wait_timeout"])
                if cur.get("status") != "stopping":
                    client.action(cur["id"], "power_off")
                cur = wait_status(client, cur["id"], "off", p["wait_timeout"])
    elif state == "restarted":
        changed = True
        if not module.check_mode:
            if st in BUSY:
                cur = wait_status(client, cur["id"], "run", p["wait_timeout"])
            client.action(cur["id"], "reboot")
            if p["wait"]:
                cur = wait_status(client, cur["id"], "run", p["wait_timeout"])
    module.exit_json(changed=changed, server=cur)


if __name__ == "__main__":
    main()
