from ansible_collections.pirs.cloud.plugins.module_utils import pirs
import pytest


class Fake:
    def __init__(self, seq):
        self.seq = list(seq)

    def server(self, sid):
        v = self.seq.pop(0) if len(self.seq) > 1 else self.seq[0]
        if isinstance(v, Exception):
            raise v
        return {"status": v}


def test_wait_ok():
    assert pirs.wait_status(Fake(["create", "create", "run"]), "s", "run", 100, sleep=lambda s: None)["status"] == "run"


def test_wait_failed_state_and_suspended():
    with pytest.raises(pirs.PirsError, match="provisioning most likely failed"):
        pirs.wait_status(Fake(["create", "off"]), "s", "run", 100, sleep=lambda s: None)
    with pytest.raises(pirs.PirsError, match="suspended"):
        pirs.wait_status(Fake(["suspended"]), "s", "run", 100, sleep=lambda s: None)


def test_wait_timeout():
    t = [0]
    with pytest.raises(pirs.PirsError, match="timed out"):
        pirs.wait_status(Fake(["create"]), "s", "run", 10, sleep=lambda s: t.__setitem__(0, t[0] + 5), clock=lambda: t[0])


def test_wait_rides_out_a_5xx_but_not_a_404():
    assert pirs.wait_status(Fake([pirs.PirsError("x", 502), "run"]), "s", "run", 100, sleep=lambda s: None)["status"] == "run"
    with pytest.raises(pirs.PirsError):
        pirs.wait_status(Fake([pirs.PirsError("gone", 404)]), "s", "run", 100, sleep=lambda s: None)


def test_client_rejects_bad_keys():
    with pytest.raises(pirs.PirsError, match="PIRS_API_KEY"):
        pirs.PirsClient("")
    with pytest.raises(pirs.PirsError, match="starts with"):
        pirs.PirsClient("abc")


def test_fingerprint_matches_ssh_keygen_format():
    fp = pirs.ssh_fingerprint("ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIOMqqnkVzrm0SdG6UOoqKLsabgH5C9okWi0dh2l9GKJl x")
    assert fp.startswith("SHA256:") and "=" not in fp


def test_corrupt_inventory_is_not_an_empty_account():
    from ansible_collections.pirs.cloud.plugins.module_utils.pirs import PirsError, checked_items
    for response in ({}, {"servers": None}, {"servers": [{}]}, {"servers": [{"id": "s1"}, {"id": "s1"}]}):
        with pytest.raises(PirsError):
            checked_items(response, "servers")
