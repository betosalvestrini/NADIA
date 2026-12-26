"""Phase 4 Layer 6: On-demand CPU-first Voice I/O contracts (VAD, STT, TTS)."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Protocol


@dataclass(frozen=True)
class VoicePipelineConfig:
    """Configuration for the low-footprint silero-vad + STT + TTS voice loop."""

    vad_id: str = "silero-vad"
    stt_id: str = "tstt"
    tts_id: str = "chotu-tts"
    unload_stt_between_turns: bool = True
    stream_sentence_tts: bool = True
    max_first_audio_ms: float = 1000.0


@dataclass(frozen=True)
class VoiceTurnMetrics:
    """Latency and RAM telemetry for a single spoken interaction turn."""

    first_audio_ms: float
    stt_rtf: float
    tts_rtf: float
    peak_total_ram_gb: float


class VadGatekeeper(Protocol):
    """Always-on tiny Voice Activity Detector (e.g. silero-vad)."""

    def has_speech(self, pcm_frame: bytes, sample_rate: int = 16000) -> bool:
        """Return True if the frame contains human speech."""
        ...


class SttWorker(Protocol):
    """On-demand Speech-to-Text worker (whisper.cpp, Moonshine, tstt, Faster Whisper)."""

    def transcribe(self, audio_path: Path) -> str:
        """Transcribe recorded utterance to text, releasing worker RAM if configured."""
        ...


class TtsSynthesizer(Protocol):
    """Streaming sentence-by-sentence TTS synthesizer (Chotu-TTS, Paradee, Piper)."""

    def synthesize(self, text: str, output_path: Path) -> Path:
        """Synthesize spoken audio for text and return the audio file path."""
        ...


class VoiceOrchestrator(Protocol):
    """End-to-end voice loop coordinator (e.g. Pipecat or speech.cpp)."""

    def run_turn(self, audio_path: Path) -> tuple[str, VoiceTurnMetrics]:
        """Run VAD -> STT -> LLM -> streaming TTS for a single conversational turn."""
        ...
