"""Read-only views shared by information modules and inventory."""
from __future__ import annotations

from ansible_collections.pirs.cloud.plugins.module_utils.pirs import PirsError, checked_items


def server_view(s):
    # Keep only documented fields in results and persistent inventory caches.
    result = {k: s.get(k) for k in ("id", "name", "plan", "region", "os", "status", "ip", "auto_renew", "paid_until")}
    project = s.get("project")
    result["project"] = {k: project.get(k) for k in ("id", "name")} if project else None
    result["tags"] = sorted(s.get("tags") or [])
    result["networks"] = sorted(
        ({k: n.get(k) for k in ("id", "name", "state", "ip")} for n in s.get("networks") or []),
        key=lambda n: n["id"],
    )
    return result


def select_servers(servers, *, region=None, status=None, plan=None, project_id=None, tags=None):
    required = set(tags or [])
    matches = []
    for s in servers:
        if s.get("status") == "deleted":
            continue
        if any(val is not None and val != s.get(k) for k, val in (("region", region), ("status", status), ("plan", plan))):
            continue
        if project_id is not None and (s.get("project") or {}).get("id", 0) != project_id:
            continue
        if required.issubset(s.get("tags") or []):
            matches.append(server_view(s))
    return sorted(matches, key=lambda s: s["id"])


def select_plans(catalog, *, line=None, region=None, in_stock=None):
    if not isinstance(catalog, dict) or not catalog.get("currency") or not catalog.get("units"):
        raise PirsError("PIRS API returned no catalog currency or price units")
    plans = []
    for plan in checked_items(catalog, "plans"):
        if line is not None and plan.get("line") != line:
            continue
        if not isinstance(plan.get("regions"), dict):
            raise PirsError("PIRS API returned no region map for a plan")
        offers = {}
        for key, offer in sorted(plan["regions"].items()):
            if not isinstance(offer, dict) or not isinstance(offer.get("in_stock"), bool):
                raise PirsError("PIRS API returned an invalid availability flag")
            if (region is None or key == region) and (in_stock is None or in_stock == offer["in_stock"]):
                offers[key] = offer
        if offers or (region is None and in_stock is None):
            plans.append(dict(plan, regions=offers))
    return dict(plans=sorted(plans, key=lambda p: p["id"]), currency=catalog["currency"],
                units=catalog["units"], systems=catalog.get("systems", {}))
