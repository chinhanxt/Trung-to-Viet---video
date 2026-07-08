# Source Language Selection Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Add Chinese, English, and whole-video automatic source-language selection to the Qt dubbing workflow.

**Architecture:** Carry a job-scoped `source_language` from Qt through `GuiOptions` and `DubbingRequest`. Make ASR return both segments and its resolved language, then use that language for Google/Qwen translation and persist it in the analysis result and manifest.

**Tech Stack:** Python 3, PySide6, faster-whisper, deep-translator, unittest.

---

### Task 1: Source-language request model and Qt mapping

**Files:**
- Modify: `backend/src/ai_dubbing_worker/gui_state.py`
- Modify: `backend/src/ai_dubbing_worker/gui_qt.py`
- Modify: `backend/src/ai_dubbing_worker/pipeline.py`
- Test: `backend/tests/test_gui_state.py`

- [ ] Add a failing test asserting `GuiOptions(source_language="en")` produces `DubbingRequest.source_language == "en"` and the default remains `"zh"`.
- [ ] Run `python -m unittest backend/tests/test_gui_state.py -v` and confirm the new assertion fails because the field is missing.
- [ ] Add `SOURCE_LANGUAGE_OPTIONS`, the `GuiOptions` and `DubbingRequest` fields, and the Qt dropdown labeled `Ngôn ngữ đầu vào`; pass its selected data into `GuiOptions`.
- [ ] Run `python -m unittest backend/tests/test_gui_state.py -v` and confirm it passes.

### Task 2: Whisper explicit and automatic language resolution

**Files:**
- Modify: `backend/src/ai_dubbing_worker/steps/asr.py`
- Test: `backend/tests/test_asr_step.py`

- [ ] Add failing tests using a fake `faster_whisper` module: `zh`/`en` are passed to `transcribe`, while `auto` omits the language and returns the detected language from Whisper metadata.
- [ ] Run `python -m unittest backend/tests/test_asr_step.py -v` and confirm failures show the old list-only API and forced language behavior.
- [ ] Introduce `AsrResult(segments, language)` and make `AsrRequest.language` accept `"auto"`; call `transcribe` without `language` in automatic mode and validate the resolved language.
- [ ] Run `python -m unittest backend/tests/test_asr_step.py -v` and confirm it passes.

### Task 3: Language-aware Google and Qwen translation

**Files:**
- Modify: `backend/src/ai_dubbing_worker/steps/translate.py`
- Modify: `backend/src/ai_dubbing_worker/steps/qwen_analyze.py`
- Test: `backend/tests/test_translate_step.py`
- Test: `backend/tests/test_qwen_analyze_step.py`

- [ ] Add failing tests asserting English creates `GoogleTranslator(source="en", target="vi")`, Chinese maps to `zh-CN`, cache entries are source-specific, and the Qwen system prompt describes the resolved source language.
- [ ] Run both focused test files and confirm the new expectations fail.
- [ ] Add a required `source_language` translation parameter with backward-compatible `"zh"` default, source mapping, language-aware cache keys, and source-aware Qwen instructions.
- [ ] Run both focused test files and confirm they pass.

### Task 4: Pipeline propagation, manifest, and long-video consistency

**Files:**
- Modify: `backend/src/ai_dubbing_worker/pipeline.py`
- Test: `backend/tests/test_pipeline.py`

- [ ] Add failing tests asserting pipeline ASR receives the job selection, automatic detection feeds translation, and analysis output/manifest record requested and resolved languages.
- [ ] Run the focused pipeline tests and confirm they fail for missing propagation.
- [ ] Propagate `AsrResult.language` through normal and chunked analysis, require all automatic-mode chunks to use the first detected whole-video language, add language fields to `AnalysisResult`, and persist them in the manifest.
- [ ] Run `python -m unittest backend/tests/test_pipeline.py -v` and confirm it passes.

### Task 5: E2E regression verification

**Files:**
- Modify if needed: `README.md`

- [ ] Update the Qt usage documentation to mention the three source-language choices and whole-video behavior.
- [ ] Run `PYTHONPATH=backend/src python -m unittest discover -s backend/tests -v`.
- [ ] Run `python -m compileall -q backend/src`.
- [ ] Run `git diff --check`.
- [ ] Inspect `git diff` to ensure pre-existing long-video and design changes remain intact and only source-language-related code was added.

