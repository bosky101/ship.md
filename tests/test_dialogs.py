from __future__ import annotations

import unittest
from unittest.mock import patch

from ship.dialogs import MacPromptProvider


class MacPromptProviderTests(unittest.TestCase):
    def test_notify_local_uses_utf8_decoding(self):
        provider = MacPromptProvider()
        with patch('ship.dialogs.subprocess.run') as run_mock:
            provider.notify_local('ship.md moved', 'bike.txt: home → office')
        _, kwargs = run_mock.call_args
        self.assertTrue(kwargs.get('text'))
        self.assertEqual(kwargs.get('encoding'), 'utf-8')
        self.assertEqual(kwargs.get('errors'), 'replace')

    def test_ask_text_uses_utf8_decoding(self):
        provider = MacPromptProvider()
        with patch('ship.dialogs.subprocess.run') as run_mock:
            run_mock.return_value.returncode = 0
            run_mock.return_value.stdout = 'warehouse\n'
            result = provider.ask_text('title', 'prompt')
        self.assertEqual(result, 'warehouse')
        _, kwargs = run_mock.call_args
        self.assertTrue(kwargs.get('text'))
        self.assertEqual(kwargs.get('encoding'), 'utf-8')
        self.assertEqual(kwargs.get('errors'), 'replace')


if __name__ == '__main__':
    unittest.main()
