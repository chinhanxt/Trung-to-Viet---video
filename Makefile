SHELL := /bin/bash

PYTHON := .venv/bin/python
BACKEND_PATH := backend/src

.PHONY: help setup dev gui build test kokoro-smoke clean

help:
	@echo "AI Dubbing Local"
	@echo ""
	@echo "Targets:"
	@echo "  make setup          Tao/cap nhat .venv va cai dependencies"
	@echo "  make dev            Chay Python desktop GUI"
	@echo "  make gui            Chay Python desktop GUI"
	@echo "  make build          Kiem tra compile Python"
	@echo "  make test           Chay unit tests backend"
	@echo "  make kokoro-smoke   Test Kokoro TTS ra output/kokoro_worker_smoke.wav"
	@echo "  make clean          Xoa cache build nhe"

setup:
	@if [ ! -x "$(PYTHON)" ]; then python3 -m venv --system-site-packages .venv; fi
	$(PYTHON) -m pip install -U pip
	$(PYTHON) -m pip install -r backend/requirements-kokoro.txt

dev: gui

gui:
	PYTHONPATH=$(BACKEND_PATH) $(PYTHON) -m ai_dubbing_worker.gui

build:
	PYTHONPATH=$(BACKEND_PATH) $(PYTHON) -m compileall -q backend/src

test:
	PYTHONPATH=$(BACKEND_PATH) $(PYTHON) -m unittest discover -s backend/tests

kokoro-smoke:
	PYTHONPATH=$(BACKEND_PATH) $(PYTHON) -m ai_dubbing_worker \
		--tts-smoke \
		--project-root . \
		--tts-output output/kokoro_worker_smoke.wav \
		--tts-voice diem_trinh \
		--tts-device cpu

clean:
	rm -rf backend/tests/__pycache__
	rm -rf backend/src/ai_dubbing_worker/__pycache__
	rm -rf backend/src/ai_dubbing_worker/steps/__pycache__
	rm -rf backend/src/ai_dubbing_worker/*.pyc
