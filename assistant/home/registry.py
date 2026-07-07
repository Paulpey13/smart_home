"""Device and scene registry: resolves spoken names to configured entries."""

import unicodedata


def normalize(text):
    """Lowercase and strip accents so 'Lumière' matches 'lumiere'."""
    text = unicodedata.normalize("NFD", text.lower())
    return "".join(c for c in text if unicodedata.category(c) != "Mn").strip()


class HomeRegistry:
    def __init__(self, devices, scenes):
        self.devices = devices
        self.scenes = scenes

    # ------------------------------------------------------------------
    # Resolution: spoken name -> config key
    # ------------------------------------------------------------------
    def _resolve(self, entries, spoken):
        spoken_n = normalize(spoken)
        # Exact key or exact alias first.
        for key, cfg in entries.items():
            if spoken_n == normalize(key) or spoken_n == normalize(cfg.get("name", "")):
                return key
            for alias in cfg.get("aliases", []):
                if spoken_n == normalize(alias):
                    return key
        # Then substring matching, both directions.
        for key, cfg in entries.items():
            candidates = [key, cfg.get("name", ""), *cfg.get("aliases", [])]
            for cand in candidates:
                cand_n = normalize(cand)
                if cand_n and (cand_n in spoken_n or spoken_n in cand_n):
                    return key
        return None

    def find_device(self, spoken):
        return self._resolve(self.devices, spoken)

    def find_scene(self, spoken):
        return self._resolve(self.scenes, spoken)

    # ------------------------------------------------------------------
    # Descriptions injected in the system prompt
    # ------------------------------------------------------------------
    def describe_devices(self):
        if not self.devices:
            return "(aucun device configure)"
        lines = []
        for key, cfg in self.devices.items():
            aliases = ", ".join(cfg.get("aliases", []))
            lines.append(
                f"- {key} : {cfg.get('name', key)} "
                f"({cfg.get('category', '?')}, piece : {cfg.get('room', '?')})"
                + (f" : alias : {aliases}" if aliases else "")
            )
        return "\n".join(lines)

    def describe_scenes(self):
        if not self.scenes:
            return "(aucune scene configuree)"
        lines = []
        for key, cfg in self.scenes.items():
            aliases = ", ".join(cfg.get("aliases", []))
            lines.append(
                f"- {key} : {cfg.get('name', key)}"
                + (f" : alias : {aliases}" if aliases else "")
            )
        return "\n".join(lines)
