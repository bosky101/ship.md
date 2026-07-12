from __future__ import annotations

import unittest
from pathlib import Path


class DmgPackagingTests(unittest.TestCase):
    def test_build_script_mentions_dmg_output_and_hdiutil(self):
        text = Path('build_macos_installer.py').read_text()
        self.assertIn('ship-md-installer.dmg', text)
        self.assertIn('hdiutil', text)
        self.assertIn('DMG_VOLUME_NAME', text)

    def test_readme_mentions_dmg_artifact(self):
        text = Path('README.md').read_text()
        self.assertIn('ship-md-installer.dmg', text)


if __name__ == '__main__':
    unittest.main()
