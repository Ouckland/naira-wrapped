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
