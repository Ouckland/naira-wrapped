const unravelForm = document.querySelector('[data-unravel-form]');

if (unravelForm) {
    const status = document.querySelector('[data-unravel-status]');
    const errorMessage = document.querySelector('[data-unravel-error]');
    const submitButton = unravelForm.querySelector('button[type="submit"]');
    const messages = [
        'Finding the shape of your year.',
        'Separating currencies and checking the rows.',
        'Bringing the details into focus.',
    ];
    let messageIndex = 0;
    let messageTimer = null;
    let isSubmitting = false;

    unravelForm.addEventListener('submit', async (event) => {
        event.preventDefault();
        if (isSubmitting) {
            return;
        }

        isSubmitting = true;
        submitButton.disabled = true;
        unravelForm.classList.add('is-unravelling');
        errorMessage.hidden = true;
        status.textContent = messages[messageIndex];
        messageTimer = window.setInterval(() => {
            messageIndex = (messageIndex + 1) % messages.length;
            status.textContent = messages[messageIndex];
        }, 1900);

        try {
            await new Promise((resolve) => window.setTimeout(resolve, 650));
            const response = await fetch(unravelForm.action, {
                method: 'POST',
                body: new FormData(unravelForm),
                credentials: 'same-origin',
                headers: {
                    Accept: 'application/json',
                    'X-Requested-With': 'XMLHttpRequest',
                },
            });
            const result = await response.json();
            const destination = new URL(result.redirect_url, window.location.href);
            if (destination.origin !== window.location.origin) {
                throw new Error('Unexpected redirect origin.');
            }
            window.location.assign(destination.href);
        } catch {
            if (messageTimer !== null) {
                window.clearInterval(messageTimer);
                messageTimer = null;
            }
            isSubmitting = false;
            submitButton.disabled = false;
            unravelForm.classList.remove('is-unravelling');
            status.textContent = 'Your story is ready when you are.';
            errorMessage.hidden = false;
        }
    });

    window.setTimeout(() => {
        if (!isSubmitting) {
            unravelForm.requestSubmit();
        }
    }, 250);
}
