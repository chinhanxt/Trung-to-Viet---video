import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from ai_dubbing_worker.config import AppConfig
from ai_dubbing_worker.models import Segment
from ai_dubbing_worker.pipeline import DubbingRequest, run_dry_pipeline, run_pipeline
from ai_dubbing_worker.steps.asr import AsrResult


class PipelineTest(unittest.TestCase):
    def test_auto_source_language_flows_from_whisper_to_translation_and_manifest(self) -> None:
        with tempfile.TemporaryDirectory() as raw_tmp:
            tmp_path = Path(raw_tmp)
            video = tmp_path / "input.mp4"
            video.write_bytes(b"video")
            config = AppConfig.from_project_root(tmp_path)
            translated_languages = []

            def fake_extract(request):
                request.output_audio.write_bytes(b"wav")
                return request.output_audio

            def fake_translate(segments, **kwargs):
                translated_languages.append(kwargs["source_language"])
                return segments

            with (
                patch("ai_dubbing_worker.pipeline.extract_source_audio", side_effect=fake_extract),
                patch(
                    "ai_dubbing_worker.pipeline.transcribe_with_faster_whisper",
                    return_value=AsrResult(
                        segments=[Segment(id=1, start=0.0, end=1.0, source_text="Hello")],
                        language="en",
                    ),
                ) as transcribe,
                patch(
                    "ai_dubbing_worker.pipeline.translate_segments_to_vietnamese",
                    side_effect=fake_translate,
                ),
            ):
                from ai_dubbing_worker.pipeline import run_analysis

                result = run_analysis(
                    DubbingRequest(
                        input_video=video,
                        whisper_model="small",
                        rvc_voice="none",
                        enable_ocr=False,
                        output_folder=tmp_path / "output",
                        source_language="auto",
                    ),
                    config=config,
                )

            self.assertEqual(transcribe.call_args.args[0].language, "auto")
            self.assertEqual(translated_languages, ["en"])
            self.assertEqual(result.requested_source_language, "auto")
            self.assertEqual(result.resolved_source_language, "en")
            manifest = json.loads((result.job_dir / "analysis_manifest.json").read_text("utf-8"))
            self.assertEqual(manifest["requested_source_language"], "auto")
            self.assertEqual(manifest["resolved_source_language"], "en")

    def test_dry_pipeline_creates_job_workspace_and_manifest(self) -> None:
        with tempfile.TemporaryDirectory() as raw_tmp:
            tmp_path = Path(raw_tmp)
            video = tmp_path / "input.mp4"
            video.write_bytes(b"fake video placeholder")
            config = AppConfig.from_project_root(tmp_path)

            result = run_dry_pipeline(
                DubbingRequest(
                    input_video=video,
                    whisper_model="small",
                    rvc_voice="mien_nam_ke_chuyen",
                    enable_ocr=False,
                    output_folder=tmp_path / "output",
                ),
                config=config,
            )

            self.assertEqual(result.status, "completed")
            self.assertTrue(result.job_dir.exists())
            self.assertEqual(
                result.output_video,
                tmp_path / "output" / f"{result.job_id}_dubbed_vi.mp4",
            )
            self.assertTrue((result.job_dir / "job_manifest.json").exists())
            self.assertTrue((result.job_dir / "segments_asr.json").exists())

    def test_real_pipeline_orchestrates_steps_and_writes_contract_files(self) -> None:
        with tempfile.TemporaryDirectory() as raw_tmp:
            tmp_path = Path(raw_tmp)
            video = tmp_path / "input.mp4"
            video.write_bytes(b"fake video placeholder")
            config = AppConfig.from_project_root(tmp_path)

            def fake_extract(request):
                request.output_audio.write_bytes(b"wav")
                return request.output_audio

            def fake_synthesize(request):
                request.output_path.write_bytes(b"tts")
                return object()

            def fake_rvc(request):
                rvc_inputs.append(request.input_audio.name)
                request.output_audio.write_bytes(request.input_audio.read_bytes())
                return request.output_audio

            def fake_stretch(input_audio, output_audio, target_duration_seconds, **kwargs):
                output_audio.write_bytes(input_audio.read_bytes())
                stretch_calls.append(target_duration_seconds)
                return output_audio

            def fake_assemble(request):
                request.output_audio.write_bytes(b"final audio")
                return request.output_audio

            stretch_calls = []
            rvc_inputs = []

            def fake_render(request):
                request.output_video.write_bytes(b"final video")
                return request.output_video

            with (
                patch("ai_dubbing_worker.pipeline.extract_source_audio", side_effect=fake_extract),
                patch(
                    "ai_dubbing_worker.pipeline.transcribe_with_faster_whisper",
                    return_value=[Segment(id=1, start=0.0, end=1.0, source_text="你好")],
                ),
                patch(
                    "ai_dubbing_worker.pipeline.translate_segments_to_vietnamese",
                    return_value=[
                        Segment(
                            id=1,
                            start=0.0,
                            end=1.0,
                            source_text="你好",
                            translated_text="Xin chao",
                        )
                    ],
                ),
                patch("ai_dubbing_worker.pipeline.synthesize_with_kokoro", side_effect=fake_synthesize),
                patch("ai_dubbing_worker.pipeline.run_local_rvc", side_effect=fake_rvc),
                patch("ai_dubbing_worker.pipeline.stretch_wav_to_duration", side_effect=fake_stretch),
                patch("ai_dubbing_worker.pipeline.assemble_timeline_audio", side_effect=fake_assemble),
                patch("ai_dubbing_worker.pipeline.render_dubbed_video", side_effect=fake_render),
            ):
                result = run_pipeline(
                    DubbingRequest(
                        input_video=video,
                        whisper_model="small",
                        rvc_voice="mien_nam_ke_chuyen",
                        enable_ocr=False,
                        output_folder=tmp_path / "output",
                        rvc_command_template=["rvc", "{input}", "{output}", "{model}", "{index}"],
                    ),
                    config=config,
                )

            self.assertEqual(result.status, "completed")
            self.assertTrue((result.job_dir / "source_audio.wav").exists())
            self.assertTrue((result.job_dir / "segments_asr.json").exists())
            self.assertTrue((result.job_dir / "translated_vi.json").exists())
            self.assertTrue((result.job_dir / "tts" / "0001.wav").exists())
            self.assertTrue((result.job_dir / "final_audio_tts.wav").exists())
            self.assertTrue((result.job_dir / "rvc" / "final_audio_vi.wav").exists())
            self.assertTrue((result.job_dir / "aligned" / "0001.wav").exists())
            self.assertTrue((result.job_dir / "final_audio_vi.wav").exists())
            self.assertTrue(result.output_video.exists())
            self.assertEqual(stretch_calls, [1.0])
            self.assertEqual(rvc_inputs, ["final_audio_tts.wav"])

    def test_real_pipeline_uses_ocr_segments_when_enabled(self) -> None:
        with tempfile.TemporaryDirectory() as raw_tmp:
            tmp_path = Path(raw_tmp)
            video = tmp_path / "input.mp4"
            video.write_bytes(b"fake video placeholder")
            config = AppConfig.from_project_root(tmp_path)

            def fake_extract(request):
                request.output_audio.write_bytes(b"wav")
                return request.output_audio

            def fake_synthesize(request):
                request.output_path.write_bytes(b"tts")
                return object()

            def fake_rvc(request):
                request.output_audio.write_bytes(request.input_audio.read_bytes())
                return request.output_audio

            def fake_stretch(input_audio, output_audio, target_duration_seconds, **kwargs):
                output_audio.write_bytes(input_audio.read_bytes())
                return output_audio

            def fake_assemble(request):
                request.output_audio.write_bytes(b"final audio")
                return request.output_audio

            def fake_render(request):
                request.output_video.write_bytes(b"final video")
                return request.output_video

            with (
                patch("ai_dubbing_worker.pipeline.extract_source_audio", side_effect=fake_extract),
                patch(
                    "ai_dubbing_worker.pipeline.transcribe_with_faster_whisper",
                    return_value=[Segment(id=1, start=0.0, end=1.0, source_text="ASR text")],
                ),
                patch(
                    "ai_dubbing_worker.pipeline.extract_hardsub_segments",
                    return_value=[Segment(id=1, start=0.0, end=1.0, source_text="OCR text")],
                ),
                patch(
                    "ai_dubbing_worker.pipeline.translate_segments_to_vietnamese",
                    return_value=[
                        Segment(
                            id=1,
                            start=0.0,
                            end=1.0,
                            source_text="OCR text",
                            translated_text="Ban dich",
                        )
                    ],
                ),
                patch("ai_dubbing_worker.pipeline.synthesize_with_kokoro", side_effect=fake_synthesize),
                patch("ai_dubbing_worker.pipeline.run_local_rvc", side_effect=fake_rvc),
                patch("ai_dubbing_worker.pipeline.stretch_wav_to_duration", side_effect=fake_stretch),
                patch("ai_dubbing_worker.pipeline.assemble_timeline_audio", side_effect=fake_assemble),
                patch("ai_dubbing_worker.pipeline.render_dubbed_video", side_effect=fake_render),
            ):
                result = run_pipeline(
                    DubbingRequest(
                        input_video=video,
                        whisper_model="small",
                        rvc_voice="v1",
                        enable_ocr=True,
                        output_folder=tmp_path / "output",
                        rvc_command_template=["rvc", "{input}", "{output}", "{model}", "{index}"],
                    ),
                    config=config,
                )

            merged_text = (result.job_dir / "segments_merged.json").read_text(encoding="utf-8")
            self.assertIn("OCR text", merged_text)
            self.assertNotIn("ASR text", merged_text)

    def test_real_pipeline_reuses_tts_segment_cache_between_runs(self) -> None:
        with tempfile.TemporaryDirectory() as raw_tmp:
            tmp_path = Path(raw_tmp)
            video = tmp_path / "input.mp4"
            video.write_bytes(b"fake video placeholder")
            config = AppConfig.from_project_root(tmp_path)
            synth_calls = []

            def fake_extract(request):
                request.output_audio.write_bytes(b"wav")
                return request.output_audio

            def fake_synthesize(request):
                synth_calls.append(request.text)
                request.output_path.write_bytes(b"tts")
                return object()

            def fake_rvc(request):
                request.output_audio.write_bytes(request.input_audio.read_bytes())
                return request.output_audio

            def fake_stretch(input_audio, output_audio, target_duration_seconds, **kwargs):
                output_audio.write_bytes(input_audio.read_bytes())
                return output_audio

            def fake_assemble(request):
                request.output_audio.write_bytes(b"final audio")
                return request.output_audio

            def fake_render(request):
                request.output_video.write_bytes(b"final video")
                return request.output_video

            patches = (
                patch("ai_dubbing_worker.pipeline.extract_source_audio", side_effect=fake_extract),
                patch(
                    "ai_dubbing_worker.pipeline.transcribe_with_faster_whisper",
                    return_value=[Segment(id=1, start=0.0, end=1.0, source_text="你好")],
                ),
                patch(
                    "ai_dubbing_worker.pipeline.translate_segments_to_vietnamese",
                    return_value=[
                        Segment(
                            id=1,
                            start=0.0,
                            end=1.0,
                            source_text="你好",
                            translated_text="Xin chao",
                        )
                    ],
                ),
                patch("ai_dubbing_worker.pipeline.synthesize_with_kokoro", side_effect=fake_synthesize),
                patch("ai_dubbing_worker.pipeline.run_local_rvc", side_effect=fake_rvc),
                patch("ai_dubbing_worker.pipeline.stretch_wav_to_duration", side_effect=fake_stretch),
                patch("ai_dubbing_worker.pipeline.assemble_timeline_audio", side_effect=fake_assemble),
                patch("ai_dubbing_worker.pipeline.render_dubbed_video", side_effect=fake_render),
            )

            with patches[0], patches[1], patches[2], patches[3], patches[4], patches[5], patches[6], patches[7]:
                for _ in range(2):
                    run_pipeline(
                        DubbingRequest(
                            input_video=video,
                            whisper_model="tiny",
                            rvc_voice="v1",
                            enable_ocr=False,
                            output_folder=tmp_path / "output",
                            rvc_command_template=["rvc", "{input}", "{output}", "{model}", "{index}"],
                        ),
                        config=config,
                    )

            self.assertEqual(synth_calls, ["Xin chao"])

    def test_real_pipeline_can_skip_rvc_for_plain_kokoro_voice(self) -> None:
        with tempfile.TemporaryDirectory() as raw_tmp:
            tmp_path = Path(raw_tmp)
            video = tmp_path / "input.mp4"
            video.write_bytes(b"fake video placeholder")
            config = AppConfig.from_project_root(tmp_path)

            def fake_extract(request):
                request.output_audio.write_bytes(b"wav")
                return request.output_audio

            def fake_synthesize(request):
                request.output_path.write_bytes(b"tts")
                return object()

            def fake_stretch(input_audio, output_audio, target_duration_seconds, **kwargs):
                output_audio.write_bytes(input_audio.read_bytes())
                return output_audio

            def fake_assemble(request):
                request.output_audio.write_bytes(b"final tts")
                return request.output_audio

            def fake_render(request):
                request.output_video.write_bytes(b"final video")
                return request.output_video

            with (
                patch("ai_dubbing_worker.pipeline.extract_source_audio", side_effect=fake_extract),
                patch(
                    "ai_dubbing_worker.pipeline.transcribe_with_faster_whisper",
                    return_value=[Segment(id=1, start=0.0, end=1.0, source_text="你好")],
                ),
                patch(
                    "ai_dubbing_worker.pipeline.translate_segments_to_vietnamese",
                    return_value=[
                        Segment(id=1, start=0.0, end=1.0, source_text="你好", translated_text="Xin chao")
                    ],
                ),
                patch("ai_dubbing_worker.pipeline.synthesize_with_kokoro", side_effect=fake_synthesize),
                patch("ai_dubbing_worker.pipeline.run_local_rvc") as rvc,
                patch("ai_dubbing_worker.pipeline.stretch_wav_to_duration", side_effect=fake_stretch),
                patch("ai_dubbing_worker.pipeline.assemble_timeline_audio", side_effect=fake_assemble),
                patch("ai_dubbing_worker.pipeline.render_dubbed_video", side_effect=fake_render),
            ):
                result = run_pipeline(
                    DubbingRequest(
                        input_video=video,
                        whisper_model="small",
                        rvc_voice="none",
                        enable_ocr=False,
                        output_folder=tmp_path / "output",
                    ),
                    config=config,
                )

            rvc.assert_not_called()
            self.assertEqual((result.job_dir / "final_audio_vi.wav").read_bytes(), b"final tts")

    def test_long_video_analysis_splits_chunks_and_merges_timeline_offsets(self) -> None:
        with tempfile.TemporaryDirectory() as raw_tmp:
            tmp_path = Path(raw_tmp)
            video = tmp_path / "input.mp4"
            video.write_bytes(b"fake video placeholder")
            config = AppConfig.from_project_root(tmp_path)

            def fake_split(input_video, chunks, output_dir, ffmpeg_path=None):
                paths = []
                for chunk in chunks:
                    path = output_dir / f"chunk_{chunk.index:04d}.mp4"
                    path.write_bytes(f"chunk {chunk.index}".encode("utf-8"))
                    paths.append(path)
                return paths

            def fake_extract(request):
                request.output_audio.write_bytes(b"wav")
                return request.output_audio

            asr_languages = []

            def fake_transcribe(request):
                asr_languages.append(request.language)
                return AsrResult(
                    segments=[
                        Segment(
                            id=1,
                            start=0.0,
                            end=1.0,
                            source_text=request.audio_path.parent.name,
                        )
                    ],
                    language="en",
                )

            def fake_translate(segments, **_kwargs):
                return [
                    Segment(
                        id=segment.id,
                        start=segment.start,
                        end=segment.end,
                        source_text=segment.source_text,
                        translated_text=f"vi {segment.source_text}",
                    )
                    for segment in segments
                ]

            progress_events = []

            with (
                patch("ai_dubbing_worker.pipeline.probe_media_duration", return_value=1250.0),
                patch("ai_dubbing_worker.pipeline.split_video_into_chunks", side_effect=fake_split),
                patch("ai_dubbing_worker.pipeline.extract_source_audio", side_effect=fake_extract),
                patch("ai_dubbing_worker.pipeline.transcribe_with_faster_whisper", side_effect=fake_transcribe),
                patch("ai_dubbing_worker.pipeline.translate_segments_to_vietnamese", side_effect=fake_translate),
            ):
                from ai_dubbing_worker.pipeline import run_analysis

                result = run_analysis(
                    DubbingRequest(
                        input_video=video,
                        whisper_model="small",
                        rvc_voice="none",
                        enable_ocr=False,
                        output_folder=tmp_path / "output",
                        force_long_video=True,
                        long_video_chunk_seconds=600,
                        source_language="auto",
                    ),
                    config=config,
                    progress_callback=progress_events.append,
                )

            self.assertEqual(result.status, "analyzed")
            self.assertEqual(len(result.chunks), 3)
            self.assertEqual([segment.id for segment in result.segments], [1, 2, 3])
            self.assertEqual([segment.start for segment in result.segments], [0.0, 600.0, 1200.0])
            self.assertTrue((result.job_dir / "long_video_chunks.json").exists())
            self.assertIn("analyze", [event.step for event in progress_events])
            self.assertEqual(asr_languages, ["auto", "en", "en"])
            self.assertEqual(result.resolved_source_language, "en")

    def test_long_video_render_renders_chunks_and_concats_final_video(self) -> None:
        with tempfile.TemporaryDirectory() as raw_tmp:
            tmp_path = Path(raw_tmp)
            video = tmp_path / "input.mp4"
            video.write_bytes(b"fake video placeholder")
            config = AppConfig.from_project_root(tmp_path)

            def fake_split(input_video, chunks, output_dir, ffmpeg_path=None):
                paths = []
                for chunk in chunks:
                    path = output_dir / f"chunk_{chunk.index:04d}.mp4"
                    path.write_bytes(f"chunk {chunk.index}".encode("utf-8"))
                    paths.append(path)
                return paths

            def fake_synthesize(request):
                request.output_path.write_bytes(b"tts")
                return object()

            def fake_stretch(input_audio, output_audio, target_duration_seconds, **kwargs):
                output_audio.write_bytes(input_audio.read_bytes())
                return output_audio

            def fake_assemble(request):
                request.output_audio.write_bytes(b"final audio")
                return request.output_audio

            rendered_inputs = []

            def fake_render(request):
                rendered_inputs.append(request.input_video.name)
                request.output_video.write_bytes(b"chunk video")
                return request.output_video

            concat_inputs = []

            def fake_concat(input_videos, output_video, ffmpeg_path=None):
                concat_inputs.extend(path.name for path in input_videos)
                output_video.write_bytes(b"final video")
                return output_video

            with (
                patch("ai_dubbing_worker.pipeline.probe_media_duration", return_value=1200.0),
                patch("ai_dubbing_worker.pipeline.split_video_into_chunks", side_effect=fake_split),
                patch("ai_dubbing_worker.pipeline.synthesize_with_kokoro", side_effect=fake_synthesize),
                patch("ai_dubbing_worker.pipeline.stretch_wav_to_duration", side_effect=fake_stretch),
                patch("ai_dubbing_worker.pipeline.assemble_timeline_audio", side_effect=fake_assemble),
                patch("ai_dubbing_worker.pipeline.render_dubbed_video", side_effect=fake_render),
                patch("ai_dubbing_worker.pipeline.concat_videos", side_effect=fake_concat),
            ):
                from ai_dubbing_worker.pipeline import render_reviewed_segments

                result = render_reviewed_segments(
                    request=DubbingRequest(
                        input_video=video,
                        whisper_model="small",
                        rvc_voice="none",
                        enable_ocr=False,
                        output_folder=tmp_path / "output",
                        force_long_video=True,
                        long_video_chunk_seconds=600,
                    ),
                    config=config,
                    job_id="long-job",
                    segments=[
                        Segment(id=1, start=0.0, end=1.0, source_text="a", translated_text="mot"),
                        Segment(id=2, start=600.0, end=601.0, source_text="b", translated_text="hai"),
                    ],
                )

            self.assertEqual(result.status, "completed")
            self.assertTrue(result.output_video.exists())
            self.assertEqual(rendered_inputs, ["chunk_0001.mp4", "chunk_0002.mp4"])
            self.assertEqual(concat_inputs, ["chunk_0001_dubbed_vi.mp4", "chunk_0002_dubbed_vi.mp4"])


if __name__ == "__main__":
    unittest.main()
