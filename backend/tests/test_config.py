import tempfile
import unittest
from pathlib import Path

from ai_dubbing_worker.config import AppConfig, AudioMixMode


class AppConfigTest(unittest.TestCase):
    def test_default_config_uses_expected_local_paths(self) -> None:
        with tempfile.TemporaryDirectory() as raw_tmp:
            tmp_path = Path(raw_tmp)
            config = AppConfig.from_project_root(tmp_path)

            self.assertEqual(config.paths.bin_dir, tmp_path / "bin")
            self.assertEqual(config.paths.models_dir, tmp_path / "models")
            self.assertEqual(config.paths.cache_dir, tmp_path / "cache")
            self.assertEqual(config.paths.output_dir, tmp_path / "output")
            self.assertEqual(config.default_source_language, "zh")
            self.assertEqual(config.default_target_language, "vi")
            self.assertIs(config.audio_mix_mode, AudioMixMode.MUTE_SOURCE)


if __name__ == "__main__":
    unittest.main()
