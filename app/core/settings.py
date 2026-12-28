"""User preferences, stored as one JSON file. No secrets are kept here."""

import json
import os
from typing import Any, Dict

from app.core import appearance
from app.core.paths import data_dir

DEFAULTS: Dict[str, Any] = {
    "language": "en",
    "performance": "Balanced",
    "sidebar_collapsed": False,
    "docker_path": "docker",
    "oracle_client_dir": "",
    "dump_folders": [],
    "remote_backup_folder": "",
    "page_size": 200,
    "guide": None,          # bookmarks and what was read last
    "onboarding": None,     # None = the program was never started
}

# heavy = heavy jobs allowed at once, refresh = seconds between monitor refreshes
PERFORMANCE = {
    "Low Resource": {"heavy": 1, "refresh": 30},
    "Balanced": {"heavy": 2, "refresh": 10},
    "Performance": {"heavy": 4, "refresh": 5},
}


class Settings:
    def __init__(self, path=None):
        self.path = path or (data_dir() / "settings.json")
        self.data = dict(DEFAULTS)
        try:
            loaded = json.loads(self.path.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                self.data.update(loaded)
        except ValueError:   # damaged: keep it for a look, and start with the defaults
            try:
                os.replace(self.path, self.path.with_suffix(".damaged"))
            except OSError:
                pass
        except OSError:
            pass
        self.data["appearance"] = appearance.migrate(self.data)

    def __getitem__(self, key):
        return self.data.get(key, DEFAULTS.get(key))

    def set(self, key, value):
        self.data[key] = value
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.data, indent=2, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, self.path)

    @property
    def perf(self) -> Dict[str, int]:
        return PERFORMANCE.get(self["performance"], PERFORMANCE["Balanced"])
