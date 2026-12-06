import os
import shutil
import sys # To determine the application directory
import logging
from typing import Dict, Any, Optional, Tuple, List
from dataclasses import fields # To inspect dataclass fields for type conversion
from dotenv import dotenv_values, set_key, unset_key

# Import ProxmoxNodeConfig to know its fields
from config_models import ProxmoxNodeConfig


logger = logging.getLogger(__name__)

# Determine the application directory path.
# Running from source: keep the .env next to the sources.
# Frozen on Windows/Linux: keep the .env next to the executable.
# Frozen macOS .app: store the .env in Application Support, because writing
# inside the signed bundle invalidates its code signature.
if getattr(sys, 'frozen', False):
    if sys.platform == "darwin":
        _config_dir = os.path.join(
            os.path.expanduser("~"), "Library", "Application Support", "ProxSyncBox"
        )
        try:
            os.makedirs(_config_dir, exist_ok=True)
        except OSError as e:
            logger.warning(
                f"Could not create config directory '{_config_dir}': {e}. "
                "Falling back to the executable directory."
            )
            _config_dir = os.path.dirname(sys.executable)

        # Migrate a .env created by an earlier bundle-local build.
        _legacy_env = os.path.join(os.path.dirname(sys.executable), ".env")
        _target_env = os.path.join(_config_dir, ".env")
        if not os.path.exists(_target_env) and os.path.exists(_legacy_env):
            try:
                shutil.copy2(_legacy_env, _target_env)
                if os.name != "nt":
                    os.chmod(_target_env, 0o600)
                logger.info(f"Migrated .env from '{_legacy_env}' to '{_target_env}'.")
            except OSError as e:
                logger.warning(f"Could not migrate .env to '{_target_env}': {e}")
        APP_DIR = _config_dir
    else:
        APP_DIR = os.path.dirname(sys.executable)
else:
    APP_DIR = os.path.dirname(os.path.abspath(__file__))

DOTENV_PATH = os.path.join(APP_DIR, ".env")
logger.debug(f".env file path determined: {DOTENV_PATH}")


# Expected global keys in .env
GLOBAL_CONFIG_KEYS = [
    "NETBOX_URL",
    "NETBOX_TOKEN",
    "NETBOX_CLUSTER_TYPE_NAME",
    "NETBOX_VERIFY_SSL",
    "LOG_LEVEL",
]
PROXMOX_NODE_PREFIX = "PROXMOX_NODE_"

# Known node parameter names, longest first so that keys such as
# NETBOX_NODE_PLATFORM_NAME are matched before any shorter suffix.
_KNOWN_NODE_PARAMS = sorted(
    {f.name.upper() for f in fields(ProxmoxNodeConfig)},
    key=len,
    reverse=True,
)


def _secure_env_file():
    """Restricts .env permissions to the current user on POSIX systems."""
    if os.name == "nt":
        return
    try:
        os.chmod(DOTENV_PATH, 0o600)
    except OSError as e:
        logger.warning(f"Could not restrict permissions on '{DOTENV_PATH}': {e}")


def _warn_if_env_permissions_open():
    if os.name == "nt":
        return
    try:
        mode = os.stat(DOTENV_PATH).st_mode & 0o777
        if mode & 0o077:
            logger.warning(
                f"{DOTENV_PATH} is readable by other users (mode {oct(mode)}). "
                "Run 'chmod 600 .env' to protect stored credentials."
            )
    except OSError:
        pass


def _ensure_env_file():
    if os.path.exists(DOTENV_PATH):
        return
    logger.warning(f".env file not found at '{DOTENV_PATH}'. Creating an empty one.")
    try:
        fd = os.open(DOTENV_PATH, os.O_CREAT | os.O_WRONLY, 0o600)
        os.close(fd)
    except OSError as e:
        logger.error(f"Could not create .env file at '{DOTENV_PATH}': {e}")


def _parse_node_key(key: str) -> Optional[Tuple[str, str]]:
    """
    Parses PROXMOX_NODE_<ID>_<PARAM> keys.

    Node IDs may contain underscores. Parameter names are known dataclass
    fields, so the key is split from the right using the longest matching
    parameter suffix instead of a naive first-underscore split.
    """
    remainder = key[len(PROXMOX_NODE_PREFIX):]
    for param in _KNOWN_NODE_PARAMS:
        suffix = f"_{param}"
        if remainder.endswith(suffix):
            node_id = remainder[: -len(suffix)]
            if node_id:
                return node_id, param.lower()
    return None


def _format_env_value(value: Any) -> str:
    """
    Serializes a value so that python-dotenv reads it back unchanged.

    Values are quoted only when necessary. Single quotes are used for values
    containing ``$`` because python-dotenv performs variable interpolation
    inside unquoted and double-quoted values.
    """
    if isinstance(value, bool):
        return "true" if value else "false"
    text = "" if value is None else str(value)
    if text == "":
        return '""'

    needs_quoting = (
        text != text.strip()
        or any(ch in text for ch in ' #"\'\n\r\t$')
    )
    if not needs_quoting:
        return text

    if "$" in text and "'" not in text and "\n" not in text and "\r" not in text:
        return f"'{text}'"

    escaped = (
        text.replace("\\", "\\\\")
        .replace('"', '\\"')
        .replace("\n", "\\n")
        .replace("\r", "\\r")
        .replace("\t", "\\t")
    )
    return f'"{escaped}"'


def load_all_settings() -> Tuple[Dict[str, Any], Dict[str, Dict[str, Any]]]:
    """
    Loads all settings from the .env file.
    Returns a tuple: (global_settings, all_node_settings_raw)
    """
    _ensure_env_file()
    _warn_if_env_permissions_open()

    env_values = dotenv_values(DOTENV_PATH)

    global_settings: Dict[str, Any] = {}
    all_node_settings_raw: Dict[str, Dict[str, Any]] = {}

    for key, value in env_values.items():
        if value is None:
            continue

        if key in GLOBAL_CONFIG_KEYS:
            global_settings[key] = value
        elif key.startswith(PROXMOX_NODE_PREFIX):
            parsed = _parse_node_key(key)
            if not parsed:
                logger.warning(
                    f"Ignoring Proxmox node key '{key}': unknown parameter suffix."
                )
                continue

            node_id, param_name = parsed
            all_node_settings_raw.setdefault(node_id, {})[param_name] = value

    return global_settings, all_node_settings_raw


def save_setting(key: str, value: Optional[str]):
    """Saves or removes a single setting in the .env file."""
    if value is None or value == "":
        logger.debug(f"Removing key '{key}' from .env file.")
        unset_key(DOTENV_PATH, key, quote_mode="never")
    else:
        logger.debug(f"Saving key '{key}' in .env file.")
        set_key(DOTENV_PATH, key, str(value), quote_mode="always")
    _secure_env_file()


def save_all_settings(global_settings: Dict[str, Any], node_configs: List[ProxmoxNodeConfig]):
    """
    Saves all provided settings to the .env file, overwriting it.
    This method is more robust for removing nodes or node parameters that no longer exist.
    """
    logger.info(f"Rewriting the .env file at: {DOTENV_PATH}")
    lines_to_write = []

    # Save global settings
    for key in GLOBAL_CONFIG_KEYS:
        value = global_settings.get(key)
        if value is not None and value != "":  # Do not save empty global keys explicitly
            lines_to_write.append(f"{key}={_format_env_value(value)}")

    lines_to_write.append("\n# Proxmox Node Configurations")
    # Save node configurations
    for node_config in node_configs:
        node_id = node_config.id_name
        lines_to_write.append(f"\n# Node: {node_id}")
        for f_field in fields(node_config):
            param_name_env = f_field.name.upper()
            env_key = f"{PROXMOX_NODE_PREFIX}{node_id}_{param_name_env}"
            value = getattr(node_config, f_field.name)

            # Booleans are always written; optional empty fields are omitted.
            if value is None:
                continue
            if not isinstance(value, bool) and value == "" and f_field.default is None:
                continue

            lines_to_write.append(f"{env_key}={_format_env_value(value)}")

    try:
        with open(DOTENV_PATH, "w", encoding="utf-8") as f:
            for line in lines_to_write:
                f.write(line + "\n")
        _secure_env_file()
        logger.info(f".env file saved successfully at '{DOTENV_PATH}'.")
    except IOError as e:
        logger.error(f"Error writing to .env file at '{DOTENV_PATH}': {e}")
