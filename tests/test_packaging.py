from __future__ import annotations

import subprocess
import unittest
from pathlib import Path


class PackagingScriptTests(unittest.TestCase):
    def test_uninstaller_template_exists_and_is_shell_valid(self):
        path = Path('scripts/uninstall-ship-md.command')
        self.assertTrue(path.exists())
        proc = subprocess.run(['bash', '-n', str(path)], capture_output=True, text=True)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn('/ship/.ship', path.read_text())

    def test_build_script_mentions_uninstaller_outputs(self):
        text = Path('build_macos_installer.py').read_text()
        self.assertIn('Uninstall ship.md.command', text)
        self.assertIn('--root', text)
        self.assertIn('pkgroot', text)
        self.assertIn('ship-md-installer.dmg', text)
        self.assertIn('hdiutil', text)


if __name__ == '__main__':
    unittest.main()
