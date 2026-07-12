from __future__ import annotations

import json
from typing import Any
from urllib import request, error

from .models import LocationConfig


class NotificationDispatcher:
    def __init__(self, prompt_provider=None, timeout: float = 15.0):
        self.prompt_provider = prompt_provider
        self.timeout = timeout

    def dispatch(self, audit_event: dict[str, Any], location_cfg: LocationConfig | None) -> list[dict[str, Any]]:
        payload = audit_event['payload']
        title = f"CP file observed in {payload['folder_name']}"
        message = f"{payload['file_name']} -> {payload['location']}"
        if self.prompt_provider is not None:
            self.prompt_provider.notify_local(title, message)
        if location_cfg is None:
            return []
        subscriber_payload = [subscriber.to_dict() for subscriber in location_cfg.subscribers]
        event_payload = {'audit_event': audit_event, 'location': location_cfg.name, 'subscribers': subscriber_payload}
        results: list[dict[str, Any]] = []
        if location_cfg.email_endpoint:
            results.append(self._post(location_cfg.email_endpoint, 'email', event_payload))
        if location_cfg.whatsapp_endpoint:
            results.append(self._post(location_cfg.whatsapp_endpoint, 'whatsapp', event_payload))
        return results

    def _post(self, endpoint: str, channel: str, payload: dict[str, Any]) -> dict[str, Any]:
        req = request.Request(
            endpoint,
            data=json.dumps(payload).encode('utf-8'),
            method='POST',
            headers={'Content-Type': 'application/json', 'Accept': 'application/json'},
        )
        try:
            with request.urlopen(req, timeout=self.timeout) as response:
                body = response.read().decode('utf-8', errors='replace')
                return {'channel': channel, 'endpoint': endpoint, 'status': response.status, 'response_body': body}
        except error.HTTPError as exc:
            return {
                'channel': channel,
                'endpoint': endpoint,
                'status': exc.code,
                'response_body': exc.read().decode('utf-8', errors='replace'),
            }
        except Exception as exc:  # noqa: BLE001
            return {'channel': channel, 'endpoint': endpoint, 'status': 'error', 'response_body': str(exc)}
