"""音频子系统的稳定导入入口。"""

from .decoder import (
    DEFAULT_SR, FFMPEG_NAME, find_ffmpeg, find_ffprobe, decode_audio, audio_duration_ms,
)
from .waveform import mono_view, peaks, rms
from .spectrum import Spectrogram, spectrogram, _spectrum_colormap
from .analysis import onset_envelope, envelope_times, estimate_bpm, estimate_offset, detect_onsets
from .mixer import mix_clips, resample_pcm, mix_metronome
from .device import _PCMDevice, _PlaybackWorker, _sink_is_idle
from .playback import AudioEngine

__all__ = [
    "DEFAULT_SR", "FFMPEG_NAME", "find_ffmpeg", "find_ffprobe", "decode_audio",
    "audio_duration_ms", "mono_view", "peaks", "rms", "Spectrogram", "spectrogram",
    "onset_envelope", "envelope_times", "estimate_bpm", "estimate_offset", "detect_onsets",
    "mix_clips", "resample_pcm", "mix_metronome", "AudioEngine",
]
