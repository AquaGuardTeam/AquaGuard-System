// Displays server feedback as a page overlay without pushing the dashboard layout.
class FlashMessages {
    constructor() {
        this.timers = new WeakMap();
        this.bindMessages();
        document.addEventListener('aquaguard:flash', (event) => {
            const detail = event.detail;
            if (detail?.message)
                this.showMessage(detail.message, detail.category ?? 'success');
        });
    }
    bindMessages() {
        document.querySelectorAll('[data-flash-message]').forEach((message) => {
            if (message.dataset.flashBound === 'true')
                return;
            message.dataset.flashBound = 'true';
            message.querySelector('.flash-dismiss')
                ?.addEventListener('click', () => this.dismiss(message));
            const duration = message.classList.contains('danger') || message.classList.contains('error')
                ? 9000
                : 6000;
            this.timers.set(message, window.setTimeout(() => this.dismiss(message), duration));
        });
    }
    dismiss(message) {
        const timer = this.timers.get(message);
        if (timer !== undefined)
            window.clearTimeout(timer);
        message.dataset.leaving = 'true';
        window.setTimeout(() => message.remove(), 220);
    }
    showMessage(text, category) {
        const layer = document.querySelector('#flash-layer');
        if (!layer)
            return;
        const message = document.createElement('div');
        message.className = `flash-message ${category}`;
        message.setAttribute('role', category === 'danger' || category === 'error' ? 'alert' : 'status');
        message.dataset.flashMessage = '';
        const icon = document.createElement('i');
        icon.className = `fa-solid ${category === 'success' ? 'fa-circle-check' : 'fa-circle-exclamation'}`;
        icon.setAttribute('aria-hidden', 'true');
        const content = document.createElement('span');
        content.textContent = text;
        const dismiss = document.createElement('button');
        dismiss.className = 'flash-dismiss';
        dismiss.type = 'button';
        dismiss.setAttribute('aria-label', 'Dismiss notification');
        dismiss.innerHTML = '<i class="fa-solid fa-xmark" aria-hidden="true"></i>';
        message.append(icon, content, dismiss);
        layer.replaceChildren(message);
        this.bindMessages();
    }
}
function initializeFlashMessages() {
    new FlashMessages();
}
document.addEventListener('aquaguard:navigate', initializeFlashMessages);
initializeFlashMessages();
export {};
