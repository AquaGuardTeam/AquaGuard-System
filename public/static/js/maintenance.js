class MaintenanceFormController {
    constructor() {
        this.filterSelect = document.querySelector('#filter_id');
        this.serviceDate = document.querySelector('#event_date');
        this.saveService = document.querySelector('#save-service');
        this.setMaximumDates();
        this.filterSelect?.addEventListener('change', () => this.updateSaveState());
        this.serviceDate?.addEventListener('change', () => this.updateSaveState());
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
}
new MaintenanceFormController();
export {};
