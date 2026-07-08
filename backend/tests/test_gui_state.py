from __future__ import annotations

import unittest
from pathlib import Path

from ai_dubbing_worker.gui_state import (
    GuiOptions,
    build_dubbing_request,
    join_proper_names,
    split_text_near_middle,
    update_segment_time,
)
from ai_dubbing_worker.models import Segment


class GuiStateTest(unittest.TestCase):
    def test_split_text_near_middle_prefers_word_boundary(self) -> None:
        first, second = split_text_near_middle("mot hai ba bon nam sau")

        self.assertEqual(first, "mot hai ba")
        self.assertEqual(second, "bon nam sau")

    def test_update_segment_time_clamps_to_neighbors(self) -> None:
        segments = [
            Segment(id=1, start=0.0, end=1.0, source_text="a", translated_text="a"),
            Segment(id=2, start=1.0, end=2.0, source_text="b", translated_text="b"),
            Segment(id=3, start=2.0, end=3.0, source_text="c", translated_text="c"),
        ]

        updated = update_segment_time(segments, segment_id=2, field="start", value=2.5)

        self.assertEqual(updated[1].start, 1.95)
        self.assertEqual(updated[1].end, 2.0)

    def test_join_proper_names_deduplicates_comma_and_newline_values(self) -> None:
        result = join_proper_names("An, Binh", "Binh\nChi")

        self.assertEqual(result, "An, Binh, Chi")

    def test_build_dubbing_request_maps_gpu_to_rvc_cuda_device(self) -> None:
        options = GuiOptions(
            input_video=Path("input.mp4"),
            output_folder=Path("output"),
            whisper_model="small",
            rvc_voice="v1",
            tts_voice="diem_trinh",
            device="cuda",
            source_language="en",
            enable_ocr=True,
            force_long_video=True,
            keep_source_audio=True,
            auto_silence=True,
            auto_ducking=True,
            duck_background_volume=0.2,
            duck_voice_volume=1.15,
        )

        request = build_dubbing_request(options, project_root=Path("/tool"))

        self.assertEqual(request.input_video, Path("input.mp4"))
        self.assertEqual(request.output_folder, Path("output"))
        self.assertEqual(request.rvc_device, "cuda:0")
        self.assertEqual(request.asr_compute_type, "int8_float16")
        self.assertTrue(request.enable_ocr)
        self.assertTrue(request.force_long_video)
        self.assertTrue(request.keep_source_audio)
        self.assertTrue(request.auto_silence)
        self.assertTrue(request.auto_ducking)
        self.assertEqual(request.duck_background_volume, 0.2)
        self.assertEqual(request.duck_voice_volume, 1.15)
        self.assertEqual(request.source_language, "en")

    def test_build_dubbing_request_defaults_to_chinese(self) -> None:
        options = GuiOptions(
            input_video=Path("input.mp4"),
            output_folder=Path("output"),
            whisper_model="small",
            rvc_voice="none",
            tts_voice="diem_trinh",
            device="cpu",
        )

        request = build_dubbing_request(options, project_root=Path("/tool"))

        self.assertEqual(request.source_language, "zh")


if __name__ == "__main__":
    unittest.main()
