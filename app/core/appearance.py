"""The look of the application as plain, validated values. No Qt here, so it can be tested and stored on its own."""

import re
from typing import Any, Dict

VERSION = 1
STYLES = {"solid": "Solid", "glass": "Liquid Glass", "classic": "Classic"}
MODES = {"dark": "Dark", "light": "Light", "system": "System"}
DENSITIES = {"compact": "Compact", "comfortable": "Comfortable", "spacious": "Spacious"}
QUALITIES = {"auto": "Auto", "low": "Low", "balanced": "Balanced", "high": "High"}
MATERIALS = {"clear": "Clear", "frosted": "Frosted", "tinted": "Tinted"}
BACKGROUNDS = {"midnight": "Midnight Blue", "ocean": "Deep Ocean", "aurora": "Aurora Purple", "silver": "Silver Frost", "graphite": "Graphite"}
ACCENTS = {"blue": ("Ocean Blue", "#2563EB"), "purple": ("Royal Purple", "#7C3AED"), "cyan": ("Cyan", "#0E7490"),
           "orange": ("Orange", "#C2410C"), "crimson": ("Crimson", "#BE123C"), "slate": ("Slate", "#475569")}

DEFAULTS: Dict[str, Any] = {
    "version": VERSION, "style": "solid", "color_mode": "dark", "accent_color": "blue", "font": "", "font_size": 13,
    "density": "comfortable", "sidebar_width": 230, "reduced_motion": True, "animations": False,
    "glass_quality": "auto", "glass_material": "frosted", "glass_opacity": 0.8, "glass_blur": 20, "glass_reflection": 0.5,
    "glass_shadow": 0.5, "glass_radius": 16, "glass_brightness": 1.0, "glass_tint": 0.3, "glass_background": "midnight", "glass_image": "",
}
_CHOICES = {"style": STYLES, "color_mode": MODES, "density": DENSITIES, "glass_quality": QUALITIES, "glass_material": MATERIALS,
            "glass_background": BACKGROUNDS}
RANGES = {"font_size": (11, 18), "sidebar_width": (200, 360), "glass_opacity": (0.5, 1.0), "glass_blur": (0, 60), "glass_reflection": (0.0, 1.0),
          "glass_shadow": (0.0, 1.0), "glass_radius": (4, 28), "glass_brightness": (0.5, 1.5), "glass_tint": (0.0, 1.0)}


def clean(data: Any) -> Dict[str, Any]:
    """Known keys with allowed values. Anything else is replaced by its default, so a damaged file cannot break the interface."""
    out = dict(DEFAULTS)
    if not isinstance(data, dict):
        return out
    for key, default in DEFAULTS.items():
        v = data.get(key, default)
        if key == "version":
            continue
        if key in _CHOICES:
            ok = isinstance(v, str) and v in _CHOICES[key]
        elif key in RANGES:
            ok = isinstance(v, (int, float)) and not isinstance(v, bool) and v == v
            if ok:
                low, high = RANGES[key]
                v = type(default)(min(high, max(low, v)))
        elif key == "accent_color":
            ok = isinstance(v, str) and (v in ACCENTS or bool(re.fullmatch(r"#[0-9A-Fa-f]{6}", v)))
        elif isinstance(default, bool):
            ok = isinstance(v, bool)
        else:   # font, image
            ok = isinstance(v, str) and len(v) < 400 and not re.search(r'["\n;{}]', v)
        out[key] = v if ok else default
    return out


def migrate(settings: Dict[str, Any]) -> Dict[str, Any]:
    """Appearance from a settings file of any version. Before 2.0.0 there was only "theme": "dark" or "light"."""
    if isinstance(settings.get("appearance"), dict):
        return clean(settings["appearance"])
    return clean({"color_mode": "light" if settings.get("theme") == "light" else "dark"})
