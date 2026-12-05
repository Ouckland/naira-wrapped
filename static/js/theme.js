(() => {
    const themes = Object.freeze([
        { id: 'paper', name: 'Paper' },
        { id: 'lagoon', name: 'Lagoon' },
        { id: 'orchid', name: 'Orchid' },
        { id: 'citrus', name: 'Citrus' },
        { id: 'night', name: 'Night shift' },
        { id: 'coast', name: 'Coast' },
    ]);
    const themeIds = new Set(themes.map((theme) => theme.id));
    const storageKey = 'naira-wrapped-theme';
    const root = document.documentElement;
    let storageAvailable = true;

    window.NairaWrappedThemes = Object.freeze({
        themes,
        storageKey,
    });

    try {
        const savedTheme = window.localStorage.getItem(storageKey);
        if (themeIds.has(savedTheme)) {
            root.dataset.theme = savedTheme;
        }
    } catch (error) {
        storageAvailable = false;
        console.warn('The saved Naira Wrapped theme could not be read.', error);
    }

    document.addEventListener('DOMContentLoaded', () => {
        const selectors = Array.from(document.querySelectorAll('[data-theme-selector]'));
        if (selectors.length === 0) {
            return;
        }

        const updateSelection = (themeId) => {
            const theme = themes.find((option) => option.id === themeId);
            if (!theme) {
                return;
            }

            root.dataset.theme = theme.id;
            document.querySelectorAll('[data-theme-choice]').forEach((button) => {
                button.setAttribute(
                    'aria-pressed',
                    String(button.dataset.themeChoice === theme.id),
                );
            });
            document.querySelectorAll('[data-theme-label]').forEach((label) => {
                label.textContent = theme.name;
            });
        };

        updateSelection(root.dataset.theme || themes[0].id);

        document.addEventListener('click', (event) => {
            if (!(event.target instanceof Element)) {
                return;
            }
            const button = event.target.closest('[data-theme-choice]');
            if (!(button instanceof HTMLButtonElement)) {
                return;
            }

            const themeId = button.dataset.themeChoice;
            if (!themeIds.has(themeId)) {
                return;
            }

            updateSelection(themeId);
            const selector = button.closest('[data-theme-selector]');
            const announcement = selector.querySelector('[data-theme-announcement]');
            try {
                window.localStorage.setItem(storageKey, themeId);
                storageAvailable = true;
                announcement.textContent = `${themes.find((theme) => theme.id === themeId).name} theme selected.`;
            } catch (error) {
                storageAvailable = false;
                console.warn('The selected Naira Wrapped theme could not be saved.', error);
                announcement.textContent = 'Theme applied for this page, but this browser could not save the preference.';
            }

            const details = button.closest('details');
            if (details) {
                details.open = false;
                details.querySelector('summary').focus();
            }
        });

        if (!storageAvailable) {
            selectors.forEach((selector) => {
                selector.dataset.storageUnavailable = 'true';
            });
        }
    });
})();
