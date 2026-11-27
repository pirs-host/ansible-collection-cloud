# -*- coding: utf-8 -*-
from __future__ import absolute_import, division, print_function
__metaclass__ = type


class ModuleDocFragment(object):
    DOCUMENTATION = r'''
options:
  api_key:
    description:
      - PIRS API key (starts with C(pirs_)), made in the panel under Settings, API keys.
      - A full-access key is needed to create, change or delete resources.
      - Prefer the E(PIRS_API_KEY) environment variable; do not write the key into playbooks.
    type: str
  api_url:
    description:
      - API address. Set it to use a local stand.
      - Can also be set with E(PIRS_ENDPOINT).
    type: str
    default: https://pirs.host/api/v1
notes:
  - Orders are paid from the PIRS account balance (top it up in the panel).
  - The API allows 30 changes and 240 reads per minute per key.
'''
