"""
Configuration management module for Oracle Docker DB Tool.
Handles loading, saving, validating, and updating JSON configuration and database profiles.
"""

import copy
import json
import os
import shutil
from pathlib import Path
from typing import Dict, Any, Optional
from app.utils import get_base_dir, get_resource_dir
from app.logger import logger

DEFAULT_CONFIG: Dict[str, Any] = {
    "active_profile": "Oracle 12c Local",
    "profiles": {
        "Oracle 12c Local": {
            "container": "oracle12c",
            "service": "ORCL",
            "username": "system",
            "password": "",
            "port": 1521,
            "windows_dump_path": "",
            "container_dump_path": "",
            "docker_path": "docker",
            "last_backup": "",
            "last_restore": ""
        }
    }
}


class ConfigManager:
    """
    Manages loading, updating, and saving configuration data from config.json.
    """

    def __init__(self, config_file_path: Optional[Path] = None):
        self.base_dir = get_base_dir()
        self.config_path = config_file_path or (self.base_dir / "config.json")
        self.data: Dict[str, Any] = {}
        self.load()

    def load(self) -> Dict[str, Any]:
        """
        Load configuration from config.json. If missing or corrupted,
        attempts to load default_config.json or built-in defaults.
        """
        if not self.config_path.exists():
            # Try to copy from bundled default template
            default_template = get_resource_dir() / "config" / "default_config.json"
            if default_template.exists():
                try:
                    shutil.copy2(default_template, self.config_path)
                    logger.info(f"Initialized configuration from template: {self.config_path}")
                except Exception as e:
                    logger.warning(f"Could not copy default config template: {e}")

        if self.config_path.exists():
            try:
                with open(self.config_path, "r", encoding="utf-8") as f:
                    self.data = json.load(f)
                logger.info(f"Loaded configuration from {self.config_path}")
            except Exception as e:
                logger.error(f"Error reading {self.config_path}: {e}. Restoring defaults.")
                self.data = copy.deepcopy(DEFAULT_CONFIG)
                self.save()
        else:
            self.data = copy.deepcopy(DEFAULT_CONFIG)
            self.save()

        self._validate_and_normalize()
        return self.data

    def _validate_and_normalize(self):
        """Ensure necessary keys and profile structures exist."""
        if not isinstance(self.data, dict):
            self.data = copy.deepcopy(DEFAULT_CONFIG)

        if "profiles" not in self.data or not isinstance(self.data["profiles"], dict) or not self.data["profiles"]:
            self.data["profiles"] = copy.deepcopy(DEFAULT_CONFIG["profiles"])

        if "active_profile" not in self.data or self.data["active_profile"] not in self.data["profiles"]:
            # Pick first profile as active
            first_profile = next(iter(self.data["profiles"].keys()))
            self.data["active_profile"] = first_profile

        # Ensure all profile keys have default fields
        for prof_name, prof_data in self.data["profiles"].items():
            if not isinstance(prof_data, dict):
                self.data["profiles"][prof_name] = DEFAULT_CONFIG["profiles"]["Oracle 12c Local"].copy()
                continue
            defaults = {
                "container": "oracle12c",
                "service": "ORCL",
                "username": "system",
                "password": "",
                "port": 1521,
                "windows_dump_path": "",
                "container_dump_path": "",
                "docker_path": "docker",
                "last_backup": "",
                "last_restore": ""
            }
            for k, v in defaults.items():
                if k not in prof_data:
                    prof_data[k] = v

    def _data_for_disk(self) -> Dict[str, Any]:
        return self.data

    def save(self) -> bool:
        """Save current configuration state to config.json."""
        try:
            # Ensure parent dir exists
            self.config_path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.config_path.with_suffix(".tmp")
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(self._data_for_disk(), f, indent=4, ensure_ascii=False)
            os.replace(tmp, self.config_path)
            return True
        except Exception as e:
            logger.error(f"Failed to save configuration to {self.config_path}: {e}")
            return False

    def get_active_profile_name(self) -> str:
        return self.data.get("active_profile", "")

    def set_active_profile_name(self, name: str) -> bool:
        if name in self.data.get("profiles", {}):
            self.data["active_profile"] = name
            self.save()
            # Update active password on logger for masking
            prof = self.get_profile(name)
            if prof:
                logger.set_active_password(prof.get("password", ""))
            return True
        return False

    def get_profile(self, name: str) -> Optional[Dict[str, Any]]:
        return self.data.get("profiles", {}).get(name)

    def get_active_profile(self) -> Dict[str, Any]:
        active_name = self.get_active_profile_name()
        profile = self.get_profile(active_name)
        if profile is None:
            # Fallback to first profile
            profiles = self.get_all_profiles()
            if profiles:
                active_name = next(iter(profiles.keys()))
                self.data["active_profile"] = active_name
                profile = profiles[active_name]
            else:
                self.data = copy.deepcopy(DEFAULT_CONFIG)
                profile = self.data["profiles"]["Oracle 12c Local"]
        return profile

    def get_all_profiles(self) -> Dict[str, Dict[str, Any]]:
        return self.data.get("profiles", {})

    def save_profile(self, name: str, profile_data: Dict[str, Any]) -> bool:
        """Create or update a profile."""
        if not name or not name.strip():
            return False
        name = name.strip()
        if "profiles" not in self.data:
            self.data["profiles"] = {}
        self.data["profiles"][name] = profile_data
        if not self.data.get("active_profile"):
            self.data["active_profile"] = name
        return self.save()

    def delete_profile(self, name: str) -> bool:
        """Delete a profile. Cannot delete if it's the only profile."""
        profiles = self.data.get("profiles", {})
        if name not in profiles:
            return False
        if len(profiles) <= 1:
            logger.warning("Cannot delete the only remaining profile.")
            return False

        del profiles[name]
        if self.data.get("active_profile") == name:
            self.data["active_profile"] = next(iter(profiles.keys()))
        return self.save()

    def update_timestamp(self, profile_name: str, key: str, timestamp_str: str):
        """Update last_backup or last_restore timestamp."""
        profile = self.get_profile(profile_name)
        if profile and key in ["last_backup", "last_restore"]:
            profile[key] = timestamp_str
            self.save()


class SecureConfigManager(ConfigManager):
    """
    Same configuration, but passwords live in a credential store and never in config.json.
    In memory each profile still has its "password", so every existing service works unchanged.

    legacy_path: a version 1.x config.json to import on the first run. It is read, never modified.
    """

    def __init__(self, config_file_path: Path, store, legacy_path: Optional[Path] = None):
        self.store = store
        self.imported_from: Optional[Path] = None
        self.unsaved_passwords: list = []
        if not config_file_path.exists() and legacy_path and legacy_path.exists():
            try:
                old = json.loads(legacy_path.read_text(encoding="utf-8-sig"))
                self._import(old, config_file_path)
                self.imported_from = legacy_path
            except (OSError, ValueError, AttributeError) as e:
                logger.error(f"Could not import {legacy_path}: {e}")
        super().__init__(config_file_path)

    def _import(self, old: Dict[str, Any], target: Path):
        for name, prof in (old.get("profiles") or {}).items():
            if isinstance(prof, dict) and prof.get("password"):
                self._remember(name, prof["password"])
        self.data = old
        self.config_path = target
        if not self.save():
            raise OSError("the new configuration could not be written")

    def _remember(self, name: str, password: str):
        logger.register_secret(password)
        try:
            if self.store.get(name) != password:
                self.store.set(name, password)
            if name in self.unsaved_passwords:
                self.unsaved_passwords.remove(name)
        except Exception as e:
            if name not in self.unsaved_passwords:
                self.unsaved_passwords.append(name)
            logger.error(f"The password of '{name}' is kept for this session only: {e}")

    def load(self) -> Dict[str, Any]:
        super().load()
        found_plaintext = False
        for name, prof in self.data["profiles"].items():
            if prof.get("password"):
                self._remember(name, prof["password"])
                found_plaintext = True
            else:
                prof["password"] = self.store.get(name) or ""
                logger.register_secret(prof["password"])
        if found_plaintext:
            self.save()
        return self.data

    def _data_for_disk(self) -> Dict[str, Any]:
        clean = copy.deepcopy(self.data)
        for prof in (clean.get("profiles") or {}).values():
            if isinstance(prof, dict):
                prof["password"] = ""
        return clean

    def save_profile(self, name: str, profile_data: Dict[str, Any]) -> bool:
        name = (name or "").strip()
        if name and profile_data.get("password"):
            self._remember(name, profile_data["password"])
        elif name:
            self.store.delete(name)
        return super().save_profile(name, profile_data)

    def delete_profile(self, name: str) -> bool:
        ok = super().delete_profile(name)
        if ok:
            self.store.delete(name)
        return ok
