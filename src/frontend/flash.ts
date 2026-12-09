// Displays server feedback as a page overlay without pushing the dashboard layout.
class FlashMessages {
  private readonly timers = new WeakMap<HTMLElement, number>();

  constructor() {
    this.bindMessages();
    document.addEventListener('aquaguard:flash', (event) => {
      const detail = (event as CustomEvent<{ message: string; category?: string }>).detail;
      if (detail?.message) this.showMessage(detail.message, detail.category ?? 'success');
    });
  }

  private bindMessages(): void {
    document.querySelectorAll<HTMLElement>('[data-flash-message]').forEach((message) => {
      if (message.dataset.flashBound === 'true') return;
      message.dataset.flashBound = 'true';
      message.querySelector<HTMLButtonElement>('.flash-dismiss')
        ?.addEventListener('click', () => this.dismiss(message));
      const duration = message.classList.contains('danger') || message.classList.contains('error')
        ? 9000
        : 6000;
      this.timers.set(message, window.setTimeout(() => this.dismiss(message), duration));
    });
  }

  private dismiss(message: HTMLElement): void {
    const timer = this.timers.get(message);
    if (timer !== undefined) window.clearTimeout(timer);
    message.dataset.leaving = 'true';
    window.setTimeout(() => message.remove(), 220);
  }

  private showMessage(text: string, category: string): void {
    const layer = document.querySelector<HTMLElement>('#flash-layer');
    if (!layer) return;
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

function initializeFlashMessages(): void {
  new FlashMessages();
}

document.addEventListener('aquaguard:navigate', initializeFlashMessages);
initializeFlashMessages();

export {};
