# PIRS Cloud for Ansible

[Ansible Galaxy](https://galaxy.ansible.com/ui/repo/published/pirs/cloud/) · [Examples](examples/) · [Changelog](CHANGELOG.md) · [API](https://pirs.host/en/developers/) · [Terraform](https://registry.terraform.io/providers/pirs-host/pirs/latest/docs)

Discover regional pricing and running machines, build inventory from a PIRS account and manage infrastructure with playbooks.

## Install

Use Ansible Core 2.14 or later on the controller.

```shell
ansible-galaxy collection install pirs.cloud:0.3.0
ansible-doc pirs.cloud.server_info
```

For an offline controller, download the [same archive from GitHub](https://github.com/pirs-host/ansible-collection-cloud/releases/download/v0.3.0/pirs-cloud-0.3.0.tar.gz), copy it to the controller and run
`ansible-galaxy collection install --offline ./pirs-cloud-0.3.0.tar.gz`.

## A read-only first run

Create a **read-only** key in [API → Keys](https://pirs.host/panel/#/api) and set `PIRS_API_KEY`
in the controller environment. Keep it out of playbooks and inventory files.
Save this as `discover.yml` or use the [full example with pricing](examples/discover.yml).

```yaml
---
- name: Count running servers
  hosts: localhost
  connection: local
  gather_facts: false
  tasks:
    - name: Read the fleet
      pirs.cloud.server_info:
        status: run
      register: fleet
    - name: Show how many matched
      ansible.builtin.debug:
        msg: "{{ fleet.servers | length }}"
```

```shell
ansible-playbook -i localhost, discover.yml --check
```

Zero matches is valid. The recap should show `changed=0`. These tasks never order servers.

## Dynamic inventory

Save as `pirs.yml` and adjust or remove the tag filter.

```yaml
plugin: pirs.cloud.pirs
hostname: id
only_running: true
tags: [prod, app]
```

```shell
ansible-inventory -i pirs.yml --graph
ansible-doc -t inventory pirs.cloud.pirs
```

All filters must match. Groups include region, OS, plan, status, project and tag. Hostnames default to display names.
Use `hostname: id` if servers share names or get renamed. Use [private inventory](examples/private.pirs.yml)
to set `ansible_host` only for members with an applied address on your chosen network.
The controller must have a route to that address. Pending and missing attachments are skipped. The original public address remains in `pirs_ip`.
Disable caching or flush inventory when switching accounts.

## Modules

| Module | Purpose |
| --- | --- |
| [server_info](plugins/modules/server_info.py) | Read by tags, project ID, region, plan and status. Includes private addresses. |
| [plan_info](plugins/modules/plan_info.py) | Filter by region, line and stock. Read prices in the returned units. |
| [server](plugins/modules/server.py) | Order, wait for readiness, rename, tag, control power and remove. |
| [ssh_key](plugins/modules/ssh_key.py) | Manage account SSH keys by fingerprint. |
| [project](plugins/modules/project.py) | Create, rename, recolour and remove projects. |
| [firewall](plugins/modules/firewall.py) | Manage inbound rules, policy and ping on supported cloud servers. |

Writes require full access. [site.yml](examples/site.yml) orders **paid** servers from your balance.
Review the hosts and use `--check` first. [teardown.yml](examples/teardown.yml) deletes servers.
Run API tasks on the controller as shown above.

## Development

Check out the repository as `ansible_collections/pirs/cloud` under a collection root.
Run `python -m pytest tests/unit` with ansible-core and pytest installed. Tests use a local mock API.

[MIT license](LICENSE)
