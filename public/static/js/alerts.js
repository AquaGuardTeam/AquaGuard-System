// Wires the acknowledgement/resolution dialog for the alerts currently on the page.
class AlertWorkflowController {
    constructor() {
        this.dialog = document.querySelector('#alert-resolution-dialog');
        this.form = document.querySelector('#alert-resolution-form');
        this.statusInput = document.querySelector('#alert-resolution-status');
        this.notes = document.querySelector('#alert-resolution-notes');
        this.message = this.dialog?.querySelector('[data-alert-message]');
        this.severity = this.dialog?.querySelector('[data-alert-severity]');
        this.status = this.dialog?.querySelector('[data-alert-status]');
        this.createdAt = this.dialog?.querySelector('[data-alert-created-at]');
        this.existingNotes = this.dialog?.querySelector('[data-alert-existing-notes]');
        this.notesText = this.dialog?.querySelector('[data-alert-notes]');
        this.formatAlertRows();
        document.querySelectorAll('[data-alert-modal-open]').forEach((button) => {
            button.addEventListener('click', () => this.open(button));
        });
        this.dialog?.querySelector('[data-close-dialog]')?.addEventListener('click', () => this.dialog?.close());
        this.dialog?.addEventListener('click', (event) => {
            const dialog = this.dialog;
            if (dialog && event.target === dialog)
                dialog.close();
        });
        this.dialog?.querySelectorAll('[data-alert-submit]').forEach((button) => {
            button.addEventListener('click', () => this.submit(button.dataset.alertSubmit ?? ''));
        });
    }
    open(button) {
        // Only numeric IDs from the row buttons are allowed to become form action paths.
        const alertId = button.dataset.alertId;
        if (!alertId || !/^\d+$/.test(alertId) || !this.form || !this.dialog)
            return;
        this.form.action = `/alerts/${alertId}/update`;
        const alertMessage = button.dataset.alertMessage ?? '';
        const alertSeverity = button.dataset.alertSeverity ?? 'warning';
        const alertStatus = button.dataset.alertStatus ?? 'open';
        const alertTimestamp = button.dataset.alertCreatedAt ?? '';
        const resolutionNotes = button.dataset.alertNotes ?? '';
        if (this.message)
            this.message.textContent = alertMessage;
        if (this.severity) {
            this.severity.className = `severity severity-${alertSeverity}`;
            this.severity.textContent = this.toTitleCase(alertSeverity);
        }
        if (this.status)
            this.status.textContent = this.toTitleCase(alertStatus);
        if (this.createdAt)
            this.createdAt.textContent = this.formatTimestamp(alertTimestamp);
        if (this.existingNotes)
            this.existingNotes.hidden = !resolutionNotes;
        if (this.notesText)
            this.notesText.textContent = resolutionNotes;
        if (this.notes)
            this.notes.value = '';
        this.dialog.showModal();
        this.notes?.focus();
    }
    formatAlertRows() {
        document.querySelectorAll('[data-alert-row-meta]').forEach((row) => {
            const timestamp = row.dataset.alertCreatedAt ?? '';
            const status = row.dataset.alertStatus ?? '';
            row.textContent = `${this.formatTimestamp(timestamp)} · ${this.toTitleCase(status)}`;
        });
    }
    formatTimestamp(value) {
        const date = new Date(/(?:Z|[+-]\d{2}:\d{2})$/i.test(value) ? value : `${value}Z`);
        if (Number.isNaN(date.getTime()))
            return 'Time unavailable';
        const parts = new Intl.DateTimeFormat('en-GB', {
            timeZone: 'Asia/Manila',
            day: '2-digit',
            month: 'short',
            year: 'numeric',
            hour: '2-digit',
            minute: '2-digit',
            hourCycle: 'h23',
        }).formatToParts(date);
        const part = (type) => parts.find((item) => item.type === type)?.value ?? '';
        return `${part('day')} ${part('month')} ${part('year')} · ${part('hour')}:${part('minute')}`;
    }
    toTitleCase(value) {
        return value.replace(/_/g, ' ').replace(/\b\w/g, (letter) => letter.toUpperCase());
    }
    submit(status) {
        // Validate the note before setting the chosen status and submitting the form.
        if (!this.form || !this.statusInput || !['acknowledged', 'resolved'].includes(status))
            return;
        if (!this.form.reportValidity())
            return;
        this.statusInput.value = status;
        this.form.requestSubmit();
    }
}
function initializeAlertWorkflow() {
    if (document.querySelector('#alert-resolution-dialog'))
        new AlertWorkflowController();
}
document.addEventListener('aquaguard:navigate', initializeAlertWorkflow);
initializeAlertWorkflow();
export {};
