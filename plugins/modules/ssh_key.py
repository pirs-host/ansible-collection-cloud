#!/usr/bin/python
# -*- coding: utf-8 -*-
from __future__ import absolute_import, division, print_function
__metaclass__ = type

DOCUMENTATION = r'''
---
module: ssh_key
short_description: Manage SSH public keys of a PIRS account
version_added: "0.1.0"
description:
  - Adds or removes an SSH public key of the account. The account's keys are installed on every server created
    or reinstalled afterwards (there is no per-server choice).
  - Servers that already exist keep their keys until they are reinstalled.
extends_documentation_fragment:
  - pirs.cloud.pirs
options:
  state:
    description: V(present) adds the key if no key with the same fingerprint exists; V(absent) removes it.
    type: str
    choices: [present, absent]
    default: present
  name:
    description: Label (up to 40 characters). Needed to add a key; with V(absent) it can be used instead of O(public_key).
    type: str
  public_key:
    description: One OpenSSH public key line. The key is matched by its fingerprint.
    type: str
author:
  - PIRS
'''

EXAMPLES = r'''
- name: Deploy key
  pirs.cloud.ssh_key:
    name: deploy
    public_key: "{{ lookup('ansible.builtin.file', '~/.ssh/id_ed25519.pub') }}"

- name: Remove it
  pirs.cloud.ssh_key:
    name: deploy
    state: absent
'''

RETURN = r'''
ssh_key:
  description: The key (id, name, fingerprint, created); empty after removal.
  returned: always
  type: dict
'''

from ansible.module_utils.basic import AnsibleModule
from ansible_collections.pirs.cloud.plugins.module_utils.pirs import ARGUMENT_SPEC, PirsClient, PirsError, ssh_fingerprint


def main():
    spec = dict(ARGUMENT_SPEC)
    spec.update(state=dict(type="str", default="present", choices=["present", "absent"]), name=dict(type="str"), public_key=dict(type="str"))
    module = AnsibleModule(argument_spec=spec, required_one_of=[["name", "public_key"]], supports_check_mode=True,
                           required_if=[("state", "present", ["name", "public_key"])])
    p = module.params
    fp = None
    if p["public_key"]:
        p["public_key"] = " ".join(p["public_key"].split())
        try:
            fp = ssh_fingerprint(p["public_key"])
        except Exception:
            module.fail_json(msg="public_key is not a valid OpenSSH public key line (type, base64 key, optional comment)")
    try:
        client = PirsClient(p["api_key"], p["api_url"])
        keys = client.ssh_keys()
        found = next((k for k in keys if (fp and k.get("fingerprint") == fp) or (not fp and k.get("name") == p["name"])), None)
        if p["state"] == "absent":
            if not found:
                module.exit_json(changed=False, ssh_key={})
            if not module.check_mode:
                client.delete_ssh_key(found["id"])
            module.exit_json(changed=True, ssh_key={})
        if found:
            module.exit_json(changed=False, ssh_key=found)
        if module.check_mode:
            module.exit_json(changed=True, ssh_key={"name": p["name"], "fingerprint": fp})
        module.exit_json(changed=True, ssh_key=client.add_ssh_key(p["name"], p["public_key"]))
    except PirsError as e:
        module.fail_json(msg=str(e))


if __name__ == "__main__":
    main()
