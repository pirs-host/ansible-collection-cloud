"""Unit tests: the modules and the inventory plugin run through real ansible-playbook / ansible-inventory against a mock API."""
import json
import os
import subprocess
import sys

import pytest

from conftest import COLLECTIONS, TOKEN

VENV_BIN = os.path.dirname(sys.executable)
PUB = "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIOMqqnkVzrm0SdG6UOoqKLsabgH5C9okWi0dh2l9GKJl ci@example"


def env_for(mock, key=TOKEN):
    e = dict(os.environ, ANSIBLE_COLLECTIONS_PATH=COLLECTIONS, PIRS_ENDPOINT=mock.url, ANSIBLE_LOCALHOST_WARNING="False",
             ANSIBLE_INVENTORY_UNPARSED_WARNING="False", ANSIBLE_DEPRECATION_WARNINGS="False")
    e["PIRS_API_KEY"] = key
    return e


def task(tmp_path, mock, module, args, key=TOKEN, check=False):
    """Run one task; return (rc, result dict of the task, raw output)."""
    pb = tmp_path / "pb.yml"
    pb.write_text(json.dumps([{"hosts": "localhost", "gather_facts": False, "connection": "local",
                               "tasks": [{"name": "t", "pirs.cloud." + module: args, "register": "r"},
                                         {"ansible.builtin.debug": {"var": "r"}}]}]))
    cmd = [os.path.join(VENV_BIN, "ansible-playbook"), "-i", "localhost,", str(pb), "-v"] + (["--check"] if check else [])
    p = subprocess.run(cmd, env=env_for(mock, key), capture_output=True, text=True, timeout=120)
    out = p.stdout + p.stderr
    res = {}
    for line in out.splitlines():
        line = line.strip()
        if line.startswith(("ok: [localhost] =>", "changed: [localhost] =>", "fatal: [localhost]: FAILED! =>")):
            try:
                res = json.loads(line.split("=>", 1)[1])
            except ValueError:
                pass
            if not line.startswith("ok:"):
                break
    return p.returncode, res, out


def test_order_is_idempotent_and_waits(tmp_path, mock):
    rc, r, out = task(tmp_path, mock, "server", {"name": "web-1", "plan": "start", "region": "de", "os": "debian", "wait_timeout": 60})
    assert rc == 0, out
    assert r["changed"] is True and r["server"]["status"] == "run" and r["server"]["os"] == "debian"
    posts = [x for x in mock.log if x[0] == "POST"]
    assert len(posts) == 1 and posts[0][3].startswith("ansible-")
    rc, r, out = task(tmp_path, mock, "server", {"name": "web-1", "plan": "start", "region": "de", "os": "debian"})
    assert rc == 0 and r["changed"] is False
    assert len([x for x in mock.log if x[0] == "POST"]) == 1


def test_check_mode_changes_nothing(tmp_path, mock):
    rc, r, out = task(tmp_path, mock, "server", {"name": "web-2", "plan": "start"}, check=True)
    assert rc == 0 and r["changed"] is True and not mock.servers


def test_auto_renew_stop_start_restart_delete(tmp_path, mock):
    task(tmp_path, mock, "server", {"name": "web-3", "plan": "start"})
    rc, r, _ = task(tmp_path, mock, "server", {"name": "web-3", "auto_renew": False})
    assert r["changed"] is True and r["server"]["auto_renew"] is False
    rc, r, out = task(tmp_path, mock, "server", {"name": "web-3", "state": "stopped"})
    assert rc == 0 and r["changed"] is True and r["server"]["status"] == "off", out
    rc, r, _ = task(tmp_path, mock, "server", {"name": "web-3", "state": "stopped"})
    assert r["changed"] is False
    rc, r, _ = task(tmp_path, mock, "server", {"name": "web-3", "state": "running"})
    assert r["changed"] is True and r["server"]["status"] == "run"
    rc, r, _ = task(tmp_path, mock, "server", {"name": "web-3", "state": "restarted"})
    assert r["changed"] is True and r["server"]["status"] == "run"
    rc, r, _ = task(tmp_path, mock, "server", {"name": "web-3", "state": "absent"})
    assert r["changed"] is True and not mock.servers
    rc, r, _ = task(tmp_path, mock, "server", {"name": "web-3", "state": "absent"})
    assert r["changed"] is False


def test_errors_are_clear_and_never_show_the_key(tmp_path, mock):
    mock.balance = 1
    rc, r, out = task(tmp_path, mock, "server", {"name": "poor", "plan": "start"})
    assert rc != 0 and "not enough money on the PIRS balance" in r["msg"]
    rc, r, out = task(tmp_path, mock, "server", {"name": "x", "plan": "start"}, key="pirs_" + "w" * 30)
    assert rc != 0 and "API key was not accepted" in r["msg"] and ("w" * 30) not in out
    rc, r, out = task(tmp_path, mock, "server", {"name": "bad name!", "plan": "start"})
    assert rc != 0 and "1 to 24 characters" in r["msg"]
    rc, r, out = task(tmp_path, mock, "server", {"name": "nope"})
    assert rc != 0 and "plan is required" in r["msg"]


def test_missing_key_message(tmp_path, mock):
    pb = tmp_path / "pb.yml"
    pb.write_text(json.dumps([{"hosts": "localhost", "gather_facts": False, "connection": "local",
                               "tasks": [{"pirs.cloud.server": {"name": "a", "plan": "start"}}]}]))
    e = env_for(mock)
    e.pop("PIRS_API_KEY")
    p = subprocess.run([os.path.join(VENV_BIN, "ansible-playbook"), "-i", "localhost,", str(pb)], env=e, capture_output=True, text=True, timeout=120)
    assert p.returncode != 0 and "PIRS_API_KEY" in p.stdout + p.stderr


def test_ssh_key_idempotent_by_fingerprint(tmp_path, mock):
    rc, r, out = task(tmp_path, mock, "ssh_key", {"name": "deploy", "public_key": PUB})
    assert rc == 0 and r["changed"] is True and r["ssh_key"]["fingerprint"].startswith("SHA256:"), out
    rc, r, _ = task(tmp_path, mock, "ssh_key", {"name": "other-label", "public_key": PUB})
    assert r["changed"] is False and len(mock.keys) == 1
    rc, r, _ = task(tmp_path, mock, "ssh_key", {"name": "deploy", "state": "absent"})
    assert r["changed"] is True and not mock.keys


def test_ssh_key_without_api_support_says_so(tmp_path, mock):
    mock.has_keys = False
    rc, r, out = task(tmp_path, mock, "ssh_key", {"name": "deploy", "public_key": PUB})
    assert rc != 0 and "does not offer SSH key endpoints" in r["msg"]


def test_inventory_plugin(tmp_path, mock):
    task(tmp_path, mock, "server", {"name": "web-1", "plan": "start", "region": "de"})
    task(tmp_path, mock, "server", {"name": "db-1", "plan": "start", "region": "fr"})
    inv = tmp_path / "pirs.yml"
    inv.write_text("plugin: pirs.cloud.pirs\nonly_running: true\nkeyed_groups:\n  - key: pirs_region\n    prefix: dc\n")
    p = subprocess.run([os.path.join(VENV_BIN, "ansible-inventory"), "-i", str(inv), "--list"], env=env_for(mock), capture_output=True, text=True, timeout=120)
    assert p.returncode == 0, p.stderr
    d = json.loads(p.stdout)
    assert d["_meta"]["hostvars"], p.stderr
    hv = d["_meta"]["hostvars"]

    def val(x):  # newer ansible-core wraps inventory strings as {"__ansible_unsafe": "..."}
        return x.get("__ansible_unsafe", x) if isinstance(x, dict) else x
    assert val(hv["web-1"]["ansible_host"]).startswith("203.0.113.") and val(hv["web-1"]["pirs_region"]) == "de"
    assert "web-1" in d["pirs_region_de"]["hosts"] and "db-1" in d["dc_fr"]["hosts"]
    assert TOKEN not in p.stdout


def test_projects_and_tags_on_servers(tmp_path, mock):
    rc, r, out = task(tmp_path, mock, "project", {"name": "Shop", "color": "teal"})
    assert rc == 0 and r["changed"] is True and r["project"]["color"] == "teal", out
    rc, r, _ = task(tmp_path, mock, "project", {"name": "shop", "color": "teal"})
    assert r["changed"] is False and len(mock.projects) == 1
    rc, r, _ = task(tmp_path, mock, "project", {"id": 1, "name": "Web shop", "color": "none"})
    assert r["changed"] is True and r["project"]["name"] == "Web shop" and r["project"]["color"] is None
    rc, r, out = task(tmp_path, mock, "server", {"name": "web-1", "plan": "start", "project": "web SHOP", "tags": ["Web", "env:prod"]})
    assert rc == 0 and r["server"]["project"]["id"] == 1 and r["server"]["tags"] == ["web", "env:prod"], out
    rc, r, _ = task(tmp_path, mock, "server", {"name": "web-1", "project": "1", "tags": ["env:prod", "web"]})
    assert r["changed"] is False
    rc, r, _ = task(tmp_path, mock, "server", {"name": "web-1", "project": "none", "tags": []})
    assert r["changed"] is True and r["server"]["project"] is None and r["server"]["tags"] == []
    rc, r, _ = task(tmp_path, mock, "server", {"name": "web-1", "project": "nope"})
    assert rc != 0 and "there is no project" in r["msg"]
    rc, r, _ = task(tmp_path, mock, "project", {"name": "Web shop", "state": "absent"})
    assert r["changed"] is True and not mock.projects
    rc, r, _ = task(tmp_path, mock, "project", {"name": "Web shop", "state": "absent"})
    assert r["changed"] is False


def test_firewall_idempotent_and_ssh_confirm(tmp_path, mock):
    task(tmp_path, mock, "server", {"name": "fw-1", "plan": "start"})
    rules = [{"ports": 22}, {"ports": "80, 443", "proto": "both", "sources": ["203.0.113.5/24"], "note": "web"}]
    rc, r, out = task(tmp_path, mock, "firewall", {"server": "fw-1", "policy": "allowlist", "rules": rules})
    assert rc == 0 and r["changed"] is True and r["firewall"]["rules"][1]["ports"] == "80,443", out
    assert r["firewall"]["rules"][1]["sources"] == ["203.0.113.0/24"]
    rc, r, _ = task(tmp_path, mock, "firewall", {"server": "fw-1", "policy": "allowlist", "rules": rules})
    assert r["changed"] is False
    mock.ssh_closed = True
    rc, r, _ = task(tmp_path, mock, "firewall", {"server": "fw-1", "policy": "allowlist", "rules": [{"ports": 443}]})
    assert rc != 0 and "confirm_ssh_close" in r["msg"]
    rc, r, _ = task(tmp_path, mock, "firewall", {"server": "fw-1", "policy": "allowlist", "rules": [{"ports": 443}], "confirm_ssh_close": True})
    assert r["changed"] is True
    rc, r, _ = task(tmp_path, mock, "firewall", {"server": "fw-1", "state": "absent"})
    assert r["changed"] is True and r["firewall"]["policy"] == "open"
    rc, r, _ = task(tmp_path, mock, "firewall", {"server": "fw-1", "policy": "allowlist", "rules": [{"ports": "99999"}]})
    assert rc != 0 and "out of range" in r["msg"]


def test_delete_survives_the_api_ghost(tmp_path, mock):
    task(tmp_path, mock, "server", {"name": "ghost", "plan": "start"})
    mock.ghost = True
    rc, r, out = task(tmp_path, mock, "server", {"name": "ghost", "state": "absent"})
    assert rc == 0 and r["changed"] is True and not mock.servers, out


def test_inventory_groups_by_project_and_tag(tmp_path, mock):
    task(tmp_path, mock, "project", {"name": "Shop"})
    task(tmp_path, mock, "server", {"name": "web-1", "plan": "start", "project": "Shop", "tags": ["web", "env:prod"]})
    task(tmp_path, mock, "server", {"name": "db-1", "plan": "start", "tags": ["db"]})
    inv = tmp_path / "pirs.yml"
    inv.write_text("plugin: pirs.cloud.pirs\n")
    p = subprocess.run([os.path.join(VENV_BIN, "ansible-inventory"), "-i", str(inv), "--list"], env=env_for(mock), capture_output=True, text=True, timeout=120)
    assert p.returncode == 0, p.stderr
    d = json.loads(p.stdout)
    assert d["pirs_project_Shop"]["hosts"] == ["web-1"]
    assert d["pirs_tag_web"]["hosts"] == ["web-1"] and d["pirs_tag_env_prod"]["hosts"] == ["web-1"] and d["pirs_tag_db"]["hosts"] == ["db-1"]


def test_read_only_discovery(tmp_path, mock):
    base = dict(name="web", region="de", plan="start", status="run", ip="192.0.2.2",
                tags=["prod", "app"], project=dict(id=7, name="shop"), unrelated="omit")
    mock.servers = {"b": dict(base, id="b"), "a": dict(base, id="a", tags=["app"], project=None),
                    "c": dict(base, id="c", status="deleted")}
    rc, result, _ = task(tmp_path, mock, "server_info", {}, check=True)
    assert rc == 0 and not result["changed"]
    assert [s["id"] for s in result["servers"]] == ["a", "b"]
    assert all("unrelated" not in s for s in result["servers"])
    rc, result, _ = task(tmp_path, mock, "server_info", {"project_id": 7, "tags": ["app", "prod"], "status": "run"})
    assert rc == 0 and [s["id"] for s in result["servers"]] == ["b"]
    rc, result, _ = task(tmp_path, mock, "server_info", {"project_id": 0, "region": "de", "tags": ["prod"]})
    assert rc == 0 and result["servers"] == []
    rc, result, _ = task(tmp_path, mock, "plan_info", {"line": "regular", "in_stock": True}, check=True)
    assert rc == 0 and not result["changed"] and result["units"] == "cents"
    assert list(result["plans"][0]["regions"]) == ["de"]
    rc, result, _ = task(tmp_path, mock, "plan_info", {"region": "fr", "in_stock": True})
    assert rc == 0 and result["plans"] == []
    assert all(method == "GET" for method, *_ in mock.log)


def test_private_inventory_never_falls_back(tmp_path, mock):
    base = dict(name="api", region="de", plan="start", status="run", ip="192.0.2.4",
                tags=["prod", "app"], project=dict(id=8, name="shop"))
    net = dict(id=12, ip="10.77.0.3", name="backend", state="applied")
    mock.servers = {"s1": dict(base, id="s1", networks=[net]), "s2": dict(base, id="s2", networks=[]),
                    "s3": dict(base, id="s3", networks=[dict(net, state="pending")]),
                    "s4": dict(base, id="s4", networks=[net], tags=["app"])}
    inv = tmp_path / "pirs.yml"
    inv.write_text("plugin: pirs.cloud.pirs\nonly_running: true\nhostname: id\nprivate_network_id: 12\n"
                   "project_id: 8\ntags: [app, prod]\nregion: de\n")
    p = subprocess.run([os.path.join(VENV_BIN, "ansible-inventory"), "-i", str(inv), "--list"],
                       env=env_for(mock), capture_output=True, text=True, timeout=60)
    assert p.returncode == 0 and TOKEN not in p.stdout + p.stderr
    hosts = json.loads(p.stdout)["_meta"]["hostvars"]
    assert list(hosts) == ["s1"]
    assert "10.77.0.3" in str(hosts["s1"]["ansible_host"]) and "192.0.2.4" in str(hosts["s1"]["pirs_ip"])
