"""Use a disposable installation, local account directory and no Python on PATH."""
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path


@unittest.skipUnless(os.name == "nt", "Windows launcher")
class EmergencyActions(unittest.TestCase):
    def check_stop(self, action, stop):
        with tempfile.TemporaryDirectory(prefix="pip-launcher-") as folder:
            test = Path(folder)
            app = test / "Pip & test"
            root = test / "local" / "PipMarketLab"
            app.mkdir()
            root.mkdir(parents=True)
            shutil.copyfile(Path(__file__).resolve().parents[1] / "Pip.cmd", app / "Pip.cmd")
            (root / "wallet.json").write_text("no actual key")
            system = os.environ["SystemRoot"]
            result = subprocess.run(
                [str(Path(system) / "System32" / "cmd.exe"), "/d", "/c", "Pip.cmd", action],
                cwd=app, capture_output=True, timeout=10, text=True,
                env={"LOCALAPPDATA": str(root.parent), "SystemRoot": system, "PATH": str(app)})
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertTrue((app / "runtime" / "mainnet" / "DISARM").is_file())
            self.assertTrue((root / "DISARM").is_file())
            self.assertEqual((app / "runtime" / "mainnet" / "STOP").is_file(), stop)
            self.assertFalse((app / ".venv").exists())
            self.assertIn("may still settle", result.stdout)

    def test_no_python_or_dependencies_needed_to_request_stop(self):
        self.check_stop("disarm", False)

    def test_stop_monitor_also_disarms_the_signer(self):
        self.check_stop("stop", True)
