// Handles account search, row actions, dialogs, and their focus behavior.
class AccountDirectoryController {
    constructor() {
        this.createDialog = document.querySelector('#create-account-dialog');
        this.editDialog = document.querySelector('#edit-role-dialog');
        this.resetDialog = document.querySelector('#reset-password-dialog');
        this.deleteDialog = document.querySelector('#delete-account-dialog');
        this.statusDialog = document.querySelector('#status-account-dialog');
        this.search = document.querySelector('#account-search');
        this.roleFilter = document.querySelector('#role-filter');
        this.statusFilter = document.querySelector('#status-filter');
        this.accountRows = Array.from(document.querySelectorAll('[data-account-row]'));
        this.visibleCount = document.querySelector('.account-search-count');
        this.emptyMessage = document.querySelector('.account-no-results');
        this.lastActionElement = null;
        document.querySelector('[data-open-create]')?.addEventListener('click', (event) => {
            this.lastActionElement = event.currentTarget;
            this.openDialog(this.createDialog);
        });
        document.querySelectorAll('[data-close-dialog]').forEach((button) => {
            button.addEventListener('click', () => this.closeFrom(button));
        });
        document.querySelectorAll('[data-toggle-password]').forEach((button) => {
            button.addEventListener('click', () => this.togglePassword(button));
        });
        document.querySelectorAll('[data-generate-password]').forEach((button) => {
            button.addEventListener('click', () => this.generatePassword(button));
        });
        document.querySelectorAll('[data-copy-password]').forEach((button) => {
            button.addEventListener('click', () => void this.copyPassword(button));
        });
        document.querySelectorAll('[data-edit-account]').forEach((button) => {
            button.addEventListener('click', () => this.openEditDialog(button));
        });
        document.querySelectorAll('[data-reset-password]').forEach((button) => {
            button.addEventListener('click', () => this.openResetDialog(button));
        });
        document.querySelectorAll('[data-toggle-account]').forEach((button) => {
            button.addEventListener('click', () => this.openStatusDialog(button));
        });
        document.querySelectorAll('[data-delete-account]').forEach((button) => {
            button.addEventListener('click', () => this.openDeleteDialog(button));
        });
        document.querySelectorAll('.account-actions-menu').forEach((menu) => {
            menu.addEventListener('toggle', () => {
                if (menu.open) {
                    this.closeAccountMenus(menu);
                    this.positionAccountMenu(menu);
                }
                else {
                    menu.querySelector('.account-menu-popover')?.removeAttribute('style');
                }
            });
        });
        document.addEventListener('click', (event) => {
            if (event.target instanceof Element && event.target.closest('.account-actions-menu'))
                return;
            this.closeAccountMenus();
        });
        window.addEventListener('resize', () => this.closeAccountMenus());
        document.addEventListener('keydown', (event) => {
            if (event.key === 'Escape')
                this.closeAccountMenus();
        });
        document.querySelectorAll('[data-cancel-delete], [data-cancel-status]').forEach((button) => {
            button.addEventListener('click', () => this.closeFrom(button));
        });
        for (const dialog of [this.createDialog, this.editDialog, this.resetDialog, this.deleteDialog, this.statusDialog]) {
            dialog?.addEventListener('click', (event) => {
                if (event.target === dialog)
                    dialog.close();
            });
            dialog?.addEventListener('close', () => this.lastActionElement?.focus());
        }
        this.search?.addEventListener('input', () => this.filterAccounts());
        this.roleFilter?.addEventListener('change', () => this.filterAccounts());
        this.statusFilter?.addEventListener('change', () => this.filterAccounts());
        this.filterAccounts();
    }
    openDialog(dialog) {
        if (!dialog)
            return;
        dialog.showModal();
        dialog.querySelector('input:not([type="hidden"]), select')?.focus();
    }
    closeFrom(button) {
        button.closest('dialog')?.close();
    }
    dismissAccountMenu(button) {
        // Remember the menu trigger so closing the resulting dialog can restore focus.
        const menu = button.closest('details');
        this.lastActionElement = menu?.querySelector('summary') ?? button;
        menu?.removeAttribute('open');
    }
    closeAccountMenus(except) {
        document.querySelectorAll('.account-actions-menu[open]').forEach((menu) => {
            if (menu === except)
                return;
            menu.open = false;
            menu.querySelector('.account-menu-popover')?.removeAttribute('style');
        });
    }
    positionAccountMenu(menu) {
        // Keep the fixed-position menu inside the viewport and flip it above when needed.
        const trigger = menu.querySelector('summary');
        const popover = menu.querySelector('.account-menu-popover');
        if (!trigger || !popover)
            return;
        const triggerBounds = trigger.getBoundingClientRect();
        const gap = 4;
        const edge = 8;
        const left = Math.max(edge, Math.min(triggerBounds.right - popover.offsetWidth, window.innerWidth - popover.offsetWidth - edge));
        const spaceBelow = window.innerHeight - triggerBounds.bottom - gap;
        const top = spaceBelow >= popover.offsetHeight
            ? triggerBounds.bottom + gap
            : Math.max(edge, triggerBounds.top - popover.offsetHeight - gap);
        popover.style.left = `${left}px`;
        popover.style.top = `${top}px`;
    }
    openEditDialog(button) {
        const dialog = this.editDialog;
        const userId = button.dataset.userId;
        const username = button.dataset.username;
        const role = button.dataset.role;
        const userIdInput = dialog?.querySelector('input[name="user_id"]');
        const usernameLabel = dialog?.querySelector('[data-edit-username]');
        const roleSelect = dialog?.querySelector('#edit-role');
        if (!dialog || !userId || !username || !userIdInput || !usernameLabel || !roleSelect)
            return;
        userIdInput.value = userId;
        usernameLabel.textContent = username;
        roleSelect.value = role === 'maintenance' ? 'maintenance' : 'admin';
        this.dismissAccountMenu(button);
        this.openDialog(dialog);
    }
    openResetDialog(button) {
        const dialog = this.resetDialog;
        const userId = button.dataset.userId;
        const username = button.dataset.username;
        const userIdInput = dialog?.querySelector('input[name="user_id"]');
        const usernameLabel = dialog?.querySelector('[data-reset-username]');
        const passwordInput = dialog?.querySelector('#reset-password');
        if (!dialog || !userId || !username || !userIdInput || !usernameLabel || !passwordInput)
            return;
        userIdInput.value = userId;
        usernameLabel.textContent = username;
        passwordInput.value = '';
        passwordInput.type = 'password';
        dialog.querySelector('[data-toggle-password]')?.setAttribute('aria-pressed', 'false');
        const copyStatus = dialog.querySelector('[data-copy-status]');
        if (copyStatus)
            copyStatus.textContent = '';
        this.dismissAccountMenu(button);
        this.openDialog(dialog);
    }
    openStatusDialog(button) {
        const dialog = this.statusDialog;
        const userId = button.dataset.userId;
        const username = button.dataset.username;
        const wasActive = button.dataset.active === 'true';
        const userIdInput = dialog?.querySelector('input[name="user_id"]');
        const activeInput = dialog?.querySelector('input[name="is_active"]');
        const title = dialog?.querySelector('[data-status-title]');
        const description = dialog?.querySelector('[data-status-description]');
        const submit = dialog?.querySelector('[data-status-submit]');
        const icon = dialog?.querySelector('[data-status-icon]');
        if (!dialog || !userId || !username || !userIdInput || !activeInput || !title || !description || !submit || !icon)
            return;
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
    openDeleteDialog(button) {
        const dialog = this.deleteDialog;
        const userId = button.dataset.userId;
        const username = button.dataset.username;
        const role = button.dataset.role;
        const userIdInput = dialog?.querySelector('input[name="user_id"]');
        const usernameLabel = dialog?.querySelector('[data-confirm-username]');
        const roleLabel = dialog?.querySelector('[data-confirm-role]');
        const avatar = dialog?.querySelector('[data-confirm-avatar]');
        if (!dialog || !userId || !username || !userIdInput || !usernameLabel || !roleLabel || !avatar)
            return;
        userIdInput.value = userId;
        usernameLabel.textContent = username;
        roleLabel.textContent = role ?? '';
        avatar.textContent = username.slice(0, 1).toUpperCase();
        this.dismissAccountMenu(button);
        dialog.showModal();
        dialog.querySelector('[data-cancel-delete]')?.focus();
    }
    togglePassword(button) {
        const input = button.closest('.field')?.querySelector('input[name="password"]');
        if (!input)
            return;
        const reveal = input.type === 'password';
        input.type = reveal ? 'text' : 'password';
        button.setAttribute('aria-pressed', String(reveal));
        button.setAttribute('aria-label', reveal ? 'Hide password' : 'Show password');
        const icon = button.querySelector('i');
        if (icon)
            icon.className = `fa-regular ${reveal ? 'fa-eye-slash' : 'fa-eye'}`;
    }
    generatePassword(button) {
        const targetId = button.dataset.passwordTarget;
        if (!targetId)
            return;
        const input = document.getElementById(targetId);
        if (!(input instanceof HTMLInputElement))
            return;
        // Rejection sampling avoids the modulo bias that would favor some characters.
        const alphabet = 'ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz23456789!@#$%_-';
        const rejectionLimit = 256 - (256 % alphabet.length);
        let password = '';
        while (password.length < 20) {
            const random = new Uint8Array(32);
            crypto.getRandomValues(random);
            for (const value of random) {
                if (value >= rejectionLimit)
                    continue;
                password += alphabet[value % alphabet.length];
                if (password.length === 20)
                    break;
            }
        }
        input.value = password;
        input.dispatchEvent(new Event('input', { bubbles: true }));
        input.focus();
        input.select();
    }
    async copyPassword(button) {
        const targetId = button.dataset.passwordTarget;
        const input = targetId ? document.getElementById(targetId) : null;
        const status = button.closest('.field')?.querySelector('[data-copy-status]');
        if (!(input instanceof HTMLInputElement) || !status)
            return;
        if (!input.value) {
            status.textContent = 'Generate a password first.';
            return;
        }
        try {
            await navigator.clipboard.writeText(input.value);
            status.textContent = 'Copied. Share it securely.';
        }
        catch (error) {
            console.error('Unable to copy the temporary password.', error);
            status.textContent = 'Copy failed. Reveal the password and copy it manually.';
        }
    }
    filterAccounts() {
        const query = this.search?.value.trim().toLocaleLowerCase() ?? '';
        const role = this.roleFilter?.value ?? '';
        const status = this.statusFilter?.value ?? '';
        let visibleRows = 0;
        for (const row of this.accountRows) {
            const matches = (row.dataset.search ?? '').includes(query)
                && (!role || row.dataset.role === role)
                && (!status || row.dataset.status === status);
            row.hidden = !matches;
            if (matches)
                visibleRows += 1;
        }
        if (this.visibleCount) {
            this.visibleCount.textContent = `${visibleRows} of ${this.accountRows.length}`;
        }
        if (this.emptyMessage)
            this.emptyMessage.hidden = visibleRows > 0;
    }
}
function initializeAccountDirectory() {
    if (document.querySelector('.accounts-page'))
        new AccountDirectoryController();
}
document.addEventListener('aquaguard:navigate', initializeAccountDirectory);
initializeAccountDirectory();
export {};
