# Wrapped soundtrack

`naira-wrapped-original-loop.wav` is a locally synthesized, original instrumental for the Naira Wrapped story player. It uses generated oscillator tones and noise envelopes for its percussion, bass, log-drum-style accents, chord bed, and plucked melody. It contains no third-party recordings, samples, or borrowed song melody.

The reproducible source is [`scripts/generate_wrapped_soundtrack.py`](../../scripts/generate_wrapped_soundtrack.py). It produces an 8-bar, 102 BPM, normalized 22.05 kHz stereo PCM WAV loop using the NumPy dependency already present in `requirements.txt`. The browser only starts playback after the visitor explicitly starts the story; playback loops across slides and can be paused, muted, or adjusted.

Audio origin: generated for this project on 2026-12-07. The asset is original project material; no third-party audio license or sample clearance is required.
