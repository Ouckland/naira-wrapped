from pathlib import Path
import math
import wave

import numpy as np


ROOT = Path(__file__).resolve().parents[1]
SAMPLE_RATE = 22_050
BPM = 102
BARS = 8
STEPS_PER_BAR = 16
STEP_SECONDS = 60 / BPM / 4
CLIP_SECONDS = BARS * 4 * 60 / BPM
OUTPUT = ROOT / 'static' / 'audio' / 'naira-wrapped-original-loop.wav'


def _pan_gains(pan):
    return (
        math.sqrt((1 - pan) / 2),
        math.sqrt((1 + pan) / 2),
    )


def _add_stereo(buffer, signal, start_seconds, pan=0, gain=1):
    start = int(start_seconds * SAMPLE_RATE)
    if start >= buffer.shape[0]:
        return
    end = min(start + len(signal), buffer.shape[0])
    if end <= start:
        return
    left_gain, right_gain = _pan_gains(pan)
    section = signal[:end - start] * gain
    buffer[start:end, 0] += section * left_gain
    buffer[start:end, 1] += section * right_gain


def _kick():
    time_axis = np.arange(int(.34 * SAMPLE_RATE), dtype=np.float64) / SAMPLE_RATE
    phase = 2 * np.pi * (
        48 * time_axis + 92 * (1 - np.exp(-time_axis * 24)) / 24
    )
    return np.sin(phase) * np.exp(-time_axis * 15) * .78


def _log_drum():
    time_axis = np.arange(int(.29 * SAMPLE_RATE), dtype=np.float64) / SAMPLE_RATE
    phase = 2 * np.pi * (
        62 * time_axis + 118 * (1 - np.exp(-time_axis * 17)) / 17
    )
    return (
        np.sin(phase) + .17 * np.sin(2 * phase)
    ) * np.exp(-time_axis * 13) * .28


def _shaker(rng, duration=.027):
    count = max(1, int(duration * SAMPLE_RATE))
    noise = rng.normal(0, 1, count)
    high_pass = np.diff(noise, prepend=0)
    time_axis = np.arange(count, dtype=np.float64) / SAMPLE_RATE
    return high_pass * np.exp(-time_axis * 92) * .035


def _clap(rng):
    count = int(.22 * SAMPLE_RATE)
    noise = rng.normal(0, 1, count)
    high_pass = np.diff(noise, prepend=0)
    time_axis = np.arange(count, dtype=np.float64) / SAMPLE_RATE
    envelope = np.exp(-time_axis * 24)
    for burst in (.025, .078, .142):
        envelope += .38 * np.exp(-((time_axis - burst) / .012) ** 2)
    return high_pass * envelope * .045


def _bass(duration, frequency):
    time_axis = np.arange(int(duration * SAMPLE_RATE), dtype=np.float64) / SAMPLE_RATE
    attack = np.minimum(time_axis / .025, 1)
    release = np.minimum((duration - time_axis) / .12, 1)
    envelope = np.maximum(0, np.minimum(attack, release)) * np.exp(-time_axis * 1.8)
    phase = 2 * np.pi * frequency * time_axis
    return (
        np.sin(phase) + .24 * np.sin(2 * phase)
    ) * envelope * .27


def _pluck(duration, frequency):
    time_axis = np.arange(int(duration * SAMPLE_RATE), dtype=np.float64) / SAMPLE_RATE
    phase = 2 * np.pi * frequency * time_axis
    envelope = (1 - np.exp(-time_axis * 100)) * np.exp(-time_axis * 8)
    return (
        np.sin(phase) + .28 * np.sin(2.01 * phase)
    ) * envelope * .09


def _pad(duration, frequencies):
    time_axis = np.arange(int(duration * SAMPLE_RATE), dtype=np.float64) / SAMPLE_RATE
    attack = np.minimum(time_axis / .24, 1)
    release = np.minimum((duration - time_axis) / .3, 1)
    envelope = np.maximum(0, np.minimum(attack, release))
    signal = np.zeros_like(time_axis)
    for frequency in frequencies:
        signal += np.sin(2 * np.pi * frequency * time_axis)
        signal += .12 * np.sin(2 * np.pi * frequency * 2.002 * time_axis)
    return signal * envelope * .035


def generate():
    frame_count = int(round(CLIP_SECONDS * SAMPLE_RATE))
    stereo = np.zeros((frame_count, 2), dtype=np.float64)
    rng = np.random.default_rng(20261207)

    chord_progression = (
        (110.00, 164.81, 220.00, 261.63),
        (87.31, 130.81, 174.61, 220.00),
        (130.81, 164.81, 196.00, 246.94),
        (98.00, 146.83, 196.00, 220.00),
    )
    bass_roots = (55.00, 43.65, 65.41, 49.00)
    melody = (659.25, 587.33, 523.25, 440.00, 523.25, 587.33, 783.99, 659.25)
    kick_steps = {0, 6, 8, 14}
    log_steps = {3, 7, 10, 13}
    pluck_steps = {3, 7, 11, 14}

    for bar in range(BARS):
        bar_start = bar * STEPS_PER_BAR * STEP_SECONDS
        chord_index = bar % len(chord_progression)
        _add_stereo(
            stereo,
            _pad(1.95, chord_progression[chord_index]),
            bar_start,
            pan=-.08 if bar % 2 == 0 else .08,
            gain=.82,
        )

        for step in range(STEPS_PER_BAR):
            step_in_bar = step
            start = bar_start + step_in_bar * STEP_SECONDS
            if step_in_bar in kick_steps:
                _add_stereo(
                    stereo,
                    _kick(),
                    start,
                    pan=0,
                    gain=1 if step_in_bar in (0, 8) else .76,
                )
            if step_in_bar in (4, 12):
                _add_stereo(stereo, _clap(rng), start, pan=.05, gain=.8)
            if step_in_bar in log_steps:
                _add_stereo(
                    stereo,
                    _log_drum(),
                    start,
                    pan=.12 if step_in_bar % 2 else -.12,
                    gain=.82 if step_in_bar in (3, 10) else .62,
                )
            if step_in_bar % 2 == 0 or step_in_bar in (3, 11):
                velocity = .72 if step_in_bar % 4 else 1
                _add_stereo(
                    stereo,
                    _shaker(rng),
                    start,
                    pan=(-.42 if (bar + step_in_bar) % 2 else .42),
                    gain=velocity,
                )
            if step_in_bar in (0, 6, 8, 14):
                bass_gain = 1 if step_in_bar in (0, 8) else .72
                _add_stereo(
                    stereo,
                    _bass(.43, bass_roots[chord_index]),
                    start,
                    pan=0,
                    gain=bass_gain,
                )
            if step_in_bar in pluck_steps:
                note_index = (bar * 2 + step_in_bar // 2) % len(melody)
                _add_stereo(
                    stereo,
                    _pluck(.48, melody[note_index]),
                    start,
                    pan=.32 if (bar + step_in_bar) % 2 else -.32,
                    gain=.9 if step_in_bar in (7, 14) else .68,
                )

    stereo -= stereo.mean(axis=0, keepdims=True)
    edge = int(.035 * SAMPLE_RATE)
    stereo[:edge] *= np.linspace(0, 1, edge, endpoint=False)[:, None]
    stereo[-edge:] *= np.linspace(1, 0, edge, endpoint=True)[:, None]
    peak = np.max(np.abs(stereo))
    if peak:
        stereo *= .88 / peak
    stereo = np.clip(stereo, -1, 1)
    pcm = np.round(stereo * 32767).astype('<i2')

    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(OUTPUT), 'wb') as audio_file:
        audio_file.setnchannels(2)
        audio_file.setsampwidth(2)
        audio_file.setframerate(SAMPLE_RATE)
        audio_file.writeframes(pcm.tobytes())
    return OUTPUT


if __name__ == '__main__':
    output = generate()
    print(f'Generated {output.relative_to(ROOT)}')
