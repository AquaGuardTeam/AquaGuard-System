class MaintenanceFormController {
  private readonly filterSelect = document.querySelector<HTMLSelectElement>('#filter_id');
  private readonly serviceDate = document.querySelector<HTMLInputElement>('#event_date');
  private readonly saveService = document.querySelector<HTMLButtonElement>('#save-service');

  constructor() {
    this.setMaximumDates();
    this.filterSelect?.addEventListener('change', () => this.updateSaveState());
    this.serviceDate?.addEventListener('change', () => this.updateSaveState());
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
}

new MaintenanceFormController();

export {};
