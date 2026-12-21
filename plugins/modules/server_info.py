#!/usr/bin/python
from __future__ import annotations

DOCUMENTATION = r'''
---
module: server_info
short_description: Discover existing PIRS servers without making changes
version_added: "0.3.0"
description:
  - Reads the account once. All supplied filters must match. Deleted servers are excluded.
  - Use a read-only key. Runs in check mode. An empty result is valid.
extends_documentation_fragment:
  - pirs.cloud.pirs
options:
  region:
    description: Exact region code.
    type: str
  status:
    description: Exact API status, such as C(run) or C(off).
    type: str
  plan:
    description: Exact plan ID.
    type: str
  project_id:
    description: Project ID. Use zero for servers without a project.
    type: int
  tags:
    description: Require every tag in this list.
    type: list
    elements: str
'''

EXAMPLES = r'''
- name: Find running application servers
  pirs.cloud.server_info:
    status: run
    tags: [prod, app]
  register: fleet

- name: Show matching IDs
  ansible.builtin.debug:
    msg: "{{ fleet.servers | map(attribute='id') | list }}"
'''

RETURN = r'''
servers:
  description:
    - Matches sorted by ID. Each includes C(id), C(name), C(region), C(plan), C(os), C(ip), C(status), C(auto_renew) and C(paid_until).
    - C(project) contains ID and name or is null. C(tags) and C(networks) are lists. Each membership has ID, name, IP and attachment state.
  returned: always
  type: list
  elements: dict
'''

from ansible.module_utils.basic import AnsibleModule
from ansible_collections.pirs.cloud.plugins.module_utils.discovery import select_servers
from ansible_collections.pirs.cloud.plugins.module_utils.pirs import ARGUMENT_SPEC, PirsClient, PirsError


def main():
    spec = dict(ARGUMENT_SPEC, region=dict(type="str"), status=dict(type="str"), plan=dict(type="str"),
                project_id=dict(type="int"), tags=dict(type="list", elements="str"))
    module = AnsibleModule(argument_spec=spec, supports_check_mode=True)
    p = module.params
    try:
        client = PirsClient(p["api_key"], p["api_url"])
        servers = select_servers(client.servers(), region=p["region"], status=p["status"], plan=p["plan"],
                                 project_id=p["project_id"], tags=p["tags"])
    except PirsError as exc:
        module.fail_json(msg=str(exc))
    module.exit_json(changed=False, servers=servers)


if __name__ == "__main__":
    main()
