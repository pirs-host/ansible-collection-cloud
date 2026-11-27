# Ansible collection pirs.cloud

Manage [PIRS](https://pirs.host) servers and SSH keys, and use your servers as inventory. Uses the public API v1.

- `pirs.cloud.server`: order (paid from the balance), wait until running, rename, auto-renew, power on/off, reboot, delete. Idempotent by name or id; supports check mode.
- `pirs.cloud.ssh_key`: add/remove account SSH keys.
- `pirs.cloud.project`: create, rename, recolour and delete projects; `server` takes `project` and `tags`.
- `pirs.cloud.firewall`: the inbound firewall of a cloud server (policy, rules, ping), idempotent.
- `pirs.cloud.pirs` (inventory): groups by region, plan, system, status, project and tag; `ansible_host` is the public IP.

The API key goes in the environment: `export PIRS_API_KEY=pirs_...` (never in playbooks). `PIRS_ENDPOINT` points to a local stand.
Documentation: `ansible-doc pirs.cloud.server`, `ansible-doc -t inventory pirs.cloud.pirs`; samples in `examples/`.
Tests: `python -m pytest tests/unit` (mock API, runs real `ansible-playbook`).
