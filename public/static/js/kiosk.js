function isCondition(value) {
    return value === 'Normal' || value === 'Warning' || value === 'Critical' || value === 'Unknown';
}
function isReading(value) {
    return value === null || (typeof value === 'number' && Number.isFinite(value));
}
function isKioskStatus(value) {
    if (typeof value !== 'object' || value === null)
        return false;
    const status = value;
    return isCondition(status.condition)
        && isReading(status.ph)
        && isReading(status.tds_ppm)
        && isReading(status.turbidity_ntu);
}
class KioskController {
    constructor() {
        this.clock = document.querySelector('#kiosk-clock');
        this.statusPanel = document.querySelector('.kiosk-status');
        this.statusIcon = this.statusPanel?.querySelector('.kiosk-status-icon i');
        this.statusLabel = this.statusPanel?.querySelector('strong');
        this.readingValues = {
            ph: document.querySelector('[data-reading-value="ph"]'),
            tds: document.querySelector('[data-reading-value="tds"]'),
            turbidity: document.querySelector('[data-reading-value="turbidity"]'),
        };
        this.modal = document.querySelector('#dispense-modal');
        this.dispenseTitle = document.querySelector('#dispense-title');
        this.countdown = document.querySelector('#dispense-countdown');
        this.dispenseStatus = document.querySelector('#dispense-status');
        this.stopButton = document.querySelector('#stop-dispensing');
        this.modeButtons = Array.from(document.querySelectorAll('.kiosk-modes button'));
        this.iconByCondition = {
            Normal: 'fa-circle-check',
            Warning: 'fa-circle-exclamation',
            Critical: 'fa-triangle-exclamation',
            Unknown: 'fa-circle-question',
        };
        this.remainingSeconds = 10;
        this.bindEvents();
        this.updateClock();
        window.setInterval(() => this.updateClock(), 1000);
        void this.refreshStatus();
        window.setInterval(() => void this.refreshStatus(), 15000);
    }
    bindEvents() {
        this.modeButtons.forEach((button) => {
            button.addEventListener('click', () => {
                const isCold = button.id === 'cold-mode';
                void this.startDispensing(button, isCold ? 'cold' : 'room_temperature', isCold ? 'Cold water' : 'Room-temperature water');
            });
        });
        this.stopButton?.addEventListener('click', () => void this.stopAndClose(true));
    }
    updateClock() {
        if (!this.clock)
            return;
        this.clock.textContent = new Date().toLocaleTimeString([], {
            hour: '2-digit',
            minute: '2-digit',
        });
    }
    formatReading(value, digits) {
        return value === null || !Number.isFinite(value) ? '—' : value.toFixed(digits);
    }
    // Update
    updateStatus(data) {
        if (!this.statusPanel || !this.statusLabel || !this.statusIcon)
            return;
        this.statusPanel.className = `kiosk-status ${data.condition.toLowerCase()}`;
        this.statusLabel.textContent = data.condition;
        this.statusIcon.className = `fa-solid ${this.iconByCondition[data.condition]}`;
        if (this.readingValues.ph) {
            this.readingValues.ph.textContent = this.formatReading(data.ph, 2);
        }
        if (this.readingValues.tds) {
            this.readingValues.tds.textContent = this.formatReading(data.tds_ppm, 0);
        }
        if (this.readingValues.turbidity) {
            this.readingValues.turbidity.textContent = this.formatReading(data.turbidity_ntu, 2);
        }
    }
    async refreshStatus() {
        try {
            const response = await fetch('/api/kiosk/status', { cache: 'no-store' });
            if (!response.ok) {
                throw new Error(`Kiosk status request failed (${response.status}).`);
            }
            const data = await response.json();
            if (!isKioskStatus(data)) {
                throw new Error('Kiosk status response has an unexpected format.');
            }
            this.updateStatus(data);
        }
        catch (error) {
            console.warn('Kiosk status is temporarily unavailable.', error);
        }
    }
    clearDispenseTimer() {
        if (this.dispenseTimer !== undefined) {
            window.clearInterval(this.dispenseTimer);
            this.dispenseTimer = undefined;
        }
    }
    resetModeButtons() {
        this.modeButtons.forEach((button) => button.classList.remove('selected'));
    }
    async stopAndClose(stoppedByUser) {
        this.clearDispenseTimer();
        if (!this.dispenseStatus || !this.modal)
            return;
        try {
            const response = await fetch('/api/control/dispensing/stop', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: '{}',
            });
            if (!response.ok) {
                throw new Error(`Stop request failed (${response.status}).`);
            }
        }
        catch (error) {
            this.dispenseStatus.textContent = 'Could not confirm stop. Please try again or contact staff.';
            console.error('The kiosk could not confirm that dispensing stopped.', error);
            return;
        }
        this.dispenseStatus.textContent = stoppedByUser
            ? 'Dispensing stopped.'
            : 'Dispensing complete.';
        this.modal.hidden = true;
        this.resetModeButtons();
    }
    async startDispensing(button, mode, label) {
        button.disabled = true;
        try {
            const response = await fetch('/api/control/dispensing', {
                method: 'POST',
                headers: {
                    'Content-Type': 'application/json',
                    'X-Kiosk-Mode': 'touchscreen',
                },
                body: JSON.stringify({ mode }),
            });
            if (!response.ok) {
                window.alert('Dispensing is unavailable. Verify fountain status and try again.');
                return;
            }
            this.resetModeButtons();
            button.classList.add('selected');
            if (this.dispenseTitle)
                this.dispenseTitle.textContent = label;
            if (this.dispenseStatus)
                this.dispenseStatus.textContent = 'Water flow is active.';
            this.remainingSeconds = 10;
            if (this.countdown)
                this.countdown.textContent = String(this.remainingSeconds);
            if (this.modal)
                this.modal.hidden = false;
            this.clearDispenseTimer();
            this.dispenseTimer = window.setInterval(() => {
                this.remainingSeconds -= 1;
                if (this.countdown) {
                    this.countdown.textContent = String(Math.max(this.remainingSeconds, 0));
                }
                if (this.remainingSeconds <= 0)
                    void this.stopAndClose(false);
            }, 1000);
        }
        catch (error) {
            console.error('The kiosk could not send the dispensing request.', error);
            window.alert('Unable to send dispensing request. Please try again.');
        }
        finally {
            button.disabled = false;
        }
    }
}
new KioskController();
export {};
