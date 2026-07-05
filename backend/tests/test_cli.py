import unittest
from pathlib import Path

from ai_dubbing_worker.cli import default_asr_compute_type, default_rvc_command_template


class CliTest(unittest.TestCase):
    def test_default_rvc_command_template_uses_bundled_webui_wrapper(self) -> None:
        project_root = Path("/project")

        result = default_rvc_command_template(project_root, python_bin=Path("/python"))

        self.assertEqual(result[0], "/python")
        self.assertEqual(result[1], "/project/tools/rvc_webui_infer.py")
        self.assertIn("--rvc-webui-dir", result)
        self.assertIn("/project/tools/Retrieval-based-Voice-Conversion-WebUI", result)
        self.assertIn("{input}", result)
        self.assertIn("{output}", result)
        self.assertIn("{model}", result)
        self.assertIn("{index}", result)
        self.assertIn("--device", result)
        self.assertIn("{device}", result)

    def test_default_asr_compute_type_uses_low_vram_mode_on_cuda(self) -> None:
        self.assertEqual(default_asr_compute_type("cuda"), "int8_float16")
        self.assertEqual(default_asr_compute_type("cpu"), "int8")


if __name__ == "__main__":
    unittest.main()
