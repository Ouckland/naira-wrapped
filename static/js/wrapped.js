const player = document.querySelector('[data-wrapped-player]');

if (player instanceof HTMLDialogElement) {
    const slides = Array.from(player.querySelectorAll('[data-wrapped-slide]'));
    const startButton = document.querySelector('[data-wrapped-start]');
    const exitButton = player.querySelector('[data-wrapped-exit]');
    const previousButton = player.querySelector('[data-wrapped-previous]');
    const nextButton = player.querySelector('[data-wrapped-next]');
    const nextLabel = player.querySelector('[data-wrapped-next-label]');
    const progressTrack = player.querySelector('.wrapped-progress-track');
    const progressFill = player.querySelector('[data-wrapped-progress]');
    const status = player.querySelector('[data-wrapped-status]');
    const slideNumbers = player.querySelectorAll('[data-wrapped-slide-index]');
    const slidesViewport = player.querySelector('[data-wrapped-slides]');
    const audio = player.querySelector('[data-wrapped-audio]');
    const audioPlayButton = player.querySelector('[data-audio-play]');
    const audioMuteButton = player.querySelector('[data-audio-mute]');
    const audioVolume = player.querySelector('[data-audio-volume]');
    const audioStatus = player.querySelector('[data-wrapped-audio-status]');
    const replayButton = player.querySelector('[data-wrapped-replay]');
    const root = document.documentElement;

    if (
        slides.length > 0
        && startButton instanceof HTMLButtonElement
        && exitButton instanceof HTMLButtonElement
        && previousButton instanceof HTMLButtonElement
        && nextButton instanceof HTMLButtonElement
        && nextLabel instanceof HTMLElement
        && progressTrack instanceof HTMLElement
        && progressFill instanceof HTMLElement
        && status instanceof HTMLElement
        && slidesViewport instanceof HTMLElement
        && audio instanceof HTMLAudioElement
        && audioPlayButton instanceof HTMLButtonElement
        && audioMuteButton instanceof HTMLButtonElement
        && audioVolume instanceof HTMLInputElement
        && audioStatus instanceof HTMLElement
    ) {
        let activeSlide = 0;
        let wheelLockedUntil = 0;
        let pointerStart = null;

        player.classList.add('is-enhanced');

        const setSlide = (index) => {
            activeSlide = Math.max(0, Math.min(index, slides.length - 1));
            slides.forEach((slide, slideIndex) => {
                const isActive = slideIndex === activeSlide;
                slide.hidden = !isActive;
                slide.classList.toggle('is-current', isActive);
            });

            const slideNumber = activeSlide + 1;
            progressFill.style.transform = `scaleX(${slideNumber / slides.length})`;
            progressTrack.setAttribute('aria-valuemax', String(slides.length));
            progressTrack.setAttribute('aria-valuenow', String(slideNumber));
            status.textContent = `Slide ${slideNumber} of ${slides.length}`;
            previousButton.disabled = slideNumber === 1;
            nextLabel.textContent = slideNumber === slides.length ? 'Replay' : 'Next';
            nextButton.setAttribute(
                'aria-label',
                slideNumber === slides.length ? 'Replay story' : 'Next slide',
            );
            slideNumbers.forEach((number, numberIndex) => {
                number.textContent = String(numberIndex + 1).padStart(2, '0');
            });
        };

        const replay = () => {
            setSlide(0);
            nextButton.focus();
        };

        const closePlayer = () => {
            if (!player.open) {
                return;
            }
            player.close();
        };

        startButton.addEventListener('click', () => {
            setSlide(0);
            try {
                player.showModal();
                root.classList.add('wrapped-open');
                nextButton.focus();
            } catch (error) {
                root.classList.remove('wrapped-open');
                status.textContent = 'The story could not be opened. Please reload and try again.';
                console.error('Naira Wrapped could not open the story dialog.', error);
            }
        });

        exitButton.addEventListener('click', closePlayer);
        previousButton.addEventListener('click', () => setSlide(activeSlide - 1));
        nextButton.addEventListener('click', () => {
            if (activeSlide === slides.length - 1) {
                replay();
            } else {
                setSlide(activeSlide + 1);
            }
        });
        if (replayButton instanceof HTMLButtonElement) {
            replayButton.addEventListener('click', replay);
        }

        player.addEventListener('close', () => {
            root.classList.remove('wrapped-open');
            audio.pause();
            startButton.focus();
        });

        document.addEventListener('keydown', (event) => {
            if (!player.open || event.altKey || event.ctrlKey || event.metaKey) {
                return;
            }
            if (
                event.target instanceof HTMLElement
                && event.target.closest('input, select, textarea, [contenteditable="true"]')
            ) {
                return;
            }
            if (event.key === 'ArrowDown' || event.key === 'PageDown') {
                event.preventDefault();
                setSlide(activeSlide + 1);
            } else if (event.key === 'ArrowUp' || event.key === 'PageUp') {
                event.preventDefault();
                setSlide(activeSlide - 1);
            }
        });

        player.addEventListener('wheel', (event) => {
            if (
                !player.open
                || Math.abs(event.deltaY) < 30
                || Date.now() < wheelLockedUntil
                || (event.target instanceof HTMLElement && event.target.closest('input[type="range"]'))
            ) {
                return;
            }
            event.preventDefault();
            wheelLockedUntil = Date.now() + 650;
            setSlide(activeSlide + (event.deltaY > 0 ? 1 : -1));
        }, { passive: false });

        slidesViewport.addEventListener('pointerdown', (event) => {
            if (event.target instanceof HTMLElement && event.target.closest('a, button')) {
                return;
            }
            pointerStart = { x: event.clientX, y: event.clientY };
        });
        slidesViewport.addEventListener('pointerup', (event) => {
            if (!pointerStart) {
                return;
            }
            const deltaY = event.clientY - pointerStart.y;
            const deltaX = event.clientX - pointerStart.x;
            pointerStart = null;
            if (Math.abs(deltaY) < 55 || Math.abs(deltaY) < Math.abs(deltaX)) {
                return;
            }
            setSlide(activeSlide + (deltaY < 0 ? 1 : -1));
        });
        slidesViewport.addEventListener('pointercancel', () => {
            pointerStart = null;
        });

        const hasAudioSource = Boolean(
            audio.getAttribute('src')
            || audio.querySelector('source[src]'),
        );
        if (hasAudioSource) {
            audio.loop = true;
            audio.volume = Number(audioVolume.value);
            audioPlayButton.disabled = false;
            audioMuteButton.disabled = false;
            audioVolume.disabled = false;
            audioStatus.textContent = 'Soundtrack ready. Start it when you are ready; it continues between slides.';

            audioPlayButton.addEventListener('click', async () => {
                if (audio.paused) {
                    try {
                        await audio.play();
                    } catch (error) {
                        audioStatus.textContent = 'The soundtrack could not be played. Try again or continue without audio.';
                        console.error('Naira Wrapped soundtrack playback failed.', error);
                    }
                } else {
                    audio.pause();
                }
            });
            audio.addEventListener('play', () => {
                audioPlayButton.setAttribute('aria-pressed', 'true');
                audioPlayButton.setAttribute('aria-label', 'Pause soundtrack');
                audioPlayButton.querySelector('span').textContent = 'Pause music';
                audioStatus.textContent = 'Soundtrack playing. It continues between slides.';
            });
            audio.addEventListener('pause', () => {
                audioPlayButton.setAttribute('aria-pressed', 'false');
                audioPlayButton.setAttribute('aria-label', 'Play soundtrack');
                audioPlayButton.querySelector('span').textContent = 'Play music';
                if (!audio.ended) {
                    audioStatus.textContent = 'Soundtrack paused.';
                }
            });
            audio.addEventListener('error', () => {
                audioStatus.textContent = 'The soundtrack could not be loaded. Continue with your story without audio.';
            });
            audioMuteButton.addEventListener('click', () => {
                audio.muted = !audio.muted;
                audioMuteButton.setAttribute('aria-pressed', String(audio.muted));
                audioMuteButton.textContent = audio.muted ? 'Unmute' : 'Mute';
                audioMuteButton.setAttribute(
                    'aria-label',
                    audio.muted ? 'Unmute soundtrack' : 'Mute soundtrack',
                );
            });
            audioVolume.addEventListener('input', () => {
                audio.volume = Number(audioVolume.value);
                if (audio.volume > 0 && audio.muted) {
                    audio.muted = false;
                    audioMuteButton.setAttribute('aria-pressed', 'false');
                    audioMuteButton.textContent = 'Mute';
                }
            });
        } else {
            audioPlayButton.disabled = true;
            audioMuteButton.disabled = true;
            audioVolume.disabled = true;
            audioStatus.textContent = 'The original Afrobeats-inspired soundtrack is not available yet. Your story works without audio.';
        }

        document.addEventListener('visibilitychange', () => {
            if (document.hidden && !audio.paused) {
                audio.pause();
            }
        });

        setSlide(0);
    }
}
