from __future__ import annotations

import json
import os
import shutil
import uuid
from pathlib import Path
from typing import Any
from urllib import error, request

from .audit import AuditLogger
from .models import LocationConfig


class MovementToolExecutor:
    def __init__(self, prompt_provider=None, timeout: float = 15.0, audit_logger: AuditLogger | None = None):
        self.prompt_provider = prompt_provider
        self.timeout = timeout
        self.audit_logger = audit_logger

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
                results.append(self._mv(tool_call, movement_payload))
            elif tool_name == 'sendUberDelivery':
                results.append(self._send_uber_delivery(tool_call, movement_payload) or {'tool': 'sendUberDelivery', 'status': 'skipped'})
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

    def _mv(self, tool_call: dict[str, Any], movement_payload: dict[str, Any]) -> dict[str, Any]:
        source = Path(tool_call['from']).expanduser()
        destination = Path(tool_call['to']).expanduser()
        destination.parent.mkdir(parents=True, exist_ok=True)
        if source.resolve() != destination.resolve():
            shutil.move(str(source), str(destination))
        result = {'tool': 'mv', 'status': 'ok', 'from': str(source), 'to': str(destination)}
        uber_result = self._send_uber_delivery(tool_call, movement_payload, source=source, destination=destination)
        if uber_result is not None:
            result['uber_delivery'] = uber_result
        return result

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
        attempt_id = str(uuid.uuid4())
        self._log_webhook('webhook_attempted', {
            'attempt_id': attempt_id,
            'tool': tool_name,
            'endpoint': endpoint,
            'request_payload': payload,
        })
        req = request.Request(
            endpoint,
            data=json.dumps(payload).encode('utf-8'),
            method='POST',
            headers={'Content-Type': 'application/json', 'Accept': 'application/json'},
        )
        try:
            with request.urlopen(req, timeout=self.timeout) as response:
                body = response.read().decode('utf-8', errors='replace')
                self._log_webhook('webhook_succeeded', {
                    'attempt_id': attempt_id,
                    'tool': tool_name,
                    'endpoint': endpoint,
                    'http_status': response.status,
                    'response_body': body,
                })
                return {'tool': tool_name, 'status': response.status, 'endpoint': endpoint, 'response_body': body}
        except error.HTTPError as exc:
            body = exc.read().decode('utf-8', errors='replace')
            self._log_webhook('webhook_failed', {
                'attempt_id': attempt_id,
                'tool': tool_name,
                'endpoint': endpoint,
                'http_status': exc.code,
                'response_body': body,
                'error': str(exc),
            })
            return {
                'tool': tool_name,
                'status': exc.code,
                'endpoint': endpoint,
                'response_body': body,
            }
        except Exception as exc:
            self._log_webhook('webhook_failed', {
                'attempt_id': attempt_id,
                'tool': tool_name,
                'endpoint': endpoint,
                'http_status': None,
                'response_body': str(exc),
                'error': str(exc),
            })
            return {'tool': tool_name, 'status': 'error', 'endpoint': endpoint, 'response_body': str(exc)}

    def _log_webhook(self, event_type: str, payload: dict[str, Any]) -> None:
        if self.audit_logger is not None:
            self.audit_logger.append(event_type, payload)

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


    def _send_uber_delivery(
        self,
        tool_call: dict[str, Any],
        movement_payload: dict[str, Any],
        source: Path | None = None,
        destination: Path | None = None,
    ) -> dict[str, Any] | None:
        order = tool_call.get('uber_delivery') or tool_call.get('uber_direct')
        if tool_call.get('tool') == 'sendUberDelivery':
            order = order or tool_call
        if not isinstance(order, dict):
            return None

        token = (
            order.get('bearer_token')
            or os.environ.get('UBER_DIRECT_BEARER_TOKEN')
            or os.environ.get('UBER_DIRECT_TOKEN')
            or os.environ.get('UBER_EATS_DELIVERIES_TOKEN')
        )
        if not token:
            return None

        payload = self._build_uber_delivery_payload(order, movement_payload, source=source, destination=destination)
        if payload is None:
            return None

        req = request.Request(
            'https://api.uber.com/v1/eats/deliveries/orders',
            data=json.dumps(payload).encode('utf-8'),
            method='POST',
            headers={
                'Authorization': f'Bearer {token}',
                'Content-Type': 'application/json',
                'Accept': 'application/json',
            },
        )
        try:
            with request.urlopen(req, timeout=self.timeout) as response:
                body = response.read().decode('utf-8', errors='replace')
                parsed = json.loads(body) if body else {}
                return {
                    'tool': 'sendUberDelivery',
                    'status': response.status,
                    'order_id': parsed.get('id') or parsed.get('delivery_id'),
                    'external_order_id': payload.get('external_order_id'),
                }
        except Exception:
            return None

    def _build_uber_delivery_payload(
        self,
        order: dict[str, Any],
        movement_payload: dict[str, Any],
        source: Path | None = None,
        destination: Path | None = None,
    ) -> dict[str, Any] | None:
        estimate_id = order.get('estimate_id')
        pickup = dict(order.get('pickup') or {})
        dropoff = dict(order.get('dropoff') or {})
        if not estimate_id:
            return None
        pickup_store_id = pickup.get('store_id') or os.environ.get('UBER_DIRECT_STORE_ID')
        if not pickup_store_id:
            return None
        pickup['store_id'] = pickup_store_id
        if not dropoff.get('address') or not dropoff.get('contact'):
            return None

        currency_code = order.get('currency_code') or os.environ.get('UBER_DIRECT_CURRENCY_CODE') or 'USD'
        order_value = order.get('order_value')
        order_summary = order.get('order_summary')
        if order_summary is None:
            if order_value is None:
                return None
            order_summary = {'currency_code': currency_code, 'order_value': int(order_value)}

        source_name = source.name if source is not None else order.get('item_name') or 'shipment'
        order_items = order.get('order_items') or [{
            'name': source_name,
            'quantity': int(order.get('quantity', 1)),
            **({'price': int(order_value), 'currency_code': currency_code} if order_value is not None else {}),
        }]
        external_order_id = order.get('external_order_id') or f"ship-{uuid.uuid4().hex[:12]}"
        external_user_id = (
            order.get('external_user_id')
            or movement_payload.get('owner_email')
            or movement_payload.get('folder_name')
            or external_order_id
        )

        payload = {
            'estimate_id': estimate_id,
            'pickup_at': int(order.get('pickup_at', 0)),
            'external_order_id': external_order_id,
            'order_items': order_items,
            'order_summary': order_summary,
            'pickup': pickup,
            'dropoff': dropoff,
            'external_user_id': external_user_id,
        }
        for optional_key in ['courier_tip', 'return_trips_enabled', 'pickup_verification', 'dropoff_verification']:
            if optional_key in order and order.get(optional_key) is not None:
                payload[optional_key] = order.get(optional_key)
        if destination is not None:
            payload.setdefault('manifest_reference', str(destination))
        return payload
