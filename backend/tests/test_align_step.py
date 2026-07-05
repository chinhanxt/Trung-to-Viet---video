import tempfile
import unittest
import wave
from pathlib import Path

from ai_dubbing_worker.steps.align import stretch_wav_to_duration


class AlignStepTest(unittest.TestCase):
    def test_stretch_wav_to_duration_matches_target_segment_duration(self) -> None:
        with tempfile.TemporaryDirectory() as raw_tmp:
            tmp_path = Path(raw_tmp)
            input_audio = tmp_path / "input.wav"
            output_audio = tmp_path / "output.wav"
            _write_silence(input_audio, sample_rate=8000, frames=4000)

            result = stretch_wav_to_duration(input_audio, output_audio, target_duration_seconds=1.0)

            self.assertEqual(result, output_audio)
            self.assertEqual(_wav_duration(output_audio), 1.0)

    def test_stretch_wav_to_duration_pads_instead_of_making_voice_too_slow(self) -> None:
        with tempfile.TemporaryDirectory() as raw_tmp:
            tmp_path = Path(raw_tmp)
            input_audio = tmp_path / "input.wav"
            output_audio = tmp_path / "output.wav"
            _write_tone(input_audio, sample_rate=8000, frames=4000)

            stretch_wav_to_duration(
                input_audio,
                output_audio,
                target_duration_seconds=2.0,
                min_speed=0.95,
            )

            self.assertEqual(_wav_duration(output_audio), 2.0)
            self.assertEqual(_trailing_silence_frames(output_audio), 16000 - round(4000 / 0.95))

    def test_stretch_wav_to_duration_limits_speed_up_when_target_is_too_short(self) -> None:
        with tempfile.TemporaryDirectory() as raw_tmp:
            tmp_path = Path(raw_tmp)
            input_audio = tmp_path / "input.wav"
            output_audio = tmp_path / "output.wav"
            _write_tone(input_audio, sample_rate=8000, frames=16000)

            stretch_wav_to_duration(
                input_audio,
                output_audio,
                target_duration_seconds=1.0,
                max_speed=1.35,
            )

            self.assertAlmostEqual(_wav_duration(output_audio), 16000 / 1.35 / 8000, places=3)


def _write_silence(path: Path, sample_rate: int, frames: int) -> None:
    with wave.open(str(path), "wb") as output:
        output.setnchannels(1)
        output.setsampwidth(2)
        output.setframerate(sample_rate)
        output.writeframes(b"\x00\x00" * frames)


def _write_tone(path: Path, sample_rate: int, frames: int) -> None:
    with wave.open(str(path), "wb") as output:
        output.setnchannels(1)
        output.setsampwidth(2)
        output.setframerate(sample_rate)
        output.writeframes(b"\x01\x00" * frames)


def _wav_duration(path: Path) -> float:
    with wave.open(str(path), "rb") as source:
        return source.getnframes() / source.getframerate()


def _trailing_silence_frames(path: Path) -> int:
    with wave.open(str(path), "rb") as source:
        frames = source.readframes(source.getnframes())
    count = 0
    for index in range(len(frames), 0, -2):
        if frames[index - 2 : index] != b"\x00\x00":
            break
        count += 1
    return count


if __name__ == "__main__":
    unittest.main()
