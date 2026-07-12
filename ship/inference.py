from __future__ import annotations

import base64
import json
import mimetypes
import os
from pathlib import Path
from typing import Any
from urllib import error, request

from .shipfile import ShipDocument, build_ship_context_text, find_matching_ship


AVAILABLE_TOOLS = ['mv', 'sendUberDelivery', 'sendWhatsapp', 'sendEmail', 'makeCall', 'showToast']


class InventoryInferenceClient:
    def __init__(self, api_key: str | None = None, model: str | None = None, timeout: float = 45.0):
        self.api_key = api_key or os.environ.get('HERMES_PORTAL_API_KEY')
        self.model = model or os.environ.get('SHIP_VISION_MODEL') or os.environ.get('CP_VISION_MODEL') or 'anthropic/claude-sonnet-5'
        self.timeout = timeout
        self.endpoint = 'https://inference-api.nousresearch.com/v1/chat/completions'

    def classify(self, image_path: Path, folder_name: str, location: str, ship_context: str = '') -> dict[str, Any]:
        if not self.api_key:
            return {'status': 'skipped', 'reason': 'missing HERMES_PORTAL_API_KEY', 'model': self.model}
        mime_type, _ = mimetypes.guess_type(str(image_path))
        mime_type = mime_type or 'image/jpeg'
        encoded = base64.b64encode(image_path.read_bytes()).decode('ascii')
        data_url = f'data:{mime_type};base64,{encoded}'
        prompt = (
            'Identify the inventory item shown in this image. '
            'Return strict JSON with keys inventory_name, confidence, category, and notes. '
            f'Context folder={folder_name} location={location}.'
        )
        if ship_context:
            prompt += f' ship_context={ship_context[:8000]}'
        payload = {
            'model': self.model,
            'stream': False,
            'messages': [{
                'role': 'user',
                'content': [
                    {'type': 'text', 'text': prompt},
                    {'type': 'image_url', 'image_url': {'url': data_url}},
                ],
            }],
        }
        raw = self._post(payload)
        if 'error' in raw:
            return raw
        try:
            content = raw['choices'][0]['message']['content']
        except Exception:
            return {'status': 'error', 'reason': 'unexpected response shape', 'raw': raw, 'model': self.model}
        try:
            parsed: Any = json.loads(content)
        except Exception:
            parsed = {'raw_text': content}
        return {'status': 'ok', 'model': self.model, 'result': parsed, 'raw': raw}

    def plan_move(
        self,
        file_path: Path,
        source_folder: str | None,
        source_location: str | None,
        ship_documents: list[ShipDocument],
        movement_message: str,
        requested_destination: Path | None = None,
        inventory_inference=None,
    ) -> dict[str, Any]:
        if not self.api_key:
            return self._heuristic_plan(
                file_path=file_path,
                ship_documents=ship_documents,
                movement_message=movement_message,
                requested_destination=requested_destination,
            )

        ship_context = build_ship_context_text(ship_documents)
        prompt = {
            'movement_message': movement_message,
            'file_path': str(file_path),
            'source_folder': source_folder,
            'source_location': source_location,
            'requested_destination': str(requested_destination) if requested_destination else None,
            'inventory_inference': inventory_inference,
            'ship_documents': [document.to_dict() for document in ship_documents],
            'instructions': {
                'return_format': 'strict JSON',
                'allowed_tools': AVAILABLE_TOOLS,
            },
            'ship_context': ship_context,
        }
        payload = {
            'model': self.model,
            'stream': False,
            'messages': [{'role': 'user', 'content': json.dumps(prompt)}],
        }
        raw = self._post(payload)
        if 'error' in raw:
            return self._heuristic_plan(
                file_path=file_path,
                ship_documents=ship_documents,
                movement_message=movement_message,
                requested_destination=requested_destination,
                upstream_error=raw,
            )
        try:
            content = raw['choices'][0]['message']['content']
            parsed = json.loads(content)
        except Exception:
            return self._heuristic_plan(
                file_path=file_path,
                ship_documents=ship_documents,
                movement_message=movement_message,
                requested_destination=requested_destination,
                upstream_error={'status': 'error', 'reason': 'invalid plan response', 'raw': raw},
            )
        parsed.setdefault('status', 'ok')
        parsed.setdefault('ship_contexts', [document.to_dict() for document in ship_documents])
        parsed.setdefault('available_tools', AVAILABLE_TOOLS)
        return parsed

    def _heuristic_plan(
        self,
        file_path: Path,
        ship_documents: list[ShipDocument],
        movement_message: str,
        requested_destination: Path | None = None,
        upstream_error: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        matching_ship = find_matching_ship(ship_documents, file_path.name, requested_destination=requested_destination)
        destination = requested_destination or (Path(matching_ship.path).parent / file_path.name if matching_ship else file_path)
        tools = []
        if destination.resolve() != file_path.resolve():
            tools.append({'tool': 'mv', 'from': str(file_path), 'to': str(destination), 'reason': 'ship.md inventory match'})
        tools.append({'tool': 'showToast', 'title': 'ship.md move', 'message': movement_message})
        if matching_ship and matching_ship.emails:
            tools.append({'tool': 'sendEmail', 'message': movement_message, 'contacts': matching_ship.emails})
        if matching_ship and matching_ship.whatsapps:
            tools.append({'tool': 'sendWhatsapp', 'message': movement_message, 'contacts': matching_ship.whatsapps})
        if matching_ship and matching_ship.calls:
            tools.append({'tool': 'makeCall', 'message': movement_message, 'contacts': matching_ship.calls})
        result = {
            'status': 'heuristic',
            'tools': tools,
            'available_tools': AVAILABLE_TOOLS,
            'ship_contexts': [document.to_dict() for document in ship_documents],
        }
        if matching_ship is not None:
            result['chosen_ship_path'] = matching_ship.path
        if upstream_error is not None:
            result['upstream_error'] = upstream_error
        return result

    def _post(self, payload: dict[str, Any]) -> dict[str, Any]:
        req = request.Request(
            self.endpoint,
            data=json.dumps(payload).encode('utf-8'),
            method='POST',
            headers={
                'Authorization': f'Bearer {self.api_key}',
                'Content-Type': 'application/json',
                'Accept': 'application/json',
            },
        )
        try:
            with request.urlopen(req, timeout=self.timeout) as response:
                return json.loads(response.read().decode('utf-8'))
        except error.HTTPError as exc:
            body = exc.read().decode('utf-8', errors='replace')
            return {'error': {'status': exc.code, 'body': body, 'model': self.model}}
        except Exception as exc:
            return {'error': {'status': 'error', 'body': str(exc), 'model': self.model}}
