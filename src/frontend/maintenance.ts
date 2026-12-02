class MaintenanceFormController {
  private readonly filterSelect = document.querySelector<HTMLSelectElement>('#filter_id');
  private readonly serviceDate = document.querySelector<HTMLInputElement>('#event_date');
  private readonly saveService = document.querySelector<HTMLButtonElement>('#save-service');
  private readonly serviceDialog = document.querySelector<HTMLDialogElement>('#service-dialog');
  private readonly filterDetailDialog = document.querySelector<HTMLDialogElement>('#filter-detail-dialog');

  constructor() {
    this.setMaximumDates();
    this.filterSelect?.addEventListener('change', () => this.updateSaveState());
    this.serviceDate?.addEventListener('change', () => this.updateSaveState());
    document.querySelector('[data-open-service]')?.addEventListener('click', () => {
      this.serviceDialog?.showModal();
      this.filterSelect?.focus();
    });
    document.querySelectorAll<HTMLButtonElement>('[data-close-dialog]').forEach((button) => {
      button.addEventListener('click', () => {
        const dialog = button.closest('dialog');
        if (dialog?.open) dialog.close();
      });
    });
    document.querySelectorAll<HTMLButtonElement>('[data-view-filter]').forEach((button) => {
      button.addEventListener('click', () => this.showFilterDetails(button));
    });
    document.querySelectorAll<HTMLFormElement>('.maintenance-form').forEach((form) => {
      form.addEventListener('submit', (event) => {
        if (form.dataset.submitting === 'true') {
          event.preventDefault();
          return;
        }
        const submitButton = form.querySelector<HTMLButtonElement>('button[type="submit"]');
        if (!submitButton || submitButton.disabled) return;
        form.dataset.submitting = 'true';
        form.setAttribute('aria-busy', 'true');
        submitButton.disabled = true;
        const label = submitButton.querySelector<HTMLElement>('[data-submit-label]');
        if (label) label.textContent = form.classList.contains('filter-form') ? 'Adding filter…' : 'Saving record…';
      });
    });
    if (this.serviceDialog?.dataset.reopen === 'true') {
      this.serviceDialog.showModal();
      this.filterSelect?.focus();
    }
    for (const dialog of [this.serviceDialog, this.filterDetailDialog]) {
      dialog?.addEventListener('click', (event) => {
        if (event.target === dialog) dialog.close();
      });
    }
    this.updateSaveState();
  }

  private setMaximumDates(): void {
    const localDate = new Date(Date.now() - new Date().getTimezoneOffset() * 60_000)
      .toISOString()
      .slice(0, 10);

    document.querySelectorAll<HTMLInputElement>('input[type="date"]').forEach((input) => {
      input.max = localDate;
    });
  }

  private updateSaveState(): void {
    if (!this.saveService) return;
    this.saveService.disabled = !this.filterSelect?.value || !this.serviceDate?.value;
  }

  private showFilterDetails(button: HTMLButtonElement): void {
    if (!this.filterDetailDialog) return;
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

  private setDetail(selector: string, value: string | undefined): void {
    const field = this.filterDetailDialog?.querySelector<HTMLElement>(selector);
    if (field) field.textContent = value ?? 'Not available';
  }
}

function initializeMaintenanceForm(): void {
  if (document.querySelector('.maintenance-page')) new MaintenanceFormController();
}

document.addEventListener('aquaguard:navigate', initializeMaintenanceForm);
initializeMaintenanceForm();

export {};
