import os
import sys
import tempfile
import unittest
from pathlib import Path

from ai_dubbing_worker.steps.rvc import LocalRvcRequest, run_local_rvc


class LocalRvcStepTest(unittest.TestCase):
    def test_run_local_rvc_invokes_command_template_and_requires_output(self) -> None:
        with tempfile.TemporaryDirectory() as raw_tmp:
            tmp_path = Path(raw_tmp)
            input_audio = tmp_path / "input.wav"
            output_audio = tmp_path / "output.wav"
            model_path = tmp_path / "voice.pth"
            index_path = tmp_path / "voice.index"
            command_log = tmp_path / "command.txt"
            input_audio.write_bytes(b"input")
            model_path.write_bytes(b"model")
            index_path.write_bytes(b"index")

            result = run_local_rvc(
                LocalRvcRequest(
                    input_audio=input_audio,
                    output_audio=output_audio,
                    voice="mien_nam_ke_chuyen",
                    model_path=model_path,
                    index_path=index_path,
                    command_template=[
                        sys.executable,
                        "-c",
                        (
                            "from pathlib import Path; import sys; "
                            "Path(sys.argv[1]).write_text(' '.join(sys.argv[1:]), encoding='utf-8'); "
                            "Path(sys.argv[4]).write_bytes(Path(sys.argv[3]).read_bytes() + b'-rvc')"
                        ),
                        str(command_log),
                        "{voice}",
                        "{input}",
                        "{output}",
                        "{model}",
                        "{index}",
                        "{device}",
                    ],
                    device="cuda:0",
                )
            )

            self.assertEqual(result, output_audio)
            self.assertEqual(output_audio.read_bytes(), b"input-rvc")
            command_text = command_log.read_text(encoding="utf-8")
            self.assertIn("mien_nam_ke_chuyen", command_text)
            self.assertIn(os.fspath(model_path), command_text)
            self.assertIn(os.fspath(index_path), command_text)
            self.assertIn("cuda:0", command_text)


if __name__ == "__main__":
    unittest.main()
