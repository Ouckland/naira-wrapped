const player = document.querySelector('[data-wrapped-player]');

if (player instanceof HTMLDialogElement) {
    const slides = Array.from(player.querySelectorAll('[data-wrapped-slide]'));
    const startButton = document.querySelector('[data-wrapped-start]');
    const exitButton = player.querySelector('[data-wrapped-exit]');
    const previousButton = player.querySelector('[data-wrapped-previous]');
    const nextButton = player.querySelector('[data-wrapped-next]');
    const nextLabel = player.querySelector('[data-wrapped-next-label]');
    const progressTrack = player.querySelector('[data-wrapped-progress]');
    const status = player.querySelector('[data-wrapped-status]');
    const slidesViewport = player.querySelector('[data-wrapped-slides]');
    const audio = player.querySelector('[data-wrapped-audio]');
    const audioPlayButton = player.querySelector('[data-audio-play]');
    const audioMuteButton = player.querySelector('[data-audio-mute]');
    const audioVolume = player.querySelector('[data-audio-volume]');
    const audioStatus = player.querySelector('[data-wrapped-audio-status]');
    const replayButton = player.querySelector('[data-wrapped-replay]');
    const root = document.documentElement;
    const reducedMotion = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    const hasAudioSource = audio instanceof HTMLAudioElement && Boolean(
        audio.getAttribute('src')
        || audio.querySelector('source[src]'),
    );

    const playSoundtrack = async () => {
        if (!hasAudioSource || audio.muted) {
            return;
        }
        try {
            await audio.play();
        } catch (error) {
            audioStatus.textContent = 'The soundtrack could not be played. Try the music control or continue without audio.';
            console.error('Naira Wrapped soundtrack playback failed.', error);
        }
    };

    if (
        slides.length > 0
        && startButton instanceof HTMLButtonElement
        && exitButton instanceof HTMLButtonElement
        && previousButton instanceof HTMLButtonElement
        && nextButton instanceof HTMLButtonElement
        && nextLabel instanceof HTMLElement
        && progressTrack instanceof HTMLElement
        && status instanceof HTMLElement
        && slidesViewport instanceof HTMLElement
        && audio instanceof HTMLAudioElement
        && audioPlayButton instanceof HTMLButtonElement
        && audioMuteButton instanceof HTMLButtonElement
        && audioVolume instanceof HTMLInputElement
        && audioStatus instanceof HTMLElement
    ) {
        let activeSlide = -1;
        let wheelLockedUntil = 0;
        let scrollFrame = null;
        let transitionTimer = null;
        let counterFrames = new Map();

        const formatCount = (value, decimals) => new Intl.NumberFormat('en-NG', {
            minimumFractionDigits: decimals,
            maximumFractionDigits: decimals,
        }).format(value);

        const resetCounters = () => {
            counterFrames.forEach((frame) => window.cancelAnimationFrame(frame));
            counterFrames.clear();
            slides.forEach((slide) => {
                slide.querySelectorAll('[data-count-up]').forEach((counter) => {
                    counter.textContent = counter.dataset.countFinal;
                });
            });
        };

        const animateCounters = (slide) => {
            resetCounters();
            if (reducedMotion) {
                return;
            }

            slide.querySelectorAll('[data-count-up]').forEach((counter) => {
                const target = Number(counter.dataset.countValue);
                const decimals = Number(counter.dataset.countDecimals);
                if (!Number.isFinite(target) || !Number.isInteger(decimals) || decimals < 0) {
                    return;
                }

                const finalValue = counter.dataset.countFinal;
                let startTime = null;
                counter.textContent = formatCount(0, decimals);

                const tick = (timestamp) => {
                    if (startTime === null) {
                        startTime = timestamp;
                    }
                    const progress = Math.min(1, (timestamp - startTime) / 760);
                    const eased = 1 - ((1 - progress) ** 3);
                    counter.textContent = progress === 1
                        ? finalValue
                        : formatCount(target * eased, decimals);

                    if (progress < 1) {
                        counterFrames.set(counter, window.requestAnimationFrame(tick));
                    } else {
                        counterFrames.delete(counter);
                    }
                };
                counterFrames.set(counter, window.requestAnimationFrame(tick));
            });
        };

        const updateSlideState = (index) => {
            const nextIndex = Math.max(0, Math.min(index, slides.length - 1));
            if (nextIndex === activeSlide) {
                return;
            }
            activeSlide = nextIndex;

            slides.forEach((slide, slideIndex) => {
                const isActive = slideIndex === activeSlide;
                slide.hidden = false;
                slide.classList.toggle('is-current', isActive);
                slide.setAttribute('aria-hidden', String(!isActive));
                slide.inert = !isActive;
                const index = slide.querySelector('[data-wrapped-slide-index]');
                if (index instanceof HTMLElement) {
                    index.textContent = String(slideIndex + 1).padStart(2, '0');
                }
            });

            const slideNumber = activeSlide + 1;
            progressTrack.setAttribute('aria-valuemax', String(slides.length));
            progressTrack.setAttribute('aria-valuenow', String(slideNumber));
            progressTrack.setAttribute('aria-valuetext', `Slide ${slideNumber} of ${slides.length}`);
            status.textContent = `Slide ${slideNumber} of ${slides.length}`;
            previousButton.disabled = slideNumber === 1;
            nextLabel.textContent = slideNumber === slides.length ? 'Replay' : 'Next';
            nextButton.setAttribute(
                'aria-label',
                slideNumber === slides.length ? 'Replay story' : 'Next slide',
            );

            const segments = progressTrack.querySelectorAll('.wrapped-progress-segment');
            segments.forEach((segment, segmentIndex) => {
                segment.classList.toggle('is-past', segmentIndex < activeSlide);
                segment.classList.toggle('is-current', segmentIndex === activeSlide);
            });
            animateCounters(slides[activeSlide]);
        };

        const navigateTo = (index) => {
            const nextIndex = Math.max(0, Math.min(index, slides.length - 1));
            updateSlideState(nextIndex);
            if (transitionTimer !== null) {
                window.clearTimeout(transitionTimer);
            }
            slidesViewport.scrollTo({
                left: slidesViewport.clientWidth * nextIndex,
                top: 0,
                behavior: reducedMotion ? 'auto' : 'smooth',
            });
            transitionTimer = window.setTimeout(() => {
                transitionTimer = null;
                syncSlideFromScroll();
            }, reducedMotion ? 30 : 850);
        };

        const syncSlideFromScroll = () => {
            if (!player.open || slidesViewport.clientWidth === 0) {
                return;
            }
            const index = Math.round(slidesViewport.scrollLeft / slidesViewport.clientWidth);
            updateSlideState(index);
        };

        const scheduleScrollSync = () => {
            if (scrollFrame !== null) {
                return;
            }
            scrollFrame = window.requestAnimationFrame(() => {
                scrollFrame = null;
                if (transitionTimer === null) {
                    syncSlideFromScroll();
                }
            });
        };

        const replay = () => {
            navigateTo(0);
            nextButton.focus();
        };

        const closePlayer = () => {
            if (player.open) {
                player.close();
            }
        };

        slides.forEach(() => {
            const segment = document.createElement('span');
            segment.className = 'wrapped-progress-segment';
            segment.setAttribute('aria-hidden', 'true');
            progressTrack.append(segment);
        });
        player.classList.add('is-enhanced');

        startButton.addEventListener('click', () => {
            try {
                player.showModal();
                root.classList.add('wrapped-open');
                navigateTo(0);
                nextButton.focus();
                void playSoundtrack();
            } catch (error) {
                root.classList.remove('wrapped-open');
                status.textContent = 'The story could not be opened. Please reload and try again.';
                console.error('Naira Wrapped could not open the story dialog.', error);
            }
        });

        exitButton.addEventListener('click', closePlayer);
        previousButton.addEventListener('click', () => navigateTo(activeSlide - 1));
        nextButton.addEventListener('click', () => {
            if (activeSlide === slides.length - 1) {
                replay();
            } else {
                navigateTo(activeSlide + 1);
            }
        });
        if (replayButton instanceof HTMLButtonElement) {
            replayButton.addEventListener('click', replay);
        }

        player.addEventListener('close', () => {
            root.classList.remove('wrapped-open');
            audio.pause();
            resetCounters();
            if (transitionTimer !== null) {
                window.clearTimeout(transitionTimer);
                transitionTimer = null;
            }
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
            if (event.key === 'ArrowRight' || event.key === 'PageDown') {
                event.preventDefault();
                navigateTo(activeSlide + 1);
            } else if (event.key === 'ArrowLeft' || event.key === 'PageUp') {
                event.preventDefault();
                navigateTo(activeSlide - 1);
            } else if (event.key === 'Escape') {
                closePlayer();
            }
        });

        player.addEventListener('wheel', (event) => {
            const delta = Math.abs(event.deltaX) > Math.abs(event.deltaY)
                ? event.deltaX
                : event.deltaY;
            if (
                !player.open
                || Math.abs(delta) < 30
                || Date.now() < wheelLockedUntil
                || (event.target instanceof HTMLElement && event.target.closest('input[type="range"]'))
            ) {
                return;
            }
            event.preventDefault();
            wheelLockedUntil = Date.now() + 650;
            navigateTo(activeSlide + (delta > 0 ? 1 : -1));
        }, { passive: false });

        slidesViewport.addEventListener('scroll', scheduleScrollSync, { passive: true });
        slidesViewport.addEventListener('scrollend', () => {
            if (transitionTimer !== null) {
                window.clearTimeout(transitionTimer);
                transitionTimer = null;
            }
            syncSlideFromScroll();
        });
        window.addEventListener('resize', scheduleScrollSync);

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

        slides.forEach((slide) => {
            slide.hidden = false;
        });
        updateSlideState(0);
        slidesViewport.scrollLeft = 0;
    }
}
