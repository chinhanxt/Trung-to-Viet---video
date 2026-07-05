import unittest
from pathlib import Path
from unittest.mock import patch

from ai_dubbing_worker.config import AudioMixMode
from ai_dubbing_worker.steps.render import RenderRequest, render_dubbed_video


class RenderStepTest(unittest.TestCase):
    def test_render_dubbed_video_outputs_webview_playable_h264_mp4(self) -> None:
        commands = []

        def fake_run(command):
            commands.append(command)

        with patch("ai_dubbing_worker.steps.render._resolve_executable", return_value=Path("ffmpeg")):
            with patch("ai_dubbing_worker.steps.render._run", side_effect=fake_run):
                render_dubbed_video(
                    RenderRequest(
                        input_video=Path("input.mkv"),
                        dubbed_audio=Path("dub.wav"),
                        output_video=Path("out.mp4"),
                        audio_mix_mode=AudioMixMode.MUTE_SOURCE,
                    )
                )

        command = commands[0]
        self.assertIn("libx264", command)
        self.assertIn("yuv420p", command)
        self.assertIn("aac", command)
        self.assertNotIn("-shortest", command)

    def test_render_dubbed_video_uses_sidechain_for_auto_ducking(self) -> None:
        commands = []

        def fake_run(command):
            commands.append(command)

        with patch("ai_dubbing_worker.steps.render._resolve_executable", return_value=Path("ffmpeg")):
            with patch("ai_dubbing_worker.steps.render._run", side_effect=fake_run):
                render_dubbed_video(
                    RenderRequest(
                        input_video=Path("input.mp4"),
                        dubbed_audio=Path("dub.wav"),
                        output_video=Path("out.mp4"),
                        audio_mix_mode=AudioMixMode.DUCK_SOURCE,
                        source_volume=0.2,
                        dubbed_volume=1.1,
                        auto_ducking=True,
                    )
                )

        command = commands[0]
        filter_complex = command[command.index("-filter_complex") + 1]
        self.assertIn("sidechaincompress", filter_complex)
        self.assertIn("[1:a]volume=1.1[voice]", filter_complex)
        self.assertIn("[ducked]volume=0.2[ducked_bg]", filter_complex)

    def test_render_dubbed_video_speeds_up_silent_ranges(self) -> None:
        commands = []

        def fake_run(command):
            commands.append(command)

        with patch("ai_dubbing_worker.steps.render._resolve_executable", return_value=Path("ffmpeg")):
            with patch("ai_dubbing_worker.steps.render._run", side_effect=fake_run):
                render_dubbed_video(
                    RenderRequest(
                        input_video=Path("input.mp4"),
                        dubbed_audio=Path("dub.wav"),
                        output_video=Path("out.mp4"),
                        auto_silence=True,
                        silence_ranges=[(2.0, 4.0)],
                        timeline_end=6.0,
                    )
                )

        command = commands[0]
        filter_complex = command[command.index("-filter_complex") + 1]
        self.assertIn("trim=start=2.0:end=4.0,setpts=(PTS-STARTPTS)/2.0", filter_complex)
        self.assertIn("atrim=start=2.0:end=4.0,asetpts=PTS-STARTPTS,atempo=2.0", filter_complex)
        self.assertIn("concat=n=3:v=1:a=1[v_out][a_out]", filter_complex)


if __name__ == "__main__":
    unittest.main()
