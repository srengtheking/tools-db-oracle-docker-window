"""
Profile management module for Oracle Docker DB Tool.
Manages database connection profiles, switching, validation, and lifecycle.
"""

from typing import Dict, Any, List, Optional, Callable
from app.config_manager import ConfigManager
from app.logger import logger


class ProfileManager:
    """
    Handles multi-profile switching, validation, cloning, and modifications.
    """

    def __init__(self, config_manager: ConfigManager):
        self.config_mgr = config_manager
        self._change_listeners: List[Callable[[str, Dict[str, Any]], None]] = []

    def register_change_listener(self, callback: Callable[[str, Dict[str, Any]], None]):
        """Register a callback for when active profile changes."""
        if callback not in self._change_listeners:
            self._change_listeners.append(callback)

    def _notify_listeners(self, name: str, data: Dict[str, Any]):
        for cb in self._change_listeners:
            try:
                cb(name, data)
            except Exception as e:
                logger.error(f"Error in profile change listener: {e}")

    def get_profile_names(self) -> List[str]:
        """Return list of all profile names."""
        return list(self.config_mgr.get_all_profiles().keys())

    def get_active_profile_name(self) -> str:
        return self.config_mgr.get_active_profile_name()

    def get_active_profile_data(self) -> Dict[str, Any]:
        return self.config_mgr.get_active_profile()

    def get_profile_data(self, name: str) -> Optional[Dict[str, Any]]:
        return self.config_mgr.get_profile(name)

    def switch_profile(self, name: str) -> bool:
        """Switch the current active profile."""
        if name in self.config_mgr.get_all_profiles():
            if self.config_mgr.set_active_profile_name(name):
                profile_data = self.config_mgr.get_profile(name) or {}
                logger.info(f"Switched to profile: '{name}'")
                self._notify_listeners(name, profile_data)
                return True
        return False

    def validate_profile_data(self, data: Dict[str, Any]) -> tuple[bool, str]:
        """Validate profile attributes."""
        if not data.get("container", "").strip():
            return False, "Docker container name cannot be empty."
        if not data.get("service", "").strip():
            return False, "Oracle service name cannot be empty."
        if not data.get("username", "").strip():
            return False, "Oracle username cannot be empty."
        try:
            port = int(data.get("port", 1521))
            if port <= 0 or port > 65535:
                return False, "Oracle port must be between 1 and 65535."
        except (ValueError, TypeError):
            return False, "Oracle port must be a valid integer."

        if not data.get("windows_dump_path", "").strip():
            return False, "Windows dump path cannot be empty."
        if not data.get("container_dump_path", "").strip():
            return False, "Container dump path cannot be empty."

        return True, ""

    def save_profile(self, name: str, data: Dict[str, Any]) -> tuple[bool, str]:
        """Save or update profile data."""
        clean_name = name.strip()
        if not clean_name:
            return False, "Profile name cannot be empty."

        valid, err = self.validate_profile_data(data)
        if not valid:
            return False, err

        success = self.config_mgr.save_profile(clean_name, data)
        if success:
            logger.success(f"Saved profile '{clean_name}'.")
            if clean_name == self.get_active_profile_name():
                self._notify_listeners(clean_name, data)
            return True, "Profile saved successfully."
        return False, "Failed to write profile to config file."

    def create_new_profile(self, name: str, base_data: Optional[Dict[str, Any]] = None) -> tuple[bool, str]:
        """Create a new profile."""
        clean_name = name.strip()
        if not clean_name:
            return False, "Profile name cannot be empty."
        if clean_name in self.config_mgr.get_all_profiles():
            return False, f"Profile '{clean_name}' already exists."

        data = base_data.copy() if base_data else {
            "container": "oracle12c",
            "service": "ORCL",
            "username": "system",
            "password": "",
            "port": 1521,
            "windows_dump_path": r"D:\Oracle12cData\dpdump",
            "container_dump_path": "/opt/oracle/oradata/dpdump",
            "docker_path": "docker",
            "last_backup": "",
            "last_restore": ""
        }

        success = self.config_mgr.save_profile(clean_name, data)
        if success:
            self.switch_profile(clean_name)
            logger.success(f"Created new profile '{clean_name}'.")
            return True, "Profile created successfully."
        return False, "Failed to create profile."

    def clone_profile(self, source_name: str, new_name: str) -> tuple[bool, str]:
        """Clone an existing profile with a new name."""
        source_data = self.get_profile_data(source_name)
        if not source_data:
            return False, f"Source profile '{source_name}' not found."
        new_data = source_data.copy()
        new_data["last_backup"] = ""
        new_data["last_restore"] = ""
        return self.create_new_profile(new_name, new_data)

    def delete_profile(self, name: str) -> tuple[bool, str]:
        """Delete an existing profile."""
        clean_name = name.strip()
        all_profiles = self.get_profile_names()
        if len(all_profiles) <= 1:
            return False, "Cannot delete the only profile. At least one profile must exist."
        if clean_name not in all_profiles:
            return False, f"Profile '{clean_name}' does not exist."

        success = self.config_mgr.delete_profile(clean_name)
        if success:
            logger.info(f"Deleted profile '{clean_name}'.")
            active = self.get_active_profile_name()
            self._notify_listeners(active, self.get_active_profile_data())
            return True, "Profile deleted successfully."
        return False, "Failed to delete profile."
