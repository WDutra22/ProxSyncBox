import os
import sys
import tempfile
import types
import unittest

# config_manager imports python-dotenv at module import time. Provide a minimal
# stub so the pure helper tests can run in environments where the runtime
# dependencies are not installed yet.
try:
    import dotenv  # noqa: F401
except ImportError:
    dotenv_stub = types.ModuleType("dotenv")
    dotenv_stub.dotenv_values = lambda _path: {}
    dotenv_stub.set_key = lambda *args, **kwargs: None
    dotenv_stub.unset_key = lambda *args, **kwargs: None
    sys.modules["dotenv"] = dotenv_stub

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from config_manager import _format_env_value, _parse_node_key  # noqa: E402
from config_loader import _as_bool  # noqa: E402
from config_models import ProxmoxNodeConfig  # noqa: E402


class NodeKeyParsingTests(unittest.TestCase):
    def test_hyphenated_node_id(self):
        self.assertEqual(
            _parse_node_key("PROXMOX_NODE_pve-node1_HOST"), ("pve-node1", "host")
        )

    def test_underscored_node_id(self):
        self.assertEqual(
            _parse_node_key("PROXMOX_NODE_pve_node1_TOKEN_SECRET"),
            ("pve_node1", "token_secret"),
        )

    def test_longest_parameter_suffix_wins(self):
        self.assertEqual(
            _parse_node_key("PROXMOX_NODE_host_NETBOX_NODE_PLATFORM_NAME"),
            ("host", "netbox_node_platform_name"),
        )

    def test_unknown_parameter_is_rejected(self):
        self.assertIsNone(_parse_node_key("PROXMOX_NODE_node1_NOT_A_FIELD"))


class EnvFormattingTests(unittest.TestCase):
    def test_booleans(self):
        self.assertEqual(_format_env_value(True), "true")
        self.assertEqual(_format_env_value(False), "false")

    def test_empty_string(self):
        self.assertEqual(_format_env_value(""), '""')

    def test_plain_value_is_not_quoted(self):
        self.assertEqual(_format_env_value("INFO"), "INFO")

    def test_value_with_hash_and_space_is_quoted(self):
        self.assertEqual(_format_env_value("abc def#x"), '"abc def#x"')

    def test_dollar_value_uses_single_quotes(self):
        self.assertEqual(_format_env_value("a$b"), "'a$b'")

    def test_embedded_double_quote_is_escaped(self):
        self.assertEqual(_format_env_value('a"b c'), '"a\\"b c"')


class BoolParsingTests(unittest.TestCase):
    def test_common_truthy_values(self):
        for value in ("true", "TRUE", "1", "yes", "on", True, 1):
            self.assertTrue(_as_bool(value))

    def test_common_falsy_values(self):
        for value in ("false", "0", "no", "off", False, 0):
            self.assertFalse(_as_bool(value))

    def test_missing_value_uses_default(self):
        self.assertTrue(_as_bool(None, default=True))
        self.assertFalse(_as_bool(None, default=False))


class SaveSettingsTests(unittest.TestCase):
    def test_special_values_are_quoted_and_booleans_serialized(self):
        import config_manager as cm

        original_path = cm.DOTENV_PATH
        try:
            with tempfile.TemporaryDirectory() as temp_dir:
                cm.DOTENV_PATH = os.path.join(temp_dir, ".env")
                node = ProxmoxNodeConfig(
                    id_name="pve_node1",
                    host="proxmox.example.com",
                    node_name="pve1",
                    user="root@pam",
                    token_name="token",
                    token_secret="secret # with spaces",
                    netbox_cluster_name="cluster",
                    verify_ssl=True,
                )
                cm.save_all_settings(
                    {"LOG_LEVEL": "INFO", "NETBOX_VERIFY_SSL": False}, [node]
                )

                with open(cm.DOTENV_PATH, "r", encoding="utf-8") as handle:
                    content = handle.read()

                self.assertIn("NETBOX_VERIFY_SSL=false", content)
                self.assertIn(
                    'PROXMOX_NODE_pve_node1_TOKEN_SECRET="secret # with spaces"',
                    content,
                )
                self.assertIn("PROXMOX_NODE_pve_node1_VERIFY_SSL=true", content)
        finally:
            cm.DOTENV_PATH = original_path


if __name__ == "__main__":
    unittest.main()
