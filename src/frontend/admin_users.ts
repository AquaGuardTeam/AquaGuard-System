// Handles account search, row actions, dialogs, and their focus behavior.
class AccountDirectoryController {
  private readonly createDialog = document.querySelector<HTMLDialogElement>('#create-account-dialog');
  private readonly editDialog = document.querySelector<HTMLDialogElement>('#edit-role-dialog');
  private readonly resetDialog = document.querySelector<HTMLDialogElement>('#reset-password-dialog');
  private readonly deleteDialog = document.querySelector<HTMLDialogElement>('#delete-account-dialog');
  private readonly statusDialog = document.querySelector<HTMLDialogElement>('#status-account-dialog');
  private readonly search = document.querySelector<HTMLInputElement>('#account-search');
  private readonly roleFilter = document.querySelector<HTMLSelectElement>('#role-filter');
  private readonly statusFilter = document.querySelector<HTMLSelectElement>('#status-filter');
  private readonly accountRows = Array.from(document.querySelectorAll<HTMLTableRowElement>('[data-account-row]'));
  private readonly visibleCount = document.querySelector<HTMLElement>('.account-search-count');
  private readonly emptyMessage = document.querySelector<HTMLElement>('.account-no-results');
  private lastActionElement: HTMLElement | null = null;

  constructor() {
    document.querySelector<HTMLButtonElement>('[data-open-create]')?.addEventListener('click', (event) => {
      this.lastActionElement = event.currentTarget as HTMLButtonElement;
      this.openDialog(this.createDialog);
    });
    document.querySelectorAll<HTMLButtonElement>('[data-close-dialog]').forEach((button) => {
      button.addEventListener('click', () => this.closeFrom(button));
    });
    document.querySelectorAll<HTMLButtonElement>('[data-toggle-password]').forEach((button) => {
      button.addEventListener('click', () => this.togglePassword(button));
    });
    document.querySelectorAll<HTMLButtonElement>('[data-generate-password]').forEach((button) => {
      button.addEventListener('click', () => this.generatePassword(button));
    });
    document.querySelectorAll<HTMLButtonElement>('[data-copy-password]').forEach((button) => {
      button.addEventListener('click', () => void this.copyPassword(button));
    });
    document.querySelectorAll<HTMLButtonElement>('[data-edit-account]').forEach((button) => {
      button.addEventListener('click', () => this.openEditDialog(button));
    });
    document.querySelectorAll<HTMLButtonElement>('[data-reset-password]').forEach((button) => {
      button.addEventListener('click', () => this.openResetDialog(button));
    });
    document.querySelectorAll<HTMLButtonElement>('[data-toggle-account]').forEach((button) => {
      button.addEventListener('click', () => this.openStatusDialog(button));
    });
    document.querySelectorAll<HTMLButtonElement>('[data-delete-account]').forEach((button) => {
      button.addEventListener('click', () => this.openDeleteDialog(button));
    });
    document.querySelectorAll<HTMLDetailsElement>('.account-actions-menu').forEach((menu) => {
      menu.addEventListener('toggle', () => {
        if (menu.open) {
          this.closeAccountMenus(menu);
          this.positionAccountMenu(menu);
        } else {
          menu.querySelector<HTMLElement>('.account-menu-popover')?.removeAttribute('style');
        }
      });
    });
    document.addEventListener('click', (event) => {
      if (event.target instanceof Element && event.target.closest('.account-actions-menu')) return;
      this.closeAccountMenus();
    });
    window.addEventListener('resize', () => this.closeAccountMenus());
    document.addEventListener('keydown', (event) => {
      if (event.key === 'Escape') this.closeAccountMenus();
    });
    document.querySelectorAll<HTMLButtonElement>('[data-cancel-delete], [data-cancel-status]').forEach((button) => {
      button.addEventListener('click', () => this.closeFrom(button));
    });
    for (const dialog of [this.createDialog, this.editDialog, this.resetDialog, this.deleteDialog, this.statusDialog]) {
      dialog?.addEventListener('click', (event) => {
        if (event.target === dialog) dialog.close();
      });
      dialog?.addEventListener('close', () => this.lastActionElement?.focus());
    }
    this.search?.addEventListener('input', () => this.filterAccounts());
    this.roleFilter?.addEventListener('change', () => this.filterAccounts());
    this.statusFilter?.addEventListener('change', () => this.filterAccounts());
    this.filterAccounts();
  }

  private openDialog(dialog: HTMLDialogElement | null): void {
    if (!dialog) return;
    dialog.showModal();
    dialog.querySelector<HTMLElement>('input:not([type="hidden"]), select')?.focus();
  }

  private closeFrom(button: HTMLButtonElement): void {
    button.closest('dialog')?.close();
  }

  private dismissAccountMenu(button: HTMLButtonElement): void {
    // Remember the menu trigger so closing the resulting dialog can restore focus.
    const menu = button.closest('details');
    this.lastActionElement = menu?.querySelector<HTMLElement>('summary') ?? button;
    menu?.removeAttribute('open');
  }

  private closeAccountMenus(except?: HTMLDetailsElement): void {
    document.querySelectorAll<HTMLDetailsElement>('.account-actions-menu[open]').forEach((menu) => {
      if (menu === except) return;
      menu.open = false;
      menu.querySelector<HTMLElement>('.account-menu-popover')?.removeAttribute('style');
    });
  }

  private positionAccountMenu(menu: HTMLDetailsElement): void {
    // Keep the fixed-position menu inside the viewport and flip it above when needed.
    const trigger = menu.querySelector<HTMLElement>('summary');
    const popover = menu.querySelector<HTMLElement>('.account-menu-popover');
    if (!trigger || !popover) return;

    const triggerBounds = trigger.getBoundingClientRect();
    const gap = 4;
    const edge = 8;
    const left = Math.max(edge, Math.min(
      triggerBounds.right - popover.offsetWidth,
      window.innerWidth - popover.offsetWidth - edge,
    ));
    const spaceBelow = window.innerHeight - triggerBounds.bottom - gap;
    const top = spaceBelow >= popover.offsetHeight
      ? triggerBounds.bottom + gap
      : Math.max(edge, triggerBounds.top - popover.offsetHeight - gap);
    popover.style.left = `${left}px`;
    popover.style.top = `${top}px`;
  }

  private openEditDialog(button: HTMLButtonElement): void {
    const dialog = this.editDialog;
    const userId = button.dataset.userId;
    const username = button.dataset.username;
    const role = button.dataset.role;
    const userIdInput = dialog?.querySelector<HTMLInputElement>('input[name="user_id"]');
    const usernameLabel = dialog?.querySelector<HTMLElement>('[data-edit-username]');
    const roleSelect = dialog?.querySelector<HTMLSelectElement>('#edit-role');
    if (!dialog || !userId || !username || !userIdInput || !usernameLabel || !roleSelect) return;
    userIdInput.value = userId;
    usernameLabel.textContent = username;
    roleSelect.value = role === 'maintenance' ? 'maintenance' : 'admin';
    this.dismissAccountMenu(button);
    this.openDialog(dialog);
  }

  private openResetDialog(button: HTMLButtonElement): void {
    const dialog = this.resetDialog;
    const userId = button.dataset.userId;
    const username = button.dataset.username;
    const userIdInput = dialog?.querySelector<HTMLInputElement>('input[name="user_id"]');
    const usernameLabel = dialog?.querySelector<HTMLElement>('[data-reset-username]');
    const passwordInput = dialog?.querySelector<HTMLInputElement>('#reset-password');
    if (!dialog || !userId || !username || !userIdInput || !usernameLabel || !passwordInput) return;
    userIdInput.value = userId;
    usernameLabel.textContent = username;
    passwordInput.value = '';
    passwordInput.type = 'password';
    dialog.querySelector<HTMLButtonElement>('[data-toggle-password]')?.setAttribute('aria-pressed', 'false');
    const copyStatus = dialog.querySelector<HTMLElement>('[data-copy-status]');
    if (copyStatus) copyStatus.textContent = '';
    this.dismissAccountMenu(button);
    this.openDialog(dialog);
  }

  private openStatusDialog(button: HTMLButtonElement): void {
    const dialog = this.statusDialog;
    const userId = button.dataset.userId;
    const username = button.dataset.username;
    const wasActive = button.dataset.active === 'true';
    const userIdInput = dialog?.querySelector<HTMLInputElement>('input[name="user_id"]');
    const activeInput = dialog?.querySelector<HTMLInputElement>('input[name="is_active"]');
    const title = dialog?.querySelector<HTMLElement>('[data-status-title]');
    const description = dialog?.querySelector<HTMLElement>('[data-status-description]');
    const submit = dialog?.querySelector<HTMLButtonElement>('[data-status-submit]');
    const icon = dialog?.querySelector<HTMLElement>('[data-status-icon]');
    if (!dialog || !userId || !username || !userIdInput || !activeInput || !title || !description || !submit || !icon) return;
    userIdInput.value = userId;
    activeInput.value = String(!wasActive);
    title.textContent = wasActive ? 'Deactivate account?' : 'Activate account?';
    description.textContent = wasActive
      ? `${username} will no longer be able to sign in.`
      : `${username} will be able to sign in again.`;
    submit.textContent = wasActive ? 'Deactivate account' : 'Activate account';
    submit.classList.toggle('danger-action', wasActive);
    icon.className = `fa-solid ${wasActive ? 'fa-user-slash' : 'fa-user-check'}`;
    this.dismissAccountMenu(button);
    this.openDialog(dialog);
  }

  private openDeleteDialog(button: HTMLButtonElement): void {
    const dialog = this.deleteDialog;
    const userId = button.dataset.userId;
    const username = button.dataset.username;
    const role = button.dataset.role;
    const userIdInput = dialog?.querySelector<HTMLInputElement>('input[name="user_id"]');
    const usernameLabel = dialog?.querySelector<HTMLElement>('[data-confirm-username]');
    const roleLabel = dialog?.querySelector<HTMLElement>('[data-confirm-role]');
    const avatar = dialog?.querySelector<HTMLElement>('[data-confirm-avatar]');
    if (!dialog || !userId || !username || !userIdInput || !usernameLabel || !roleLabel || !avatar) return;
    userIdInput.value = userId;
    usernameLabel.textContent = username;
    roleLabel.textContent = role ?? '';
    avatar.textContent = username.slice(0, 1).toUpperCase();
    this.dismissAccountMenu(button);
    dialog.showModal();
    dialog.querySelector<HTMLButtonElement>('[data-cancel-delete]')?.focus();
  }

  private togglePassword(button: HTMLButtonElement): void {
    const input = button.closest('.field')?.querySelector<HTMLInputElement>('input[name="password"]');
    if (!input) return;
    const reveal = input.type === 'password';
    input.type = reveal ? 'text' : 'password';
    button.setAttribute('aria-pressed', String(reveal));
    button.setAttribute('aria-label', reveal ? 'Hide password' : 'Show password');
    const icon = button.querySelector('i');
    if (icon) icon.className = `fa-regular ${reveal ? 'fa-eye-slash' : 'fa-eye'}`;
  }

  private generatePassword(button: HTMLButtonElement): void {
    const targetId = button.dataset.passwordTarget;
    if (!targetId) return;
    const input = document.getElementById(targetId);
    if (!(input instanceof HTMLInputElement)) return;
    // Rejection sampling avoids the modulo bias that would favor some characters.
    const alphabet = 'ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz23456789!@#$%_-';
    const rejectionLimit = 256 - (256 % alphabet.length);
    let password = '';
    while (password.length < 20) {
      const random = new Uint8Array(32);
      crypto.getRandomValues(random);
      for (const value of random) {
        if (value >= rejectionLimit) continue;
        password += alphabet[value % alphabet.length];
        if (password.length === 20) break;
      }
    }
    input.value = password;
    input.dispatchEvent(new Event('input', { bubbles: true }));
    input.focus();
    input.select();
  }

  private async copyPassword(button: HTMLButtonElement): Promise<void> {
    const targetId = button.dataset.passwordTarget;
    const input = targetId ? document.getElementById(targetId) : null;
    const status = button.closest('.field')?.querySelector<HTMLElement>('[data-copy-status]');
    if (!(input instanceof HTMLInputElement) || !status) return;
    if (!input.value) {
      status.textContent = 'Generate a password first.';
      return;
    }

    try {
      await navigator.clipboard.writeText(input.value);
      status.textContent = 'Copied. Share it securely.';
    } catch (error) {
      console.error('Unable to copy the temporary password.', error);
      status.textContent = 'Copy failed. Reveal the password and copy it manually.';
    }
  }

  private filterAccounts(): void {
    const query = this.search?.value.trim().toLocaleLowerCase() ?? '';
    const role = this.roleFilter?.value ?? '';
    const status = this.statusFilter?.value ?? '';
    let visibleRows = 0;
    for (const row of this.accountRows) {
      const matches = (row.dataset.search ?? '').includes(query)
        && (!role || row.dataset.role === role)
        && (!status || row.dataset.status === status);
      row.hidden = !matches;
      if (matches) visibleRows += 1;
    }

    if (this.visibleCount) {
      this.visibleCount.textContent = `${visibleRows} of ${this.accountRows.length}`;
    }
    if (this.emptyMessage) this.emptyMessage.hidden = visibleRows > 0;
  }
}

function initializeAccountDirectory(): void {
  if (document.querySelector('.accounts-page')) new AccountDirectoryController();
}

document.addEventListener('aquaguard:navigate', initializeAccountDirectory);
initializeAccountDirectory();

export {};
