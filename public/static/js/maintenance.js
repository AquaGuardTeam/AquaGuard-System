class MaintenanceFormController {
    constructor() {
        this.filterSelect = document.querySelector('#filter_id');
        this.serviceDate = document.querySelector('#event_date');
        this.saveService = document.querySelector('#save-service');
        this.serviceDialog = document.querySelector('#service-dialog');
        this.filterDetailDialog = document.querySelector('#filter-detail-dialog');
        this.setMaximumDates();
        this.filterSelect?.addEventListener('change', () => this.updateSaveState());
        this.serviceDate?.addEventListener('change', () => this.updateSaveState());
        document.querySelector('[data-open-service]')?.addEventListener('click', () => {
            this.serviceDialog?.showModal();
            this.filterSelect?.focus();
        });
        document.querySelectorAll('[data-close-dialog]').forEach((button) => {
            button.addEventListener('click', () => {
                const dialog = button.closest('dialog');
                if (dialog?.open)
                    dialog.close();
            });
        });
        document.querySelectorAll('[data-view-filter]').forEach((button) => {
            button.addEventListener('click', () => this.showFilterDetails(button));
        });
        document.querySelectorAll('.maintenance-form').forEach((form) => {
            form.addEventListener('submit', (event) => {
                if (form.dataset.submitting === 'true') {
                    event.preventDefault();
                    return;
                }
                const submitButton = form.querySelector('button[type="submit"]');
                if (!submitButton || submitButton.disabled)
                    return;
                form.dataset.submitting = 'true';
                form.setAttribute('aria-busy', 'true');
                submitButton.disabled = true;
                const label = submitButton.querySelector('[data-submit-label]');
                if (label)
                    label.textContent = form.classList.contains('filter-form') ? 'Adding filter…' : 'Saving record…';
            });
        });
        if (this.serviceDialog?.dataset.reopen === 'true') {
            this.serviceDialog.showModal();
            this.filterSelect?.focus();
        }
        for (const dialog of [this.serviceDialog, this.filterDetailDialog]) {
            dialog?.addEventListener('click', (event) => {
                if (event.target === dialog)
                    dialog.close();
            });
        }
        this.updateSaveState();
    }
    setMaximumDates() {
        const localDate = new Date(Date.now() - new Date().getTimezoneOffset() * 60000)
            .toISOString()
            .slice(0, 10);
        document.querySelectorAll('input[type="date"]').forEach((input) => {
            input.max = localDate;
        });
    }
    updateSaveState() {
        if (!this.saveService)
            return;
        this.saveService.disabled = !this.filterSelect?.value || !this.serviceDate?.value;
    }
    showFilterDetails(button) {
        if (!this.filterDetailDialog)
            return;
        const data = button.dataset;
        this.setDetail('[data-detail-type]', data.filterType);
        this.setDetail('[data-detail-installed]', data.installed);
        this.setDetail('[data-detail-replaced]', data.replaced);
        this.setDetail('[data-detail-condition]', data.condition);
        this.setDetail('[data-detail-status]', data.status);
        this.setDetail('[data-detail-assessed]', data.assessed);
        this.setDetail('[data-detail-summary]', data.summary);
        this.filterDetailDialog.showModal();
    }
    setDetail(selector, value) {
        const field = this.filterDetailDialog?.querySelector(selector);
        if (field)
            field.textContent = value ?? 'Not available';
    }
}
function initializeMaintenanceForm() {
    if (document.querySelector('.maintenance-page'))
        new MaintenanceFormController();
}
document.addEventListener('aquaguard:navigate', initializeMaintenanceForm);
initializeMaintenanceForm();
export {};
