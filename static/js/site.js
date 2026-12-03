const menuButton = document.querySelector('[data-menu-toggle]');
const navigation = document.getElementById('primary-navigation');

if (menuButton && navigation) {
    const closeMenu = () => {
        menuButton.setAttribute('aria-expanded', 'false');
        navigation.classList.remove('is-open');
    };

    menuButton.addEventListener('click', () => {
        const isExpanded = menuButton.getAttribute('aria-expanded') === 'true';
        menuButton.setAttribute('aria-expanded', String(!isExpanded));
        navigation.classList.toggle('is-open', !isExpanded);
    });

    navigation.addEventListener('click', (event) => {
        if (event.target instanceof HTMLAnchorElement) {
            closeMenu();
        }
    });

    document.addEventListener('keydown', (event) => {
        if (event.key === 'Escape' && menuButton.getAttribute('aria-expanded') === 'true') {
            closeMenu();
            menuButton.focus();
        }
    });
}

const revealElements = document.querySelectorAll('[data-reveal]');
const reducedMotion = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
const revealAll = () => revealElements.forEach((element) => element.classList.add('is-visible'));

if (reducedMotion || !('IntersectionObserver' in window)) {
    revealAll();
} else {
    document.documentElement.classList.add('motion-ready');
    let remainingReveals = revealElements.length;
    const revealFallback = window.setTimeout(() => {
        revealAll();
        revealObserver.disconnect();
    }, 2500);
    const revealObserver = new IntersectionObserver((entries, observer) => {
        entries.forEach((entry) => {
            if (entry.isIntersecting) {
                entry.target.classList.add('is-visible');
                observer.unobserve(entry.target);
                remainingReveals -= 1;
            }
        });
        if (remainingReveals === 0) {
            window.clearTimeout(revealFallback);
        }
    }, { threshold: 0.16, rootMargin: '0px 0px -36px 0px' });

    revealElements.forEach((element) => revealObserver.observe(element));
}

const themeButtons = document.querySelectorAll('[data-theme-choice]');
const themeAnnouncement = document.querySelector('[data-theme-announcement]');

themeButtons.forEach((button) => {
    button.addEventListener('click', () => {
        const selectedTheme = button.dataset.themeChoice;
        if (!selectedTheme) {
            return;
        }

        document.documentElement.dataset.theme = selectedTheme;
        themeButtons.forEach((themeButton) => {
            themeButton.setAttribute('aria-pressed', String(themeButton.dataset.themeChoice === selectedTheme));
        });

        if (themeAnnouncement) {
            const themeName = button.textContent.trim();
            themeAnnouncement.textContent = `${themeName} palette selected.`;
        }

        const paletteDetails = button.closest('[data-palette-navigation]');
        if (paletteDetails) {
            paletteDetails.open = false;
            paletteDetails.querySelector('summary').focus();
        }
    });
});

const storyLayout = document.querySelector('.story-layout');
const storyChapters = Array.from(document.querySelectorAll('[data-story-chapter]'));

const scrollWordSection = document.querySelector('[data-scroll-words]');

if (scrollWordSection) {
    const words = Array.from(scrollWordSection.querySelectorAll('[data-scroll-word]'));
    const progressBar = scrollWordSection.querySelector('[data-scroll-progress]');
    const progressIndex = scrollWordSection.querySelector('[data-scroll-index]');
    const totalWords = words.length;
    let wordFrame = null;

    const updateWordProgress = () => {
        const bounds = scrollWordSection.getBoundingClientRect();
        const scrollDistance = Math.max(1, bounds.height - window.innerHeight);
        const progress = Math.min(1, Math.max(0, -bounds.top / scrollDistance));
        const revealedWords = progress * (totalWords + 4);

        words.forEach((word, index) => {
            const wordProgress = Math.min(1, Math.max(0, (revealedWords - index) / 4));
            word.style.setProperty('--word-progress', wordProgress.toFixed(3));
        });

        if (progressBar) {
            progressBar.style.transform = `scaleX(${progress.toFixed(3)})`;
        }

        if (progressIndex) {
            const currentWord = Math.min(totalWords, Math.max(1, Math.ceil(revealedWords)));
            progressIndex.textContent = `${String(currentWord).padStart(2, '0')} / ${String(totalWords).padStart(2, '0')}`;
        }
    };

    const scheduleWordProgress = () => {
        if (wordFrame !== null) {
            return;
        }

        wordFrame = window.requestAnimationFrame(() => {
            updateWordProgress();
            wordFrame = null;
        });
    };

    if (reducedMotion) {
        words.forEach((word) => word.style.setProperty('--word-progress', '1'));
        if (progressBar) {
            progressBar.style.transform = 'scaleX(1)';
        }
    } else {
        scrollWordSection.classList.add('scroll-words-ready');
        window.addEventListener('scroll', scheduleWordProgress, { passive: true });
        window.addEventListener('resize', scheduleWordProgress);
        updateWordProgress();
    }
}

if (storyLayout && storyChapters.length > 0) {
    let storyFrame = null;

    const updateActiveChapter = () => {
        const triggerLine = window.innerHeight * 0.48;
        let activeChapter = storyChapters[0];

        storyChapters.forEach((chapter) => {
            if (chapter.getBoundingClientRect().top <= triggerLine) {
                activeChapter = chapter;
            }
        });

        storyLayout.dataset.activeChapter = activeChapter.dataset.storyChapter;
    };

    const scheduleChapterUpdate = () => {
        if (storyFrame !== null) {
            return;
        }

        storyFrame = window.requestAnimationFrame(() => {
            updateActiveChapter();
            storyFrame = null;
        });
    };

    window.addEventListener('scroll', scheduleChapterUpdate, { passive: true });
    window.addEventListener('resize', scheduleChapterUpdate);
    updateActiveChapter();
}
