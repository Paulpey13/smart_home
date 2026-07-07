"""Tuya Open API client (HMAC-SHA256 signing, token caching, multi-device)."""

import hashlib
import hmac
import json
import time

import requests

EMPTY_BODY_SHA256 = hashlib.sha256(b"").hexdigest().lower()


class TuyaClient:
    def __init__(self, access_id, access_secret, base_url="https://openapi.tuyaeu.com"):
        self.access_id = access_id
        self.access_secret = access_secret
        self.base_url = base_url
        self._token = None
        self._token_expires = 0.0
        # Reuse the TCP/TLS connection across calls (saves ~100-300 ms each).
        self._session = requests.Session()

    # ------------------------------------------------------------------
    # Signing (same scheme as the official tuya-iot-python-sdk)
    # ------------------------------------------------------------------
    @staticmethod
    def _sha256(s):
        if not s:
            return EMPTY_BODY_SHA256
        return hashlib.sha256(s.encode("utf8")).hexdigest().lower()

    def _string_to_sign(self, method, path_with_query, body_str=""):
        return f"{method.upper()}\n{self._sha256(body_str)}\n\n{path_with_query}"

    def _sign(self, access_token, t, str_to_sign):
        msg = self.access_id + (access_token or "") + str(t) + str_to_sign
        return (
            hmac.new(
                self.access_secret.encode("utf8"), msg.encode("utf8"), hashlib.sha256
            )
            .hexdigest()
            .upper()
        )

    def _request(self, method, path, body=None, with_token=True):
        t = int(time.time() * 1000)
        body_str = json.dumps(body) if body is not None else ""
        token = self.token() if with_token else ""
        sign = self._sign(token, t, self._string_to_sign(method, path, body_str))
        headers = {
            "client_id": self.access_id,
            "sign": sign,
            "t": str(t),
            "sign_method": "HMAC-SHA256",
        }
        if with_token:
            headers["access_token"] = token
        if body is not None:
            headers["Content-Type"] = "application/json"

        response = self._session.request(
            method,
            f"{self.base_url}{path}",
            headers=headers,
            data=body_str.encode("utf8") if body is not None else None,
            timeout=15,
        )
        response.raise_for_status()
        data = response.json()
        if not data.get("success"):
            raise RuntimeError(f"Tuya API error: {data}")
        return data["result"]

    # ------------------------------------------------------------------
    # Token
    # ------------------------------------------------------------------
    def token(self):
        if self._token and time.time() < self._token_expires:
            return self._token
        t = int(time.time() * 1000)
        path = "/v1.0/token?grant_type=1"
        sign = self._sign("", t, self._string_to_sign("GET", path))
        headers = {
            "client_id": self.access_id,
            "sign": sign,
            "t": str(t),
            "sign_method": "HMAC-SHA256",
        }
        response = self._session.get(f"{self.base_url}{path}", headers=headers, timeout=15)
        response.raise_for_status()
        data = response.json()
        if not data.get("success"):
            raise RuntimeError(f"Tuya token error: {data}")
        result = data["result"]
        self._token = result["access_token"]
        # Refresh one minute before actual expiry.
        self._token_expires = time.time() + int(result.get("expire_time", 7200)) - 60
        return self._token

    # ------------------------------------------------------------------
    # Device operations
    # ------------------------------------------------------------------
    def send_commands(self, device_id, commands):
        """commands: list of {"code": ..., "value": ...}"""
        return self._request(
            "POST", f"/v1.0/devices/{device_id}/commands", {"commands": commands}
        )

    def get_status(self, device_id):
        """Returns {code: value} for every data point of the device."""
        items = self._request("GET", f"/v1.0/devices/{device_id}/status") or []
        return {item["code"]: item["value"] for item in items}

    def get_functions(self, device_id):
        """Supported commands of a device (useful to fill devices.yaml)."""
        return self._request("GET", f"/v1.0/devices/{device_id}/functions")
