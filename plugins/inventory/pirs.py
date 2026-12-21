# -*- coding: utf-8 -*-
from __future__ import absolute_import, division, print_function
__metaclass__ = type

DOCUMENTATION = r'''
---
name: pirs
short_description: PIRS servers as Ansible inventory
version_added: "0.1.0"
description:
  - Reads your servers from the PIRS API and puts them in the inventory, with C(ansible_host) set to the public address.
  - "Groups are C(pirs_region_<region>), C(pirs_plan_<plan>), C(pirs_os_<os>), C(pirs_status_<status>), C(pirs_project_<project name>), C(pirs_tag_<tag>); more with C(keyed_groups) and C(groups)."
  - Host variables C(pirs_id), C(pirs_name), C(pirs_plan), C(pirs_region), C(pirs_os), C(pirs_status), C(pirs_ip), C(pirs_paid_until), C(pirs_auto_renew), C(pirs_project) (name or none), C(pirs_project_id), C(pirs_tags) (list).
  - C(pirs_networks) lists private network memberships with C(id), C(name), C(ip) and C(state).
  - Needs only a read-only key.
options:
  plugin:
    description: Always V(pirs.cloud.pirs).
    required: true
    choices: ['pirs.cloud.pirs']
  api_key:
    description: PIRS API key. Prefer the E(PIRS_API_KEY) environment variable.
    type: str
    env:
      - name: PIRS_API_KEY
  api_url:
    description: API address.
    type: str
    default: https://pirs.host/api/v1
    env:
      - name: PIRS_ENDPOINT
  only_running:
    description: Keep only servers whose status is C(run).
    type: bool
    default: false
  region:
    description: Keep only servers with this region code.
    version_added: "0.3.0"
    type: str
  plan:
    description: Keep only servers with this plan ID.
    version_added: "0.3.0"
    type: str
  project_id:
    description: Keep only servers in this project. Zero selects unassigned servers.
    version_added: "0.3.0"
    type: int
  tags:
    description: Require all listed tags.
    version_added: "0.3.0"
    type: list
    elements: str
  hostname:
    description: Use stable server IDs to avoid duplicate names and host changes after a rename.
    version_added: "0.3.0"
    type: str
    default: name
    choices: [name, id]
  private_network_id:
    description:
      - Use the address of this private network as C(ansible_host). Only members with state C(applied) and an address are included.
      - No public address fallback. The controller must be able to reach the private network. C(pirs_ip) remains the public IP.
    version_added: "0.3.0"
    type: int
  default_groups:
    description: Add the groups by region, plan, system and status.
    type: bool
    default: true
extends_documentation_fragment:
  - constructed
  - inventory_cache
'''

EXAMPLES = r'''
# pirs.yml
plugin: pirs.cloud.pirs
only_running: true
keyed_groups:
  - key: pirs_region
    prefix: dc
compose:
  ansible_user: "'root'"
'''

import re

from ansible.errors import AnsibleError
from ansible_collections.pirs.cloud.plugins.module_utils.discovery import select_servers, server_view
from ansible.plugins.inventory import BaseInventoryPlugin, Cacheable, Constructable
from ansible_collections.pirs.cloud.plugins.module_utils.pirs import PirsClient, PirsError


def _safe(s):
    return re.sub(r"[^A-Za-z0-9_]", "_", str(s))


class InventoryModule(BaseInventoryPlugin, Constructable, Cacheable):
    NAME = "pirs.cloud.pirs"

    def verify_file(self, path):
        return super(InventoryModule, self).verify_file(path) and path.endswith(("pirs.yml", "pirs.yaml", "pirs_inventory.yml", "pirs_inventory.yaml"))

    def _fetch(self):
        try:
            client = PirsClient(self.get_option("api_key"), self.get_option("api_url"))
            return [server_view(s) for s in client.servers()]
        except PirsError as e:
            raise AnsibleError(str(e))

    def parse(self, inventory, loader, path, cache=True):
        super(InventoryModule, self).parse(inventory, loader, path, cache)
        self._read_config_data(path)
        self.load_cache_plugin()
        cache_key = self.get_cache_key(path) + "_v3"
        use_cache = self.get_option("cache") and cache
        update_cache = self.get_option("cache") and not cache
        servers = None
        if use_cache:
            try:
                servers = self._cache[cache_key]
            except KeyError:
                update_cache = True
        if servers is None:
            servers = self._fetch()
        if update_cache:
            self._cache[cache_key] = servers
        strict = self.get_option("strict")
        network_id = self.get_option("private_network_id")
        by_id = self.get_option("hostname") == "id"
        filters = {key: self.get_option(key) for key in ("region", "plan", "project_id", "tags")}
        if self.get_option("only_running"):
            filters["status"] = "run"
        for s in select_servers(servers, **filters):
            address = s.get("ip")
            if network_id is not None:
                address = next((n["ip"] for n in s["networks"]
                                if n["id"] == network_id and n["state"] == "applied"), None)
            if not address:
                continue
            host = s["id"] if by_id else (s.get("name") or s["id"])
            if host in self.inventory.hosts:
                host = "%s-%s" % (host, s["id"])
                if host in self.inventory.hosts:
                    raise AnsibleError("Conflicting inventory names. Set hostname to id or check other inventory sources.")
            self.inventory.add_host(host)
            self.inventory.set_variable(host, "ansible_host", address)
            for k, v in (("id", s.get("id")), ("name", s.get("name")), ("plan", s.get("plan")), ("region", s.get("region")), ("os", s.get("os")),
                         ("status", s.get("status")), ("ip", s.get("ip")), ("paid_until", s.get("paid_until")), ("auto_renew", s.get("auto_renew")),
                         ("project", (s.get("project") or {}).get("name")), ("project_id", (s.get("project") or {}).get("id")),
                         ("tags", s["tags"]), ("networks", s["networks"])):
                self.inventory.set_variable(host, "pirs_" + k, v)
            if self.get_option("default_groups"):
                for field in ("region", "plan", "os", "status"):
                    if s.get(field):
                        group = "pirs_%s_%s" % (field, _safe(s[field]))
                        self.inventory.add_group(group)
                        self.inventory.add_child(group, host)
            if self.get_option("default_groups"):
                extra = []
                if s.get("project"):
                    extra.append("pirs_project_%s" % _safe(s["project"]["name"]))
                extra.extend("pirs_tag_%s" % _safe(t) for t in (s.get("tags") or []))
                for group in extra:
                    self.inventory.add_group(group)
                    self.inventory.add_child(group, host)
            hostvars = self.inventory.get_host(host).get_vars()
            self._set_composite_vars(self.get_option("compose"), hostvars, host, strict=strict)
            self._add_host_to_composed_groups(self.get_option("groups"), hostvars, host, strict=strict)
            self._add_host_to_keyed_groups(self.get_option("keyed_groups"), hostvars, host, strict=strict)
