import tempfile
import unittest
from pathlib import Path

from tools.rvc_webui_infer import build_infer_cli_command


class RvcWebuiInferScriptTest(unittest.TestCase):
    def test_build_infer_cli_command_reports_missing_webui_engine(self) -> None:
        with tempfile.TemporaryDirectory() as raw_tmp:
            missing_webui = Path(raw_tmp) / "missing"

            with self.assertRaisesRegex(FileNotFoundError, "RVC WebUI engine not found"):
                build_infer_cli_command(
                    rvc_webui_dir=missing_webui,
                    input_audio=Path("in.wav"),
                    output_audio=Path("out.wav"),
                    model_path=Path("voice.pth"),
                    index_path=Path("voice.index"),
                    f0_up_key=0,
                    f0_method="rmvpe",
                    index_rate=0.75,
                    device="cpu",
                    is_half=False,
                )

    def test_build_infer_cli_command_targets_current_rvc_cli_and_model_name(self) -> None:
        with tempfile.TemporaryDirectory() as raw_tmp:
            root = Path(raw_tmp)
            webui_dir = root / "webui"
            infer_cli = webui_dir / "tools" / "infer_cli.py"
            model = root / "v1.pth"
            index = root / "v1.index"
            infer_cli.parent.mkdir(parents=True)
            infer_cli.write_text("# cli", encoding="utf-8")
            model.write_bytes(b"model")
            index.write_bytes(b"index")

            command = build_infer_cli_command(
                rvc_webui_dir=webui_dir,
                input_audio=Path("in.wav"),
                output_audio=Path("out.wav"),
                model_path=model,
                index_path=index,
                f0_up_key=0,
                f0_method="rmvpe",
                index_rate=0.75,
                device="cpu",
                is_half=False,
            )

        self.assertTrue(Path(command[1]).is_absolute())
        self.assertIn("--model_name", command)
        self.assertIn("v1.pth", command)
        self.assertTrue(Path(command[command.index("--input_path") + 1]).is_absolute())


if __name__ == "__main__":
    unittest.main()
