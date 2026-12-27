import os
import unittest
from unittest.mock import patch

import dev_merge as m

BASE = '[project]\ndependencies=[]\n[dependency-groups]\ndev=["pytest>=8.0"]\n'


class Patches(unittest.TestCase):
    def test_patch(self):
        self.assertTrue(m.patch(BASE, BASE.replace("8.0", "8.0.2")))
        for value in ["8.0", "9.0.1", "8.1.1", "8.0.1a1", "8.0.1, <9"]:
            self.assertFalse(m.patch(BASE, BASE.replace("8.0", value)))

    def test_mixed(self):
        changed = BASE.replace("8.0", "8.0.2")
        for value in [
            changed.replace("pytest", "ruff"),
            changed.replace(">=", "=="),
            changed.replace("[]", '["x"]'),
            changed + 'other=["x"]',
        ]:
            self.assertFalse(m.patch(BASE, value))

    def test_write_guard(self):
        for enabled, checks, count in [("false", [True], 1), ("true", [True, False], 1), ("true", [True, True], 2)]:
            with (
                patch.dict(os.environ, APPLY=enabled),
                patch.object(m, "api", side_effect=[[{"number": 4, "head": {"sha": "a"}}], {"merged": True}]) as api,
                patch.object(m, "candidate", return_value=True),
                patch.object(m, "ready", side_effect=checks),
            ):
                m.main()
                self.assertEqual(api.call_count, count)
                if count == 2:
                    self.assertIn("sha=a", api.call_args.args)
