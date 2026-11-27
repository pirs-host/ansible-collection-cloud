#!/usr/bin/python
# -*- coding: utf-8 -*-
from __future__ import absolute_import, division, print_function
__metaclass__ = type

DOCUMENTATION = r'''
---
module: project
short_description: Manage PIRS projects
version_added: "0.2.0"
description:
  - Creates, renames, recolours and deletes projects. A project groups servers (see M(pirs.cloud.server) O(pirs.cloud.server#module:project)).
  - A project is found by O(id), or else by O(name) compared without case. A deleted project leaves its servers without a project.
extends_documentation_fragment:
  - pirs.cloud.pirs
options:
  state:
    description: V(present) creates or updates, V(absent) deletes.
    type: str
    choices: [present, absent]
    default: present
  id:
    description: Project id. Use it with O(name) to rename.
    type: int
  name:
    description: Project name, 1 to 40 characters, single spaces. Required unless O(id) is given.
    type: str
  color:
    description: One of V(blue), V(green), V(orange), V(purple), V(pink), V(teal), V(yellow), V(gray). V(none) clears it. Left out, the colour is not changed.
    type: str
author:
  - PIRS
'''

EXAMPLES = r'''
- pirs.cloud.project:
    name: Shop
    color: teal
  register: shop

- pirs.cloud.project:
    id: "{{ shop.project.id }}"
    name: Web shop

- pirs.cloud.project:
    name: Web shop
    state: absent
'''

RETURN = r'''
project:
  description: The project (id, name, color, created, servers); empty after deletion.
  returned: always
  type: dict
'''

import re

from ansible.module_utils.basic import AnsibleModule
from ansible_collections.pirs.cloud.plugins.module_utils.pirs import ARGUMENT_SPEC, PirsClient, PirsError, find_project


def main():
    spec = dict(ARGUMENT_SPEC)
    spec.update(state=dict(type="str", default="present", choices=["present", "absent"]), id=dict(type="int"), name=dict(type="str"), color=dict(type="str"))
    module = AnsibleModule(argument_spec=spec, required_one_of=[["id", "name"]], supports_check_mode=True)
    p = module.params
    try:
        client = PirsClient(p["api_key"], p["api_url"])
        rows = client.projects()
        cur = None
        if p["id"] is not None:
            cur = next((x for x in rows if x["id"] == p["id"]), None)
        else:
            cur = next((x for x in rows if x["name"].casefold() == p["name"].strip().casefold()), None)
        if p["state"] == "absent":
            if cur is None:
                module.exit_json(changed=False, project={})
            if not module.check_mode:
                client.delete_project(cur["id"])
            module.exit_json(changed=True, project={})
        name = " ".join(p["name"].split()) if p["name"] else None
        color = p["color"]
        if color is not None and color.lower() == "none":
            color = ""
        if cur is None:
            if p["id"] is not None:
                module.fail_json(msg="there is no project with id %d" % p["id"])
            if module.check_mode:
                module.exit_json(changed=True, project={"name": name, "color": color or None})
            module.exit_json(changed=True, project=client.create_project(name, color))
        patch = {}
        if p["id"] is not None and name and name != cur["name"]:      # found by name: nothing to rename
            patch["name"] = name
        if color is not None and (color or None) != cur.get("color"):
            patch["color"] = color
        if not patch:
            module.exit_json(changed=False, project=cur)
        if module.check_mode:
            module.exit_json(changed=True, project=dict(cur, **patch))
        module.exit_json(changed=True, project=client.patch_project(cur["id"], **patch))
    except PirsError as e:
        module.fail_json(msg=str(e))


if __name__ == "__main__":
    main()
