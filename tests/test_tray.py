from __future__ import annotations

import unittest
from unittest.mock import patch

from ship.tray import _open_url


class TrayTests(unittest.TestCase):
    def test_open_url_uses_macos_open(self):
        with patch('ship.tray.subprocess.run') as run_mock:
            _open_url('https://x.com/boskykode')

        run_mock.assert_called_once_with(['open', 'https://x.com/boskykode'], check=False)


if __name__ == '__main__':
    unittest.main()
