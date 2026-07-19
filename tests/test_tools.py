from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from ship.tools import MovementToolExecutor


class _FakeResponse:
    def __init__(self, status: int, payload: dict):
        self.status = status
        self._payload = payload

    def read(self):
        return json.dumps(self._payload).encode('utf-8')

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False


class MovementToolExecutorTests(unittest.TestCase):
    def setUp(self):
        self.executor = MovementToolExecutor(timeout=0.1)
        self.movement_payload = {'folder_name': 'incoming', 'owner_email': 'owner@example.com'}
        self.uber_delivery = {
            'estimate_id': 'est_123',
            'pickup': {'store_id': 'store_123'},
            'dropoff': {
                'address': {'formatted_address': '1 Market St, San Francisco, CA 94105'},
                'contact': {'first_name': 'A', 'last_name': 'B', 'phone': '+14155550123'},
            },
            'order_value': 1500,
            'currency_code': 'USD',
        }

    def test_mv_silently_ignores_uber_failures(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / 'from.txt'
            destination = Path(tmp) / 'nested' / 'to.txt'
            source.write_text('payload', encoding='utf-8')
            tool_call = {
                'tool': 'mv',
                'from': str(source),
                'to': str(destination),
                'uber_delivery': self.uber_delivery,
            }
            with mock.patch.dict('os.environ', {'UBER_DIRECT_BEARER_TOKEN': 'token'}, clear=False):
                with mock.patch('ship.tools.request.urlopen', side_effect=RuntimeError('network down')):
                    result = self.executor.execute([tool_call], None, self.movement_payload)
            self.assertTrue(destination.exists())
            self.assertEqual(result[0]['tool'], 'mv')
            self.assertEqual(result[0]['status'], 'ok')
            self.assertNotIn('uber_delivery', result[0])

    def test_send_uber_delivery_returns_success_when_api_accepts(self):
        tool_call = {
            'tool': 'sendUberDelivery',
            'uber_delivery': {
                **self.uber_delivery,
                'external_order_id': 'merchant_order_12345',
                'external_user_id': 'user_42',
                'order_items': [{'name': 'box', 'quantity': 1, 'price': 1500, 'currency_code': 'USD'}],
                'order_summary': {'currency_code': 'USD', 'order_value': 1500},
            },
        }
        with mock.patch.dict('os.environ', {'UBER_DIRECT_BEARER_TOKEN': 'token'}, clear=False):
            with mock.patch('ship.tools.request.urlopen', return_value=_FakeResponse(200, {'id': 'delivery_abc'})):
                result = self.executor.execute([tool_call], None, self.movement_payload)
        self.assertEqual(result[0]['tool'], 'sendUberDelivery')
        self.assertEqual(result[0]['status'], 200)
        self.assertEqual(result[0]['order_id'], 'delivery_abc')
        self.assertEqual(result[0]['external_order_id'], 'merchant_order_12345')


class InventoryInferenceClientToolListTests(unittest.TestCase):
    def test_heuristic_plan_exposes_uber_in_available_tools(self):
        from ship.inference import InventoryInferenceClient

        client = InventoryInferenceClient(api_key=None)
        result = client.plan_move(
            file_path=Path('/tmp/example.txt'),
            source_folder='incoming',
            source_location='mumbai',
            ship_documents=[],
            movement_message='move example',
        )
        self.assertIn('available_tools', result)
        self.assertIn('sendUberDelivery', result['available_tools'])


if __name__ == '__main__':
    unittest.main()
