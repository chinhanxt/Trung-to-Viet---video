from __future__ import annotations

import os
import unittest
from unittest.mock import patch

from ai_dubbing_worker.gui import linux_qt_prerequisite_error, resolve_gui_backend


class GuiLauncherTest(unittest.TestCase):
    def test_defaults_to_qt_backend(self) -> None:
        with patch.dict(os.environ, {}, clear=True):
            self.assertEqual(resolve_gui_backend(), "qt")

    def test_can_force_tk_backend_for_fallback(self) -> None:
        with patch.dict(os.environ, {"AI_DUBBING_GUI": "tk"}, clear=True):
            self.assertEqual(resolve_gui_backend(), "tk")

    def test_linux_qt_prerequisite_error_mentions_xcb_cursor(self) -> None:
        with patch("platform.system", return_value="Linux"), patch(
            "ctypes.util.find_library", return_value=None
        ):
            self.assertIn("libxcb-cursor0", linux_qt_prerequisite_error())


if __name__ == "__main__":
    unittest.main()
