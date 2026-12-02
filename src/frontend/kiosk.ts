type Condition = 'Normal' | 'Warning' | 'Critical' | 'Unknown';
type DispensingMode = 'cold' | 'room_temperature';

interface KioskStatus {
  condition: Condition;
  ph: number | null;
  tds_ppm: number | null;
  turbidity_ntu: number | null;
}

function isCondition(value: unknown): value is Condition {
  return value === 'Normal' || value === 'Warning' || value === 'Critical' || value === 'Unknown';
}

function isReading(value: unknown): value is number | null {
  return value === null || (typeof value === 'number' && Number.isFinite(value));
}

function isKioskStatus(value: unknown): value is KioskStatus {
  if (typeof value !== 'object' || value === null) return false;
  const status = value as Record<string, unknown>;
  return isCondition(status.condition)
    && isReading(status.ph)
    && isReading(status.tds_ppm)
    && isReading(status.turbidity_ntu);
}

class KioskController {
  private readonly clock = document.querySelector<HTMLElement>('#kiosk-clock');
  private readonly statusPanel = document.querySelector<HTMLElement>('.kiosk-status');
  private readonly statusIcon = this.statusPanel?.querySelector<HTMLElement>('.kiosk-status-icon i');
  private readonly statusLabel = this.statusPanel?.querySelector<HTMLElement>('strong');
  private readonly readingValues = {
    ph: document.querySelector<HTMLElement>('[data-reading-value="ph"]'),
    tds: document.querySelector<HTMLElement>('[data-reading-value="tds"]'),
    turbidity: document.querySelector<HTMLElement>('[data-reading-value="turbidity"]'),
  };
  private readonly modal = document.querySelector<HTMLElement>('#dispense-modal');
  private readonly dispenseTitle = document.querySelector<HTMLElement>('#dispense-title');
  private readonly countdown = document.querySelector<HTMLElement>('#dispense-countdown');
  private readonly dispenseStatus = document.querySelector<HTMLElement>('#dispense-status');
  private readonly stopButton = document.querySelector<HTMLButtonElement>('#stop-dispensing');
  private readonly modeButtons = Array.from(
    document.querySelectorAll<HTMLButtonElement>('.kiosk-modes button'),
  );
  private readonly iconByCondition: Record<Condition, string> = {
    Normal: 'fa-circle-check',
    Warning: 'fa-circle-exclamation',
    Critical: 'fa-triangle-exclamation',
    Unknown: 'fa-circle-question',
  };
  private dispenseTimer: number | undefined;
  private remainingSeconds = 10;

  constructor() {
    this.bindEvents();
    this.updateClock();
    window.setInterval(() => this.updateClock(), 1_000);
    void this.refreshStatus();
    window.setInterval(() => void this.refreshStatus(), 15_000);
  }

  private bindEvents(): void {
    this.modeButtons.forEach((button) => {
      button.addEventListener('click', () => {
        const isCold = button.id === 'cold-mode';
        void this.startDispensing(
          button,
          isCold ? 'cold' : 'room_temperature',
          isCold ? 'Cold water' : 'Room-temperature water',
        );
      });
    });

    this.stopButton?.addEventListener('click', () => void this.stopAndClose(true));
  }

  private updateClock(): void {
    if (!this.clock) return;
    this.clock.textContent = new Date().toLocaleTimeString([], {
      hour: '2-digit',
      minute: '2-digit',
    });
  }

  private formatReading(value: number | null, digits: number): string {
    return value === null || !Number.isFinite(value) ? '—' : value.toFixed(digits);
  }

  // Update
  private updateStatus(data: KioskStatus): void {
    if (!this.statusPanel || !this.statusLabel || !this.statusIcon) return;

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

  private async refreshStatus(): Promise<void> {
    try {
      const response = await fetch('/api/kiosk/status', { cache: 'no-store' });
      if (!response.ok) {
        throw new Error(`Kiosk status request failed (${response.status}).`);
      }

      const data: unknown = await response.json();
      if (!isKioskStatus(data)) {
        throw new Error('Kiosk status response has an unexpected format.');
      }

      this.updateStatus(data);
    } catch (error) {
      console.warn('Kiosk status is temporarily unavailable.', error);
    }
  }

  private clearDispenseTimer(): void {
    if (this.dispenseTimer !== undefined) {
      window.clearInterval(this.dispenseTimer);
      this.dispenseTimer = undefined;
    }
  }

  private resetModeButtons(): void {
    this.modeButtons.forEach((button) => button.classList.remove('selected'));
  }

  private async stopAndClose(stoppedByUser: boolean): Promise<void> {
    this.clearDispenseTimer();
    if (!this.dispenseStatus || !this.modal) return;

    try {
      const response = await fetch('/api/control/dispensing/stop', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: '{}',
      });
      if (!response.ok) {
        throw new Error(`Stop request failed (${response.status}).`);
      }
    } catch (error) {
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

  private async startDispensing(
    button: HTMLButtonElement,
    mode: DispensingMode,
    label: string,
  ): Promise<void> {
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
      if (this.dispenseTitle) this.dispenseTitle.textContent = label;
      if (this.dispenseStatus) this.dispenseStatus.textContent = 'Water flow is active.';
      this.remainingSeconds = 10;
      if (this.countdown) this.countdown.textContent = String(this.remainingSeconds);
      if (this.modal) this.modal.hidden = false;

      this.clearDispenseTimer();
      this.dispenseTimer = window.setInterval(() => {
        this.remainingSeconds -= 1;
        if (this.countdown) {
          this.countdown.textContent = String(Math.max(this.remainingSeconds, 0));
        }
        if (this.remainingSeconds <= 0) void this.stopAndClose(false);
      }, 1_000);
    } catch (error) {
      console.error('The kiosk could not send the dispensing request.', error);
      window.alert('Unable to send dispensing request. Please try again.');
    } finally {
      button.disabled = false;
    }
  }
}

new KioskController();

export {};
