from __future__ import annotations

import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from ai_dubbing_worker.media_chunks import build_chunk_plan, concat_videos, split_video_into_chunks


class MediaChunksTest(unittest.TestCase):
    def test_build_chunk_plan_splits_duration_into_final_short_chunk(self) -> None:
        chunks = build_chunk_plan(1250.0, 600)

        self.assertEqual([(chunk.index, chunk.start, chunk.end) for chunk in chunks], [
            (1, 0.0, 600.0),
            (2, 600.0, 1200.0),
            (3, 1200.0, 1250.0),
        ])

    def test_split_video_into_chunks_runs_ffmpeg_for_each_chunk(self) -> None:
        with tempfile.TemporaryDirectory() as raw_tmp:
            tmp_path = Path(raw_tmp)
            ffmpeg = tmp_path / "ffmpeg"
            ffmpeg.write_text("#!/bin/sh\n", encoding="utf-8")
            input_video = tmp_path / "input.mp4"
            input_video.write_bytes(b"video")
            chunks = build_chunk_plan(1200.0, 600)

            with patch(
                "ai_dubbing_worker.media_chunks.subprocess.run",
                return_value=subprocess.CompletedProcess(args=[], returncode=0, stdout="", stderr=""),
            ) as run:
                result = split_video_into_chunks(input_video, chunks, tmp_path / "chunks", ffmpeg_path=ffmpeg)

            self.assertEqual([path.name for path in result], ["chunk_0001.mp4", "chunk_0002.mp4"])
            self.assertEqual(run.call_count, 2)
            self.assertIn("-ss", run.call_args_list[0].args[0])
            self.assertIn("600.000", run.call_args_list[1].args[0])

    def test_concat_videos_writes_concat_list_and_runs_ffmpeg(self) -> None:
        with tempfile.TemporaryDirectory() as raw_tmp:
            tmp_path = Path(raw_tmp)
            ffmpeg = tmp_path / "ffmpeg"
            ffmpeg.write_text("#!/bin/sh\n", encoding="utf-8")
            input_a = tmp_path / "a.mp4"
            input_b = tmp_path / "b.mp4"
            input_a.write_bytes(b"a")
            input_b.write_bytes(b"b")
            output = tmp_path / "output.mp4"

            with patch(
                "ai_dubbing_worker.media_chunks.subprocess.run",
                return_value=subprocess.CompletedProcess(args=[], returncode=0, stdout="", stderr=""),
            ) as run:
                result = concat_videos([input_a, input_b], output, ffmpeg_path=ffmpeg)

            self.assertEqual(result, output)
            self.assertIn("file", (tmp_path / "output_concat.txt").read_text(encoding="utf-8"))
            self.assertIn("-f", run.call_args.args[0])


if __name__ == "__main__":
    unittest.main()
