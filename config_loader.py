import logging
from typing import Dict, Any, Optional, Tuple, List

from dataclasses import fields # To inspect dataclass fields for type conversion
from config_manager import load_all_settings as cm_load_all_settings, \
                           save_all_settings as cm_save_all_settings, GLOBAL_CONFIG_KEYS
# Importar modelos de um novo arquivo para evitar importação circular
from config_models import ProxmoxNodeConfig, GlobalSettings

logger = logging.getLogger(__name__)


def _as_bool(value: Any, default: bool = False) -> bool:
    if isinstance(value, bool):
        return value
    if value is None:
        return default
    if isinstance(value, (int, float)):
        return bool(value)
    return str(value).strip().lower() in {"true", "1", "yes", "on"}


def load_app_config() -> Tuple[GlobalSettings, Dict[str, ProxmoxNodeConfig]]:
    """
    Loads all application settings (global and node-specific) from the .env file.

    Returns a tuple containing:
    - A GlobalSettings object with global settings.
    - A dictionary mapping node IDs to ProxmoxNodeConfig objects.
    """
    global_settings_raw, all_node_settings_raw = cm_load_all_settings()

    # Process global settings
    gs = GlobalSettings(
        netbox_url=global_settings_raw.get("NETBOX_URL"),
        netbox_token=global_settings_raw.get("NETBOX_TOKEN"),
        netbox_cluster_type_name=global_settings_raw.get(
            "NETBOX_CLUSTER_TYPE_NAME"
        ) or "Proxmox VE",
        netbox_verify_ssl=_as_bool(
            global_settings_raw.get("NETBOX_VERIFY_SSL"), True
        ),
        log_level=global_settings_raw.get("LOG_LEVEL") or "INFO",
    )

    # Process node settings
    valid_node_configs: Dict[str, ProxmoxNodeConfig] = {}
    for node_id, params_raw in all_node_settings_raw.items():
        # The prefix is the canonical node identifier. This keeps GUI selection,
        # the in-memory dictionary key and the .env round-trip consistent even
        # if the ID_NAME value differs in casing from the prefix.
        params_for_dataclass = {**params_raw, "id_name": node_id}

        # Convert values from .env strings to the types declared by the dataclass.
        for f_info in fields(ProxmoxNodeConfig):
            if f_info.name not in params_for_dataclass:
                continue

            if f_info.type is bool:
                params_for_dataclass[f_info.name] = _as_bool(
                    params_for_dataclass[f_info.name]
                )
            elif "int" in str(f_info.type):
                raw_value = params_for_dataclass[f_info.name]
                if isinstance(raw_value, str):
                    if raw_value.strip() == "":
                        params_for_dataclass[f_info.name] = None
                    else:
                        try:
                            params_for_dataclass[f_info.name] = int(raw_value)
                        except ValueError:
                            logger.warning(
                                f"Invalid integer value for {f_info.name} on node "
                                f"'{node_id}': {raw_value!r}. Using None."
                            )
                            params_for_dataclass[f_info.name] = None

        try:
            # O construtor do dataclass ProxmoxNodeConfig já tem defaults para campos opcionais
            config_obj = ProxmoxNodeConfig(**params_for_dataclass)
            valid_node_configs[node_id] = config_obj
        except TypeError as e: # Usually due to missing mandatory fields or wrong types
            logger.warning(f"Error instantiating ProxmoxNodeConfig for node ID '{node_id}': {e}. Skipping this node. Parameters received: {params_for_dataclass}")
        except Exception as e_gen:
            logger.error(f"Unexpected error while processing configuration for node ID '{node_id}': {e_gen}", exc_info=True)

    return gs, valid_node_configs

def save_app_config(global_settings: GlobalSettings, node_configs: List[ProxmoxNodeConfig]):
    """
    Saves all application settings to the .env file.
    """
    global_settings_dict = {key.upper(): getattr(global_settings, key.lower()) for key in GLOBAL_CONFIG_KEYS if hasattr(global_settings, key.lower())}
    cm_save_all_settings(global_settings_dict, node_configs)
