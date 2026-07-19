from __future__ import annotations

import unittest

from ship.assets import app_icon_path, app_icon_png_path, tray_icon_path


class AssetTests(unittest.TestCase):
    def test_icon_assets_exist(self):
        self.assertTrue(app_icon_path().exists())
        self.assertTrue(app_icon_png_path().exists())
        self.assertTrue(tray_icon_path().exists())

    def test_icon_assets_live_inside_ship_assets(self):
        self.assertEqual(app_icon_path().parent.name, 'assets')
        self.assertEqual(app_icon_png_path().parent.name, 'assets')
        self.assertEqual(tray_icon_path().parent.name, 'assets')


if __name__ == '__main__':
    unittest.main()
