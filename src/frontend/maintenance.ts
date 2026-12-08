interface FilterDetails {
  filter_type: string;
  installed_at: string;
  replaced_at: string;
  days_active: number;
  next_inspection: string;
  condition: string;
  status: string;
  assessed_at: string;
  summary: string;
  service_logs: {
    date: string;
    action: string;
    notes: string;
    recorded_by: string;
  }[];
}

// Coordinates filter records, service dialogs, and the kiosk maintenance controls.
class MaintenanceFormController {
  private readonly filterSelect = document.querySelector<HTMLSelectElement>('#filter_id');
  private readonly serviceDate = document.querySelector<HTMLInputElement>('#event_date');
  private readonly saveService = document.querySelector<HTMLButtonElement>('#save-service');
  private readonly serviceDialog = document.querySelector<HTMLDialogElement>('#service-dialog');
  private readonly filterDetailDialog = document.querySelector<HTMLDialogElement>('#filter-detail-dialog');
  private readonly registerFilterDialog = document.querySelector<HTMLDialogElement>('#register-filter-dialog');
  private readonly kioskMaintenanceDialog = document.querySelector<HTMLDialogElement>('#kiosk-maintenance-dialog');
  private readonly kioskMaintenanceButton = document.querySelector<HTMLButtonElement>('[data-open-kiosk-maintenance]');
  private readonly kioskMaintenanceForm = document.querySelector<HTMLFormElement>('[data-kiosk-form]');

  constructor() {
    this.setMaximumDates();
    this.bindKioskMaintenance();
    this.filterSelect?.addEventListener('change', () => this.updateSaveState());
    this.serviceDate?.addEventListener('change', () => this.updateSaveState());
    document.querySelector('[data-open-service]')?.addEventListener('click', () => {
      this.serviceDialog?.showModal();
      this.filterSelect?.focus();
    });
    document.querySelector('[data-open-register-filter]')?.addEventListener('click', () => {
      this.registerFilterDialog?.showModal();
      this.registerFilterDialog?.querySelector<HTMLInputElement>('#filter_type')?.focus();
    });
    document.querySelector('[data-open-maintenance-flow-rate]')?.addEventListener('click', () => {
      const dialog = document.querySelector<HTMLDialogElement>('#flow-rate-dialog');
      const input = dialog?.querySelector<HTMLInputElement>('#flow-rate-input');
      const returnTo = dialog?.querySelector<HTMLInputElement>('input[name="return_to"]');
      if (returnTo) returnTo.value = 'maintenance';
      dialog?.showModal();
      input?.focus();
    });
    document.querySelectorAll<HTMLButtonElement>('[data-close-dialog]').forEach((button) => {
      button.addEventListener('click', () => {
        const dialog = button.closest('dialog');
        if (dialog?.open) dialog.close();
      });
    });
    document.querySelectorAll<HTMLButtonElement>('[data-view-filter]').forEach((button) => {
      button.addEventListener('click', () => void this.showFilterDetails(button));
    });
    document.querySelectorAll<HTMLFormElement>('.maintenance-form').forEach((form) => {
      form.addEventListener('submit', (event) => {
        if (form === this.kioskMaintenanceForm) return;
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
    this.bindKioskMaintenanceForm();
    if (this.serviceDialog?.dataset.reopen === 'true') {
      this.serviceDialog.showModal();
      this.filterSelect?.focus();
    }
    if (this.registerFilterDialog?.dataset.reopen === 'true') {
      this.registerFilterDialog.showModal();
      this.registerFilterDialog.querySelector<HTMLInputElement>('#filter_type')?.focus();
    }
    for (const dialog of [this.serviceDialog, this.filterDetailDialog, this.kioskMaintenanceDialog, this.registerFilterDialog]) {
      dialog?.addEventListener('click', (event) => {
        if (event.target === dialog) dialog.close();
      });
    }
    this.updateSaveState();
  }

  private bindKioskMaintenance(): void {
    // Set the intended state before opening the confirmation dialog.
    this.kioskMaintenanceButton?.addEventListener('click', () => {
      const currentlyEnabled = this.kioskMaintenanceButton?.dataset.enabled === 'true';
      const nextState = !currentlyEnabled;
      const value = document.querySelector<HTMLInputElement>('#kiosk-maintenance-value');
      const message = this.kioskMaintenanceDialog?.querySelector<HTMLElement>('[data-kiosk-maintenance-message]');
      const confirm = this.kioskMaintenanceDialog?.querySelector<HTMLButtonElement>('[data-kiosk-maintenance-confirm]');
      if (value) value.value = String(nextState);
      if (message) {
        message.textContent = nextState
          ? 'The public kiosk will stop dispensing and show an Under Maintenance screen until staff ends maintenance.'
          : 'The public kiosk will become available for dispensing again.';
      }
      if (confirm) confirm.textContent = nextState ? 'Put kiosk in maintenance' : 'Restore kiosk';
      this.kioskMaintenanceDialog?.showModal();
      confirm?.focus();
    });
  }

  private bindKioskMaintenanceForm(): void {
    this.kioskMaintenanceForm?.addEventListener('submit', (event) => {
      event.preventDefault();
      void this.saveKioskMaintenance();
    });
  }

  // Send the kiosk mode change with CSRF protection and update the page only on success.
  private async saveKioskMaintenance(): Promise<void> {
    const form = this.kioskMaintenanceForm;
    const submit = form?.querySelector<HTMLButtonElement>('[data-kiosk-maintenance-confirm]');
    const error = form?.querySelector<HTMLElement>('[data-kiosk-maintenance-error]');
    const maintenanceMode = form?.querySelector<HTMLInputElement>('#kiosk-maintenance-value')?.value === 'true';
    const csrfToken = document.querySelector<HTMLMetaElement>('meta[name="csrf-token"]')?.content;
    if (!form || !submit || !csrfToken) {
      this.showKioskError('Unable to submit the kiosk maintenance request. Reload the page and try again.');
      return;
    }

    submit.disabled = true;
    submit.textContent = 'Updating…';
    if (error) {
      error.hidden = true;
      error.textContent = '';
    }
    try {
      const response = await fetch(form.action, {
        method: 'POST',
        headers: {
          Accept: 'application/json',
          'Content-Type': 'application/json',
          'X-CSRFToken': csrfToken,
        },
        body: JSON.stringify({ maintenance_mode: maintenanceMode }),
      });
      const result = await response.json() as { maintenance_mode?: boolean; message?: string; error?: string };
      if (!response.ok || typeof result.maintenance_mode !== 'boolean') {
        throw new Error(result.error ?? `Kiosk maintenance update failed (${response.status}).`);
      }

      this.updateKioskState(result.maintenance_mode);
      this.kioskMaintenanceDialog?.close();
      this.showKioskFeedback(result.message ?? 'Kiosk maintenance mode updated.');
    } catch (failure) {
      this.showKioskError(failure instanceof Error ? failure.message : 'Kiosk maintenance update failed.');
    } finally {
      submit.disabled = false;
      submit.textContent = maintenanceMode ? 'Put kiosk in maintenance' : 'Restore kiosk';
    }
  }

  private setMaximumDates(): void {
    // Date inputs use a local calendar date, so adjust before taking the ISO date slice.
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

  // Load a filter's details into the dialog; keep the dialog useful if the request fails.
  private async showFilterDetails(button: HTMLButtonElement): Promise<void> {
    if (!this.filterDetailDialog) return;
    const url = button.dataset.filterDetailsUrl;
    if (!url) {
      this.showDetailError('Filter details are unavailable.');
      return;
    }
    this.setDetail('[data-detail-type]', 'Loading filter details…');
    this.setDetail('[data-detail-summary]', '');
    this.setServiceLogs([]);
    this.filterDetailDialog.showModal();
    try {
      const response = await fetch(url, { headers: { Accept: 'application/json' } });
      const details = await response.json() as FilterDetails | { error?: string };
      if (!response.ok || !('filter_type' in details)) {
        throw new Error('error' in details ? details.error : `Unable to load filter details (${response.status}).`);
      }
      this.setDetail('[data-detail-type]', details.filter_type);
      this.setDetail('[data-detail-installed]', details.installed_at);
      this.setDetail('[data-detail-replaced]', details.replaced_at);
      this.setDetail('[data-detail-days-active]', `${details.days_active} days`);
      this.setDetail('[data-detail-next-inspection]', details.next_inspection);
      this.setDetail('[data-detail-condition]', details.condition);
      this.setDetail('[data-detail-status]', details.status);
      this.setDetail('[data-detail-assessed]', details.assessed_at);
      this.setDetail('[data-detail-summary]', details.summary);
      this.setServiceLogs(details.service_logs);
    } catch (failure) {
      this.setDetail('[data-detail-type]', 'Filter details unavailable');
      this.setDetail('[data-detail-summary]', failure instanceof Error ? failure.message : 'Unable to load filter details.');
    }
  }

  private setDetail(selector: string, value: string | number | undefined): void {
    const field = this.filterDetailDialog?.querySelector<HTMLElement>(selector);
    if (field) field.textContent = value === undefined || value === '' ? 'Not available' : String(value);
  }

  private setServiceLogs(records: FilterDetails['service_logs']): void {
    const container = this.filterDetailDialog?.querySelector<HTMLElement>('[data-detail-service-logs]');
    if (!container) return;
    container.replaceChildren();
    if (!records.length) {
      const empty = document.createElement('p');
      empty.className = 'service-log-empty';
      empty.textContent = 'No service records for this filter.';
      container.append(empty);
      return;
    }
    records.forEach((record) => {
      const entry = document.createElement('article');
      const heading = document.createElement('h4');
      heading.textContent = `${record.date} · ${record.action}`;
      const notes = document.createElement('p');
      notes.textContent = record.notes;
      const author = document.createElement('small');
      author.textContent = `Recorded by ${record.recorded_by}`;
      entry.append(heading, notes, author);
      container.append(entry);
    });
  }

  // Reflect the confirmed server state in the badge and toggle button.
  private updateKioskState(enabled: boolean): void {
    const badge = document.querySelector<HTMLElement>('[data-kiosk-state]');
    const button = this.kioskMaintenanceButton;
    if (badge) {
      badge.textContent = `Kiosk: ${enabled ? 'Maintenance Mode' : 'Active'}`;
      badge.classList.toggle('maintenance', enabled);
      badge.classList.toggle('active', !enabled);
    }
    if (button) {
      button.dataset.enabled = String(enabled);
      button.classList.toggle('is-locked', enabled);
      button.classList.toggle('is-unlocked', !enabled);
      button.innerHTML = `<i class="fa-solid fa-screwdriver-wrench" aria-hidden="true"></i>${enabled ? 'End kiosk maintenance' : 'Kiosk maintenance'}`;
    }
  }

  private showKioskFeedback(message: string): void {
    const container = document.querySelector<HTMLElement>('[data-maintenance-feedback]');
    if (!container) return;
    const banner = document.createElement('div');
    banner.className = 'flash-message success';
    banner.textContent = message;
    container.replaceChildren(banner);
  }

  private showKioskError(message: string): void {
    const error = this.kioskMaintenanceForm?.querySelector<HTMLElement>('[data-kiosk-maintenance-error]');
    if (error) {
      error.textContent = message;
      error.hidden = false;
    }
  }

  private showDetailError(message: string): void {
    if (!this.filterDetailDialog) return;
    this.filterDetailDialog.showModal();
    this.setDetail('[data-detail-summary]', message);
  }
}

function initializeMaintenanceForm(): void {
  // Mark the current page before binding so repeat navigation events stay idempotent.
  const page = document.querySelector<HTMLElement>('.maintenance-page');
  if (!page || page.dataset.maintenanceInitialized === 'true') return;
  page.dataset.maintenanceInitialized = 'true';
  new MaintenanceFormController();
}

document.addEventListener('aquaguard:navigate', initializeMaintenanceForm);
initializeMaintenanceForm();

export {};
