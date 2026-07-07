"""Executes actions on the house: device power, status, scenes."""


class HomeController:
    def __init__(self, registry, tuya):
        self.registry = registry
        self.tuya = tuya

    def _device_cfg(self, spoken):
        key = self.registry.find_device(spoken)
        if key is None:
            return None, None
        return key, self.registry.devices[key]

    # ------------------------------------------------------------------
    # Power
    # ------------------------------------------------------------------
    def set_power(self, spoken_device, action):
        key, cfg = self._device_cfg(spoken_device)
        if cfg is None:
            return f"Device inconnu : '{spoken_device}'. Devices disponibles : {', '.join(self.registry.devices)}."

        power_code = cfg.get("codes", {}).get("power")
        if not power_code:
            return f"Le device '{key}' n'a pas de code 'power' configure dans devices.yaml."

        device_id = cfg["tuya_device_id"]
        if action == "toggle":
            current = self.tuya.get_status(device_id).get(power_code, False)
            value = not current
        else:
            value = action == "on"

        self.tuya.send_commands(device_id, [{"code": power_code, "value": value}])
        state = "allume" if value else "eteint"
        return f"OK : {cfg.get('name', key)} {state}."

    def get_status(self, spoken_device):
        key, cfg = self._device_cfg(spoken_device)
        if cfg is None:
            return f"Device inconnu : '{spoken_device}'."
        status = self.tuya.get_status(cfg["tuya_device_id"])
        power_code = cfg.get("codes", {}).get("power")
        if power_code in status:
            state = "allume" if status[power_code] else "eteint"
            return f"{cfg.get('name', key)} est {state}. Etat complet : {status}"
        return f"Etat de {cfg.get('name', key)} : {status}"

    # ------------------------------------------------------------------
    # Scenes
    # ------------------------------------------------------------------
    def run_scene(self, spoken_scene):
        key = self.registry.find_scene(spoken_scene)
        if key is None:
            return f"Scene inconnue : '{spoken_scene}'. Scenes disponibles : {', '.join(self.registry.scenes)}."

        cfg = self.registry.scenes[key]
        results = []
        for action in cfg.get("actions", []):
            device = action.get("device", "")
            act = str(action.get("action", "")).lower()
            if act in ("on", "off", "toggle"):
                results.append(self.set_power(device, act))
            else:
                results.append(f"Action non supportee : {act} sur {device}.")
        return f"Scene '{cfg.get('name', key)}' executee. " + " ".join(results)
