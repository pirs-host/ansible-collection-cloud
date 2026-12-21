#!/usr/bin/python
from __future__ import annotations

DOCUMENTATION = r'''
---
module: plan_info
short_description: Look up available PIRS plans and regional prices
version_added: "0.3.0"
description:
  - Reads prices, billing periods and operating systems using a read-only key.
  - Filters regional offers and excludes plans with no matching offers. Stock can change before an order.
  - Supports check mode.
extends_documentation_fragment:
  - pirs.cloud.pirs
options:
  line:
    description: Product line.
    type: str
    choices: [regular, channel, game, dedicated]
  region:
    description: Region code, such as C(de). Only this region is included in each result.
    type: str
  in_stock:
    description: Select available offers with V(true), unavailable offers with V(false), or omit for both.
    type: bool
'''

EXAMPLES = r'''
- name: Find available cloud plans in Germany
  pirs.cloud.plan_info:
    line: regular
    region: de
    in_stock: true
  register: catalog
'''

RETURN = r'''
plans:
  description: Plans sorted by ID. The C(regions) map contains monthly price, availability and traffic for each matching country.
  returned: always
  type: list
  elements: dict
currency:
  description: Account currency.
  returned: always
  type: str
units:
  description: Price units, C(rubles) or C(cents).
  returned: always
  type: str
systems:
  description: Operating system IDs mapped to labels.
  returned: always
  type: dict
'''

from ansible.module_utils.basic import AnsibleModule
from ansible_collections.pirs.cloud.plugins.module_utils.discovery import select_plans
from ansible_collections.pirs.cloud.plugins.module_utils.pirs import ARGUMENT_SPEC, PirsClient, PirsError


def main():
    spec = dict(ARGUMENT_SPEC, region=dict(type="str"), in_stock=dict(type="bool"),
                line=dict(type="str", choices=["regular", "channel", "game", "dedicated"]))
    module = AnsibleModule(argument_spec=spec, supports_check_mode=True)
    p = module.params
    try:
        client = PirsClient(p["api_key"], p["api_url"])
        result = select_plans(client.request("GET", "/plans"), line=p["line"], region=p["region"], in_stock=p["in_stock"])
    except PirsError as exc:
        module.fail_json(msg=str(exc))
    module.exit_json(changed=False, **result)


if __name__ == "__main__":
    main()
