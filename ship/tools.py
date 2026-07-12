from __future__ import annotations

import json
import shutil
from pathlib import Path
from typing import Any
from urllib import error, request

from .models import LocationConfig


class MovementToolExecutor:
    def __init__(self, prompt_provider=None, timeout: float = 15.0):
        self.prompt_provider = prompt_provider
        self.timeout = timeout

    def execute(
        self,
        tool_calls: list[dict[str, Any]],
        location_cfg: LocationConfig | None,
        movement_payload: dict[str, Any],
        ship_document=None,
    ) -> list[dict[str, Any]]:
        results: list[dict[str, Any]] = []
        for tool_call in tool_calls:
            tool_name = tool_call.get('tool')
            if tool_name == 'mv':
                results.append(self._mv(tool_call))
            elif tool_name == 'showToast':
                results.append(self._show_toast(tool_call))
            elif tool_name == 'sendEmail':
                results.append(self._notify_endpoint('sendEmail', tool_call, location_cfg, movement_payload, ship_document))
            elif tool_name == 'sendWhatsapp':
                results.append(self._notify_endpoint('sendWhatsapp', tool_call, location_cfg, movement_payload, ship_document))
            elif tool_name == 'makeCall':
                results.append(self._notify_endpoint('makeCall', tool_call, location_cfg, movement_payload, ship_document))
            else:
                results.append({'tool': tool_name or 'unknown', 'status': 'skipped', 'reason': 'unsupported tool'})
        return results

    def _mv(self, tool_call: dict[str, Any]) -> dict[str, Any]:
        source = Path(tool_call['from']).expanduser()
        destination = Path(tool_call['to']).expanduser()
        destination.parent.mkdir(parents=True, exist_ok=True)
        if source.resolve() != destination.resolve():
            shutil.move(str(source), str(destination))
        return {'tool': 'mv', 'status': 'ok', 'from': str(source), 'to': str(destination)}

    def _show_toast(self, tool_call: dict[str, Any]) -> dict[str, Any]:
        title = tool_call.get('title', 'ship.md move')
        message = tool_call.get('message', '')
        if self.prompt_provider is not None:
            self.prompt_provider.notify_local(title, message)
        return {'tool': 'showToast', 'status': 'ok', 'title': title, 'message': message}

    def _notify_endpoint(
        self,
        tool_name: str,
        tool_call: dict[str, Any],
        location_cfg: LocationConfig | None,
        movement_payload: dict[str, Any],
        ship_document,
    ) -> dict[str, Any]:
        endpoint = tool_call.get('endpoint') or self._resolve_endpoint(tool_name, location_cfg)
        payload = {
            'tool': tool_name,
            'message': tool_call.get('message'),
            'contacts': tool_call.get('contacts', []),
            'movement': movement_payload,
            'ship': ship_document.to_dict() if ship_document is not None else None,
        }
        if not endpoint:
            return {'tool': tool_name, 'status': 'skipped', 'reason': 'no endpoint configured', 'payload': payload}
        req = request.Request(
            endpoint,
            data=json.dumps(payload).encode('utf-8'),
            method='POST',
            headers={'Content-Type': 'application/json', 'Accept': 'application/json'},
        )
        try:
            with request.urlopen(req, timeout=self.timeout) as response:
                body = response.read().decode('utf-8', errors='replace')
                return {'tool': tool_name, 'status': response.status, 'endpoint': endpoint, 'response_body': body}
        except error.HTTPError as exc:
            return {
                'tool': tool_name,
                'status': exc.code,
                'endpoint': endpoint,
                'response_body': exc.read().decode('utf-8', errors='replace'),
            }
        except Exception as exc:
            return {'tool': tool_name, 'status': 'error', 'endpoint': endpoint, 'response_body': str(exc)}

    @staticmethod
    def _resolve_endpoint(tool_name: str, location_cfg: LocationConfig | None) -> str | None:
        if location_cfg is None:
            return None
        if tool_name == 'sendEmail':
            return location_cfg.email_endpoint
        if tool_name == 'sendWhatsapp':
            return location_cfg.whatsapp_endpoint
        if tool_name == 'makeCall':
            return location_cfg.call_endpoint
        return None
