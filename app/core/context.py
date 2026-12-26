"""Creates and connects the services once. Has no user interface, so scheduled runs use it too."""

import copy
from pathlib import Path
from typing import Any, Dict, Optional

from app.backup_manager import BackupManager
from app.config_manager import SecureConfigManager
from app.core.jobs import JobManager
from app.core.paths import config_file
from app.core.settings import Settings
from app.core.store import Store
from app.oracle_manager import OracleManager
from app.profile_manager import ProfileManager
from app.restore_manager import RestoreManager
from app.security.credentials import default_store
from app.services.docker_service import DockerService
from app.utils import get_base_dir


class AppContext:
    def __init__(self, credential_store=None, legacy_config: Optional[Path] = None):
        self.settings = Settings()
        self.store = Store()
        self.config = SecureConfigManager(config_file(), credential_store or default_store(),
                                          legacy_config or get_base_dir() / "config.json")
        self.profiles = ProfileManager(self.config)
        self.jobs = JobManager(self.store, self.settings.perf["heavy"])
        self.interrupted = self.jobs.reconcile()
        self.docker = DockerService(self.settings["docker_path"])
        if self.settings["oracle_client_dir"]:
            from app.services.oracle_service import OracleError, enable_thick
            try:
                enable_thick(self.settings["oracle_client_dir"])
            except OracleError as e:
                from app.logger import logger
                logger.error(str(e))

    # A copy: background work must not see later edits, and must not change the saved profile
    def profile(self, name: str = "") -> Dict[str, Any]:
        p = self.config.get_profile(name) if name else self.config.get_active_profile()
        if p is None:
            raise ValueError(f"The connection profile '{name}' does not exist.")
        out = copy.deepcopy(p)
        out["name"] = name or self.active_name
        return out

    @property
    def active_name(self) -> str:
        return self.config.get_active_profile_name()

    def _managers(self, profile: Dict[str, Any]):
        docker = DockerService(profile.get("docker_path") if profile.get("docker_path") not in (None, "", "docker")
                               else self.settings["docker_path"])
        return docker, OracleManager(docker)

    def backup(self, profile: Dict[str, Any]) -> BackupManager:
        return BackupManager(*self._managers(profile), self.config)

    def restore(self, profile: Dict[str, Any]) -> RestoreManager:
        return RestoreManager(*self._managers(profile), self.config)

    def register_profile(self, name: str, data: Dict[str, Any]) -> str:
        """Save a new profile under a free name, and make it active."""
        base, n = name, 2
        while name in self.config.get_all_profiles():
            name, n = f"{base} ({n})", n + 1
        self.config.save_profile(name, data)
        return name
