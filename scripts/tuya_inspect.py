"""Inspect Tuya devices: status and supported commands.

Helps filling the `codes:` section of config/devices.yaml.

Usage:
    python scripts/tuya_inspect.py                  inspect every device of devices.yaml
    python scripts/tuya_inspect.py <tuya_device_id> inspect a specific device id
"""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from assistant.home.tuya import TuyaClient
from assistant.settings import Settings


def inspect(tuya, device_id, label=""):
    print(f"\n=== {label or device_id} ({device_id}) ===")
    try:
        status = tuya.get_status(device_id)
        print("Etat actuel :")
        print(json.dumps(status, indent=2, ensure_ascii=False))
    except Exception as e:
        print(f"  status impossible : {e}")
    try:
        functions = tuya.get_functions(device_id)
        print("Commandes supportees :")
        print(json.dumps(functions, indent=2, ensure_ascii=False))
    except Exception as e:
        print(f"  functions impossible : {e}")


def main():
    settings = Settings()
    tuya = TuyaClient(
        settings.tuya_access_id,
        settings.tuya_access_secret,
        settings.tuya_base_url,
    )

    if len(sys.argv) > 1:
        inspect(tuya, sys.argv[1])
        return

    if not settings.devices:
        print("Aucun device dans config/devices.yaml. Passe un device_id en argument.")
        return

    for key, cfg in settings.devices.items():
        inspect(tuya, cfg.get("tuya_device_id", ""), cfg.get("name", key))


if __name__ == "__main__":
    main()
