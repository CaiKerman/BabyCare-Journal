"""Exercise the installer without spending network or Actions resources."""
import os
import subprocess
import sys
import unittest
from unittest.mock import patch

from scripts import install_runtime as installer


class InstallerTests(unittest.TestCase):
    def simulate(self, exit_codes):
        returns = [subprocess.CompletedProcess([], code) for code in exit_codes]
        with patch.object(installer.subprocess, "run", side_effect=returns) as run:
            with patch.object(installer.sys, "version_info", (3, 12, 0)):
                result = installer.install_runtime()
            return result, run.call_args_list

    def test_existing_environment_never_uses_index(self):
        code, calls = self.simulate([0])
        self.assertEqual(code, 0)
        self.assertEqual(len(calls), 1)
        self.assertIn("--no-index", calls[0].args[0])
        self.assertEqual(calls[0].args[0][0], sys.executable)

    def test_configured_index_succeeds(self):
        code, calls = self.simulate([1, 0])
        self.assertEqual(code, 0)
        self.assertEqual(len(calls), 2)
        self.assertNotIn("env", calls[1].kwargs)
        self.assertNotIn("--index-url", calls[1].args[0])

    def test_mirror_failure_uses_only_official_index(self):
        with patch.dict(os.environ, {"PIP_INDEX_URL": "https://mirror.invalid/simple",
                                     "PIP_EXTRA_INDEX_URL": "https://other.invalid/simple",
                                     "PIP_NO_INDEX": "1", "PIP_TRUSTED_HOST": "pypi.org",
                                     "PIP_CONFIG_FILE": "custom.ini", "HTTPS_PROXY": "http://proxy.invalid:8080"}):
            code, calls = self.simulate([1, 1, 0])
            self.assertEqual(os.environ["PIP_CONFIG_FILE"], "custom.ini")
        self.assertEqual(code, 0)
        self.assertEqual(len(calls), 3)
        cmd, env = calls[-1].args[0], calls[-1].kwargs["env"]
        self.assertEqual(cmd[-2:], ["--index-url", "https://pypi.org/simple"])
        self.assertEqual(env["PIP_CONFIG_FILE"], os.devnull)
        self.assertEqual(env["HTTPS_PROXY"], "http://proxy.invalid:8080")
        for key in ("PIP_INDEX_URL", "PIP_EXTRA_INDEX_URL", "PIP_NO_INDEX", "PIP_TRUSTED_HOST"):
            self.assertNotIn(key, env)
        self.assertNotIn("--trusted-host", cmd)

    def test_both_indexes_fail(self):
        code, calls = self.simulate([1, 1, 2])
        self.assertEqual(code, 2)
        self.assertEqual(len(calls), 3)

    def test_wrong_python_rejected_before_install(self):
        with patch.object(installer.sys, "version_info", (3, 14, 0)), patch.object(installer.subprocess, "run") as run:
            self.assertNotEqual(installer.install_runtime(), 0)
            run.assert_not_called()
