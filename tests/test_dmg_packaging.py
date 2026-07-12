from __future__ import annotations

import subprocess
import unittest
from pathlib import Path


class DmgPackagingTests(unittest.TestCase):
    def test_build_script_mentions_dmg_output_and_hdiutil(self):
        text = Path('build_macos_installer.py').read_text()
        self.assertIn('ship-md-installer.dmg', text)
        self.assertIn('hdiutil', text)
        self.assertIn('DMG_VOLUME_NAME', text)
        self.assertIn('Open Installer.command', text)
        self.assertIn('README.txt', text)

    def test_readme_mentions_dmg_artifact(self):
        text = Path('README.md').read_text()
        self.assertIn('ship-md-installer.dmg', text)
        self.assertIn('Open Installer.command', text)
        self.assertIn('README.txt', text)

    def test_dmg_helper_template_exists_and_is_shell_valid(self):
        path = Path('scripts/open-installer.command')
        self.assertTrue(path.exists())
        proc = subprocess.run(['bash', '-n', str(path)], capture_output=True, text=True)
        self.assertEqual(proc.returncode, 0, proc.stderr)

    def test_helper_mentions_legacy_receipt_cleanup(self):
        helper = Path('scripts/open-installer.command').read_text()
        self.assertIn('com.aigrantsindia.shipmd.pkg', helper)
        self.assertIn('with administrator privileges', helper)

    def test_reinstall_helper_prefers_dmg_when_available(self):
        helper = Path('scripts/reinstall-ship-md.command').read_text()
        self.assertIn('ship-md-installer.dmg', helper)
        self.assertIn('Open Installer.command', helper)
        self.assertIn('hdiutil attach', helper)
        self.assertIn('cleanup_dmg_mounts', helper)
        self.assertIn('awk -F', helper)

    def test_dmg_readme_template_exists(self):
        path = Path('assets/dmg-readme.txt')
        self.assertTrue(path.exists())
        text = path.read_text()
        self.assertIn('ship-md-installer.pkg', text)
        self.assertIn('Open Installer.command', text)


if __name__ == '__main__':
    unittest.main()
