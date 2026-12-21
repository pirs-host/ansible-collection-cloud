# Changelog

## 0.3.0

- Add read-only `pirs.cloud.server_info` and `pirs.cloud.plan_info`, both usable in check mode.
- Filter inventory by region, plan, project and all required tags. Select stable IDs as hostnames.
- Select an applied private IP with `private_network_id` and inspect `pirs_networks`. No public fallback is used in private mode.
- Reject missing or duplicate IDs before treating API results as inventory. Existing configurations still use public IPs and server names.

## 0.2.0

- Add projects, server tags, inbound firewall rules and inventory groups.

## 0.1.0

- Add server lifecycle, SSH key management and dynamic inventory.
