const player = document.querySelector('[data-wrapped-player]');

if (player) {
    const slides = Array.from(player.querySelectorAll('[data-wrapped-slide]'));
    const previousButton = player.querySelector('[data-wrapped-previous]');
    const nextButton = player.querySelector('[data-wrapped-next]');
    const nextLabel = player.querySelector('[data-wrapped-next-label]');
    const nextIcon = player.querySelector('[data-wrapped-next-icon]');
    const progressTrack = player.querySelector('.wrapped-progress-track');
    const progressFill = player.querySelector('[data-wrapped-progress]');
    const status = player.querySelector('[data-wrapped-status]');
    const audioButton = player.querySelector('[data-wrapped-audio]');
    const audioStatus = player.querySelector('[data-wrapped-audio-status]');
    const fullscreenButton = player.querySelector('[data-wrapped-fullscreen]');
    const slideNumbers = player.querySelectorAll('[data-wrapped-slide-index]');
    let activeSlide = 0;

    player.classList.add('is-enhanced');

    const setSlide = (index) => {
        activeSlide = Math.max(0, Math.min(index, slides.length - 1));
        slides.forEach((slide, slideIndex) => {
            const isActive = slideIndex === activeSlide;
            slide.hidden = !isActive;
            slide.classList.toggle('is-current', isActive);
        });

        const slideCount = slides.length;
        const slideNumber = activeSlide + 1;
        const progress = (slideNumber / slideCount) * 100;
        progressFill.style.transform = `scaleX(${progress / 100})`;
        progressTrack.setAttribute('aria-valuemax', String(slideCount));
        progressTrack.setAttribute('aria-valuenow', String(slideNumber));
        status.textContent = `Slide ${slideNumber} of ${slideCount}`;
        previousButton.disabled = slideNumber === 1;
        nextLabel.textContent = slideNumber === slideCount ? 'Replay' : 'Next';
        nextIcon.textContent = slideNumber === slideCount ? '↻' : '→';
        nextButton.setAttribute(
            'aria-label',
            slideNumber === slideCount ? 'Replay story' : 'Next slide',
        );
        slideNumbers.forEach((number, numberIndex) => {
            number.textContent = String(numberIndex + 1).padStart(2, '0');
        });
    };

    previousButton.addEventListener('click', () => setSlide(activeSlide - 1));
    nextButton.addEventListener('click', () => {
        setSlide(activeSlide === slides.length - 1 ? 0 : activeSlide + 1);
    });

    if (fullscreenButton && typeof player.requestFullscreen === 'function') {
        const fullscreenLabel = fullscreenButton.querySelector('span');
        fullscreenButton.hidden = false;
        fullscreenButton.addEventListener('click', async () => {
            try {
                if (document.fullscreenElement === player) {
                    await document.exitFullscreen();
                } else {
                    await player.requestFullscreen();
                }
            } catch {
                status.textContent = 'Full screen is unavailable. Continue with the slide controls.';
            }
        });
        document.addEventListener('fullscreenchange', () => {
            const isFullscreen = document.fullscreenElement === player;
            fullscreenButton.setAttribute('aria-pressed', String(isFullscreen));
            fullscreenLabel.textContent = isFullscreen ? 'Exit full screen' : 'Full screen';
        });
    }

    document.addEventListener('keydown', (event) => {
        if (!player.isConnected || event.altKey || event.ctrlKey || event.metaKey) {
            return;
        }
        if (event.target instanceof HTMLElement
            && event.target.closest('input, select, textarea, [contenteditable="true"]')) {
            return;
        }
        if (event.key === 'ArrowRight') {
            event.preventDefault();
            setSlide(activeSlide === slides.length - 1 ? 0 : activeSlide + 1);
        } else if (event.key === 'ArrowLeft') {
            event.preventDefault();
            setSlide(activeSlide - 1);
        }
    });

    const slideViewport = player.querySelector('[data-wrapped-slides]');
    let pointerStart = null;
    slideViewport.addEventListener('pointerdown', (event) => {
        if (event.target instanceof HTMLElement && event.target.closest('a, button')) {
            return;
        }
        pointerStart = { x: event.clientX, y: event.clientY };
    });
    slideViewport.addEventListener('pointerup', (event) => {
        if (!pointerStart) {
            return;
        }
        const deltaX = event.clientX - pointerStart.x;
        const deltaY = event.clientY - pointerStart.y;
        pointerStart = null;
        if (Math.abs(deltaX) < 55 || Math.abs(deltaX) < Math.abs(deltaY)) {
            return;
        }
        setSlide(activeSlide + (deltaX < 0 ? 1 : -1));
    });
    slideViewport.addEventListener('pointercancel', () => {
        pointerStart = null;
    });

    const AudioContextClass = window.AudioContext || window.webkitAudioContext;
    let audioContext = null;
    let audioTimer = null;
    let chordIndex = 0;
    const chords = [
        [110, 164.81, 220],
        [98, 146.83, 196],
        [130.81, 164.81, 196],
        [87.31, 130.81, 174.61],
    ];

    const setAudioState = (isPlaying, message) => {
        audioButton.setAttribute('aria-pressed', String(isPlaying));
        audioButton.querySelector('span').textContent = isPlaying
            ? 'Pause ambient score'
            : 'Play ambient score';
        audioStatus.textContent = message;
    };

    const playVoice = (frequency, startAt, duration, volume, waveform) => {
        const oscillator = audioContext.createOscillator();
        const gain = audioContext.createGain();
        oscillator.type = waveform;
        oscillator.frequency.value = frequency;
        gain.gain.setValueAtTime(0.0001, startAt);
        gain.gain.exponentialRampToValueAtTime(volume, startAt + 0.35);
        gain.gain.exponentialRampToValueAtTime(0.0001, startAt + duration);
        oscillator.connect(gain);
        gain.connect(audioContext.destination);
        oscillator.start(startAt);
        oscillator.stop(startAt + duration + 0.05);
        oscillator.addEventListener('ended', () => {
            oscillator.disconnect();
            gain.disconnect();
        }, { once: true });
    };

    const playChord = () => {
        if (!audioContext || audioContext.state !== 'running') {
            return;
        }
        const chord = chords[chordIndex % chords.length];
        const startAt = audioContext.currentTime + 0.04;
        chord.forEach((frequency, index) => {
            playVoice(frequency, startAt, 3.5, index === 0 ? 0.045 : 0.025, 'sine');
        });
        [chord[2] * 2, chord[1] * 2, chord[0] * 2, chord[1] * 2].forEach(
            (frequency, noteIndex) => {
                playVoice(
                    frequency,
                    startAt + 0.55 + noteIndex * 0.62,
                    0.75,
                    0.012,
                    'sine',
                );
            },
        );
        chordIndex += 1;
        audioTimer = window.setTimeout(playChord, 4000);
    };

    const stopAudio = async () => {
        if (audioTimer !== null) {
            window.clearTimeout(audioTimer);
            audioTimer = null;
        }
        const contextToClose = audioContext;
        if (contextToClose && contextToClose.state !== 'closed') {
            await contextToClose.close();
        }
        audioContext = null;
        setAudioState(false, 'Ambient score is off.');
    };

    if (!AudioContextClass) {
        audioButton.disabled = true;
        audioStatus.textContent = 'Ambient score is not supported in this browser.';
    } else {
        audioButton.addEventListener('click', async () => {
            if (audioContext) {
                try {
                    await stopAudio();
                } catch (error) {
                    audioStatus.textContent = 'The ambient score could not be stopped.';
                }
                return;
            }

            try {
                audioContext = new AudioContextClass();
                await audioContext.resume();
                chordIndex = 0;
                setAudioState(true, 'Ambient score is playing. Use the button to pause.');
                playChord();
            } catch (error) {
                const failedContext = audioContext;
                let cleanupFailed = false;
                if (failedContext && failedContext.state !== 'closed') {
                    try {
                        await failedContext.close();
                    } catch {
                        cleanupFailed = true;
                        audioStatus.textContent = 'The ambient score could not start or be stopped.';
                    }
                }
                audioContext = null;
                if (!cleanupFailed) {
                    setAudioState(false, 'The ambient score could not start. Try again.');
                }
            }
        });
    }

    document.addEventListener('visibilitychange', () => {
        if (document.hidden && audioContext) {
            stopAudio().catch(() => {
                audioStatus.textContent = 'The ambient score could not be stopped.';
            });
        }
    });
    window.addEventListener('pagehide', () => {
        if (audioContext) {
            stopAudio().catch(() => {
                audioStatus.textContent = 'The ambient score could not be stopped.';
            });
        }
    });

    setSlide(0);
}
