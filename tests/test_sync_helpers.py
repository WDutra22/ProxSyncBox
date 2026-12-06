import os
import sys
import types
import unittest
from types import SimpleNamespace

# The helper tests do not exercise the network/UI layers. Stub the optional
# runtime modules so they can run in a minimal Python environment.
if "requests" not in sys.modules:
    requests_stub = types.ModuleType("requests")
    requests_stub.Session = type("Session", (), {})
    sys.modules["requests"] = requests_stub

pynetbox_stub = types.ModuleType("pynetbox")
pynetbox_stub.api = object
pynetbox_stub.core = SimpleNamespace(
    query=SimpleNamespace(RequestError=Exception),
    response=SimpleNamespace(Record=object),
)
sys.modules["pynetbox"] = pynetbox_stub

utils_stub = types.ModuleType("utils")
utils_stub.BYTES_IN_MB = 1024 * 1024
utils_stub.BYTES_IN_GB = 1024 ** 3
utils_stub.map_proxmox_status_to_netbox = lambda status: "active"
utils_stub.NETBOX_INTERFACE_TYPE_VIRTUAL = "virtual"
utils_stub.NETBOX_OBJECT_TYPE_VMINTERFACE = "virtualization.vminterface"
utils_stub.NETBOX_IPADDRESS_STATUS_ACTIVE = "active"
utils_stub.NETBOX_OBJECT_TYPE_DCIM_INTERFACE = "dcim.interface"
sys.modules["utils"] = utils_stub

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from sync_orchestrator import (  # noqa: E402
    _base_vm_name,
    _custom_fields_subset_changed,
    _get_vmid_from_nb_vm,
    _netbox_device_role_field,
    _normalize_ip_cidr,
)


class NameHelperTests(unittest.TestCase):
    def test_strips_matching_suffix(self):
        self.assertEqual(_base_vm_name("web (100)", 100), "web")

    def test_keeps_suffix_for_other_vmid(self):
        self.assertEqual(_base_vm_name("web (101)", 100), "web (101)")

    def test_no_suffix(self):
        self.assertEqual(_base_vm_name("web", 100), "web")

    def test_vmid_extraction(self):
        self.assertEqual(_get_vmid_from_nb_vm(SimpleNamespace(custom_fields={"vmid": 42})), 42)
        self.assertEqual(_get_vmid_from_nb_vm(SimpleNamespace(custom_fields={"vmid": "42"})), 42)
        self.assertIsNone(_get_vmid_from_nb_vm(SimpleNamespace(custom_fields={})))


class IpHelperTests(unittest.TestCase):
    def test_ipv6_is_normalized(self):
        self.assertEqual(_normalize_ip_cidr("2001:0db8::1/64"), "2001:db8::1/64")

    def test_invalid_ip_returns_none(self):
        self.assertIsNone(_normalize_ip_cidr("not-an-ip"))

    def test_empty_returns_none(self):
        self.assertIsNone(_normalize_ip_cidr(None))


class CustomFieldComparisonTests(unittest.TestCase):
    def test_only_desired_keys_are_compared(self):
        self.assertFalse(
            _custom_fields_subset_changed({"a": 1, "extra": 2}, {"a": 1})
        )

    def test_changed_value_is_detected(self):
        self.assertTrue(_custom_fields_subset_changed({"a": 1}, {"a": 2}))

    def test_ignored_key_is_not_compared(self):
        self.assertFalse(
            _custom_fields_subset_changed(
                {"vm_last_sync": "old"}, {"vm_last_sync": "new"}, ignore=("vm_last_sync",)
            )
        )


class NetBoxVersionTests(unittest.TestCase):
    def test_legacy_role_field(self):
        nb = SimpleNamespace(status=lambda: {"netbox-version": "4.1.0"})
        self.assertEqual(_netbox_device_role_field(nb), "device_role")

    def test_modern_role_field(self):
        nb = SimpleNamespace(status=lambda: {"netbox-version": "4.3.1"})
        self.assertEqual(_netbox_device_role_field(nb), "role")

    def test_unknown_version_defaults_to_modern(self):
        nb = SimpleNamespace(status=lambda: {})
        self.assertEqual(_netbox_device_role_field(nb), "role")


if __name__ == "__main__":
    unittest.main()
