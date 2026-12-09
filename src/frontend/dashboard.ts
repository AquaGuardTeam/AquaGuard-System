interface Reading {
  timestamp: string;
  ph: number;
  tds_ppm: number | null;
  turbidity_ntu: number | null;
}

interface ValveState {
  state: string;
  command: string;
  requested_at: string;
  status: string;
  feedback_available: boolean;
}

interface DashboardResponse {
  condition: string;
  device_status: string;
  device_id: number | null;
  heartbeat_alert: boolean;
  heartbeat_age_seconds: number | null;
  heartbeat_timeout_seconds: number;
  flow_rate_ml_per_second: number;
  alert_summary: {
    unresolved: number;
    critical: number;
    warning: number;
    invalid_readings: number;
  };
  flow_rate_configured: boolean;
  kiosk_maintenance_mode: boolean;
  dispensing: {
    session_count: number;
    estimated_volume_liters: number | null;
    bottle_equivalents: number | null;
    cold_count: number;
    room_temperature_count: number;
    hourly: { hour: number; count: number }[];
    daily: { date: string; count: number }[];
  };
  reading: {
    timestamp: string;
    ph: number;
    tds_ppm: number;
    turbidity_ntu: number;
  } | null;
  history: Reading[];
  alerts: {
    severity: string;
    message: string;
    created_at: string;
  }[];
  valve: ValveState | null;
  active_filter: {
    filter_type: string;
    installed_at: string;
    last_service_at: string;
    days_active: number;
    days_until_service: number;
  } | null;
}

// Keeps the live dashboard and analytics page in sync with their shared API.
class DashboardController {
  private readonly chart = document.querySelector<HTMLCanvasElement>('#trend-chart');
  private readonly refreshUrl = document.querySelector<HTMLElement>('.dashboard-shell')?.dataset.refreshUrl;
  private readonly analyticsPage = document.querySelector('.analytics-shell') !== null;
  private readonly rangeButtons = Array.from(document.querySelectorAll<HTMLButtonElement>('[data-history-hours]'));
  private readonly modeButtons = Array.from(document.querySelectorAll<HTMLButtonElement>('[data-analytics-mode]'));
  private readonly chartTooltip = document.querySelector<HTMLElement>('#chart-tooltip');
  private historyHours = 24;
  private dispensingMode = 'all';
  private chartPlot = { left: 56, right: 43, top: 14, bottom: 25 };
  private refreshing = false;
  private readonly refreshTimer: number;
  private readonly valveRefreshTimer: number;
  private readonly handleResize = (): void => this.drawTrendChart();

  constructor() {
    window.addEventListener('resize', this.handleResize);
    this.bindHistoryRanges();
    this.bindAnalyticsModes();
    this.bindValveControl();
    this.bindFlowRateDialog();
    this.bindChartTooltip();
    this.drawTrendChart();
    this.updateThresholdBars(this.readInitialReading());
    void this.refresh();
    void this.refreshValveStatus();
    this.refreshTimer = window.setInterval(() => {
      if (!document.hidden) void this.refresh();
    }, 30_000);
    this.valveRefreshTimer = window.setInterval(() => {
      if (!document.hidden) void this.refreshValveStatus();
    }, 2_000);
  }

  // Remove page-scoped listeners and polling before PJAX replaces the dashboard.
  dispose(): void {
    window.clearInterval(this.refreshTimer);
    window.clearInterval(this.valveRefreshTimer);
    window.removeEventListener('resize', this.handleResize);
  }

  // Fetch fresh telemetry and, on analytics, include the selected history settings.
  private async refresh(): Promise<void> {
    if (!this.refreshUrl || this.refreshing) return;
    this.refreshing = true;
    try {
      const url = new URL(this.refreshUrl, window.location.origin);
      if (this.analyticsPage) {
        url.searchParams.set('hours', String(this.historyHours));
        url.searchParams.set('mode', this.dispensingMode);
      }
      const response = await fetch(url, {
        headers: { Accept: 'application/json' },
        cache: 'no-store',
      });
      if (response.redirected) {
        window.location.assign(response.url);
        return;
      }
      if (!response.ok) throw new Error(`Dashboard refresh failed (${response.status}).`);
      this.updateDashboard(await response.json() as DashboardResponse);
    } catch (error) {
      console.error('Unable to refresh dashboard data.', error);
    } finally {
      this.refreshing = false;
    }
  }

  // Apply one API snapshot across the status cards, charts, controls, and alert list.
  private updateDashboard(data: DashboardResponse): void {
    const condition = data.condition || 'Unknown';
    const conditionStrip = document.querySelector<HTMLElement>('#system-condition');
    const conditionLabel = conditionStrip?.querySelector<HTMLElement>('[data-condition]');
    if (conditionStrip && conditionLabel) {
      conditionStrip.className = `status-strip ${condition.toLowerCase()}`;
      conditionLabel.textContent = condition;
      const icon = conditionStrip.querySelector<HTMLElement>('.status-icon i');
      if (icon) {
        const conditionIcons: Record<string, string> = {
          Critical: 'fa-triangle-exclamation',
          Warning: 'fa-circle-exclamation',
          Normal: 'fa-circle-check',
        };
        icon.className = `fa-solid ${conditionIcons[condition] ?? 'fa-circle-question'}`;
      }
    }

    const deviceStatus = document.querySelector<HTMLElement>('#device-status');
    if (deviceStatus) {
      deviceStatus.className = `live-status ${data.device_status}`;
      const label = deviceStatus.childNodes[1];
      if (label) label.textContent = `Device ${this.toTitleCase(data.device_status)}`;
    }
    this.updateSharedBadges(data);

    const heartbeatWarning = document.querySelector<HTMLElement>('#heartbeat-warning');
    if (heartbeatWarning) heartbeatWarning.hidden = !data.heartbeat_alert;
    const heartbeatText = document.querySelector<HTMLElement>('#heartbeat-warning-text');
    if (heartbeatText && data.heartbeat_alert) {
      heartbeatText.textContent = data.heartbeat_age_seconds === null
        ? 'No ESP32 telemetry has been received yet.'
        : `No ESP32 telemetry for ${Math.floor(data.heartbeat_age_seconds / 60)}m ${data.heartbeat_age_seconds % 60}s. Expected every ${data.heartbeat_timeout_seconds}s.`;
    }
    const maintenanceButton = document.querySelector<HTMLButtonElement>('[data-maintenance-button]');
    const maintenanceValue = document.querySelector<HTMLInputElement>('[data-maintenance-value]');
    const maintenanceLabel = document.querySelector<HTMLElement>('[data-maintenance-label]');
    if (maintenanceButton && maintenanceValue && maintenanceLabel) {
      maintenanceButton.setAttribute('aria-pressed', String(data.kiosk_maintenance_mode));
      maintenanceValue.value = String(!data.kiosk_maintenance_mode);
      maintenanceLabel.textContent = data.kiosk_maintenance_mode ? 'End kiosk maintenance' : 'Kiosk maintenance';
    }

    const reading = data.reading;
    this.setText('[data-reading-value="ph"]', reading ? reading.ph.toFixed(2) : '—');
    this.setText('[data-reading-value="tds_ppm"]', reading ? reading.tds_ppm.toFixed(0) : '—');
    this.setText('[data-reading-value="turbidity_ntu"]', reading ? reading.turbidity_ntu.toFixed(2) : '—');
    this.setText('#last-updated', reading ? this.formatDateTime(reading.timestamp) : '—');
    this.updateThresholdBars(reading);

    this.updateValve(data.valve);
    this.setText('[data-active-filter]', data.active_filter?.filter_type ?? 'No active filter');
    this.setText(
      '[data-filter-installed]',
      data.active_filter ? `Installed ${this.formatDate(data.active_filter.installed_at)}` : 'None installed',
    );
    this.setText(
      '[data-filter-service]',
      data.active_filter
        ? `${data.active_filter.days_active} days active · ${data.active_filter.days_until_service === 0 ? 'inspection due' : `${data.active_filter.days_until_service} days until inspection`}`
        : 'No inspection scheduled',
    );
    this.setText(
      '[data-filter-last-service]',
      data.active_filter?.last_service_at
        ? `Last service ${this.formatDate(data.active_filter.last_service_at)}`
        : 'No service recorded',
    );
    this.updateDispensing(data);
    this.updateWaterCondition(reading, condition);
    this.updateAlerts(data.alerts);

    if (this.chart) {
      this.chart.dataset.history = JSON.stringify(data.history);
      this.updateHistoryPeriod();
      this.drawTrendChart();
    }
  }

  // These badges appear outside the main dashboard content, including in the sidebar.
  private updateSharedBadges(data: DashboardResponse): void {
    document.querySelectorAll<HTMLElement>('[data-kiosk-state]').forEach((badge) => {
      badge.className = `kiosk-state-badge ${data.kiosk_maintenance_mode ? 'maintenance' : 'active'}`;
      badge.textContent = data.kiosk_maintenance_mode ? 'Kiosk: Maintenance Mode' : 'Kiosk: Active';
    });
    document.querySelectorAll<HTMLElement>('.sidebar nav a[href$="/alerts"]').forEach((link) => {
      let badge = link.querySelector<HTMLElement>('.nav-alert-count');
      if (data.alert_summary.unresolved > 0) {
        if (!badge) {
          badge = document.createElement('span');
          badge.className = 'nav-alert-count';
          link.append(badge);
        }
        badge.textContent = String(data.alert_summary.unresolved);
        badge.setAttribute('aria-label', `${data.alert_summary.unresolved} unresolved alerts`);
      } else {
        badge?.remove();
      }
    });
  }

  // Scale each reading against its display range while keeping the bar within 0–100%.
  private updateThresholdBars(reading: DashboardResponse['reading']): void {
    const setBar = (name: string, value: number, maximum: number, normal: boolean | null): void => {
      const bar = document.querySelector<HTMLElement>(`[data-threshold-bar="${name}"]`);
      if (!bar) return;
      bar.style.width = `${Math.max(0, Math.min(100, value / maximum * 100))}%`;
      bar.classList.toggle('outside-normal', normal === false);
      bar.classList.toggle('no-reading', normal === null);
      const track = bar.parentElement;
      if (normal === null) track?.removeAttribute('aria-valuenow');
      else track?.setAttribute('aria-valuenow', value.toFixed(2));
    };
    setBar('ph', reading?.ph ?? 0, 14, reading ? reading.ph >= 6.5 && reading.ph <= 8.5 : null);
    setBar('tds', reading?.tds_ppm ?? 0, 100, reading ? reading.tds_ppm < 50 : null);
    setBar('turbidity', reading?.turbidity_ntu ?? 0, 10, reading ? reading.turbidity_ntu < 5 : null);
  }

  // Use server-rendered values until the first live refresh arrives.
  private readInitialReading(): DashboardResponse['reading'] {
    const value = (name: string): number | null => {
      const text = document.querySelector<HTMLElement>(`[data-reading-value="${name}"]`)?.textContent ?? '';
      const parsed = Number.parseFloat(text);
      return Number.isFinite(parsed) ? parsed : null;
    };
    const ph = value('ph');
    const tds = value('tds_ppm');
    const turbidity = value('turbidity_ntu');
    return ph === null || tds === null || turbidity === null
      ? null
      : { timestamp: '', ph, tds_ppm: tds, turbidity_ntu: turbidity };
  }

  // The supported ranges are deliberately limited to the buttons rendered on the page.
  private bindHistoryRanges(): void {
    this.rangeButtons.forEach((button) => {
      button.addEventListener('click', () => {
        const hours = Number(button.dataset.historyHours);
        if (![24, 168, 720].includes(hours)) return;
        this.historyHours = hours;
        this.rangeButtons.forEach((item) => item.setAttribute('aria-pressed', String(item === button)));
        this.updateHistoryPeriod();
        void this.refresh();
      });
    });
  }

  // Filter analytics dispensing totals without changing the selected history window.
  private bindAnalyticsModes(): void {
    this.modeButtons.forEach((button) => {
      button.addEventListener('click', () => {
        const mode = button.dataset.analyticsMode;
        if (!mode || !['all', 'cold', 'room_temperature'].includes(mode)) return;
        this.dispensingMode = mode;
        this.modeButtons.forEach((item) => item.setAttribute('aria-pressed', String(item === button)));
        void this.refresh();
      });
    });
  }

  private updateHistoryPeriod(): void {
    const period = this.historyHours === 24 ? 'Past 24 hours'
      : this.historyHours === 168 ? 'Past 7 days' : 'Past 30 days';
    const label = document.querySelector<HTMLElement>('[data-history-period]');
    if (label) label.textContent = period;
    const emptyLabel = document.querySelector<HTMLElement>('[data-chart-empty-label]');
    if (emptyLabel) emptyLabel.textContent = `No readings in the ${period.toLowerCase()}`;
    const dailyLabel = document.querySelector<HTMLElement>('[data-daily-period]');
    if (dailyLabel) dailyLabel.textContent = `${period} · Asia/Manila`;
  }

  // Only a complete reading with every metric in range is ready for dispensing.
  private updateWaterCondition(reading: DashboardResponse['reading'], fallbackCondition: string): void {
    const status = document.querySelector<HTMLElement>('[data-water-condition]');
    if (!status) return;
    const withinNormal = Boolean(
      reading && reading.ph >= 6.5 && reading.ph <= 8.5
      && reading.tds_ppm < 50 && reading.turbidity_ntu < 5,
    );
    const label = status.querySelector<HTMLElement>('[data-water-condition-label]');
    if (label) {
      label.textContent = withinNormal
        ? 'Within Normal Operating Limits — Ready for Dispensing'
        : `${fallbackCondition === 'Critical' ? 'Critical' : 'Warning'} — Dispensing Restricted`;
    }
    status.classList.toggle('within-limits', withinNormal);
    status.classList.toggle('restricted', !withinNormal);
    const indicators: { key: string; okay: boolean; value: number | undefined; normal: string }[] = [
      { key: 'ph', okay: Boolean(reading && reading.ph >= 6.5 && reading.ph <= 8.5), value: reading?.ph, normal: '6.5–8.5' },
      { key: 'tds', okay: Boolean(reading && reading.tds_ppm < 50), value: reading?.tds_ppm, normal: '< 50 ppm' },
      { key: 'turbidity', okay: Boolean(reading && reading.turbidity_ntu < 5), value: reading?.turbidity_ntu, normal: '< 5 NTU' },
    ];
    indicators.forEach((indicator) => {
      const item = status.querySelector<HTMLElement>(`[data-water-indicator="${indicator.key}"]`);
      if (!item) return;
      item.classList.toggle('normal', indicator.okay);
      item.classList.toggle('outside-normal', !indicator.okay);
      const value = item.querySelector<HTMLElement>('[data-indicator-value]');
      if (value) value.textContent = indicator.value === undefined
        ? 'No reading'
        : indicator.key === 'ph'
          ? indicator.value.toFixed(2)
          : indicator.key === 'tds'
            ? `${indicator.value.toFixed(1)} ppm`
            : `${indicator.value.toFixed(2)} NTU`;
      const state = item.querySelector<HTMLElement>('[data-indicator-status]');
      if (state) {
        state.textContent = indicator.okay ? 'Normal' : 'Warning';
        state.classList.toggle('outside-normal', !indicator.okay);
      }
    });
  }

  // Map pointer position to the closest history row using the chart's current plot bounds.
  private bindChartTooltip(): void {
    this.chart?.addEventListener('pointermove', (event) => {
      const rows = this.readHistory();
      if (!rows.length || !this.chartTooltip || !this.chart) return;
      const bounds = this.chart.getBoundingClientRect();
      const position = event.clientX - bounds.left;
      const plotWidth = bounds.width - this.chartPlot.left - this.chartPlot.right;
      const index = Math.max(0, Math.min(rows.length - 1,
        Math.round((position - this.chartPlot.left) / Math.max(1, plotWidth) * Math.max(0, rows.length - 1))));
      const reading = rows[index];
      if (!reading) return;
      const timestamp = new Intl.DateTimeFormat([], {
        timeZone: 'Asia/Manila', dateStyle: 'medium', timeStyle: 'short',
      }).format(this.parseTimestamp(reading.timestamp));
      this.chartTooltip.textContent = [
        timestamp,
        `pH: ${reading.ph.toFixed(2)}`,
        `TDS: ${reading.tds_ppm?.toFixed(1) ?? '—'} ppm`,
        `Turbidity: ${reading.turbidity_ntu?.toFixed(2) ?? '—'} NTU`,
        `Condition: ${this.readingCondition(reading)}`,
      ].join('\n');
      const x = Math.max(8, Math.min(bounds.width - this.chartTooltip.offsetWidth - 8, position + 12));
      this.chartTooltip.style.left = `${x}px`;
      this.chartTooltip.style.top = '12px';
      this.chartTooltip.hidden = false;
    });
    this.chart?.addEventListener('pointerleave', () => {
      if (this.chartTooltip) this.chartTooltip.hidden = true;
    });
  }

  private readingCondition(reading: Reading): string {
    // Missing TDS/turbidity values count as out of range rather than silently passing.
    const outside = [
      reading.ph < 6.5 || reading.ph > 8.5,
      (reading.tds_ppm ?? Infinity) >= 50,
      (reading.turbidity_ntu ?? Infinity) >= 5,
    ].filter(Boolean).length;
    return outside >= 2 ? 'Critical' : outside === 1 ? 'Warning' : 'Normal';
  }

  // Open the manual valve controls and route button commands through the shared sender.
  private bindValveControl(): void {
    const dialog = document.querySelector<HTMLDialogElement>('#valve-control-dialog');
    document.querySelector('[data-open-valve-control]')?.addEventListener('click', () => dialog?.showModal());
    dialog?.querySelector<HTMLButtonElement>('[data-valve-cancel]')?.addEventListener('click', () => dialog.close());
    dialog?.querySelectorAll<HTMLButtonElement>('[data-valve-command]').forEach((button) => {
      button.addEventListener('click', () => void this.sendValveCommand(button.dataset.valveCommand ?? '', dialog));
    });
  }

  // Send only supported valve commands and disable both controls while the request runs.
  private async sendValveCommand(command: string, dialog: HTMLDialogElement): Promise<void> {
    const deviceId = Number(dialog.dataset.deviceId);
    const csrfToken = document.querySelector<HTMLMetaElement>('meta[name="csrf-token"]')?.content;
    if (!['open', 'close'].includes(command) || !deviceId || !csrfToken) return;
    const buttons = Array.from(dialog.querySelectorAll<HTMLButtonElement>('[data-valve-command]'));
    buttons.forEach((button) => { button.disabled = true; });
    try {
      const response = await fetch('/api/control/valve', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', 'X-CSRFToken': csrfToken },
        body: JSON.stringify({ command, device_id: deviceId }),
      });
      if (!response.ok) {
        const failure = await response.json() as { error?: string };
        throw new Error(failure.error ?? `Valve command failed (${response.status}).`);
      }
      const result = await response.json() as { command: string; requested_at: string; feedback_available: boolean };
      this.updateValve({
        state: 'command_issued',
        command: result.command,
        requested_at: result.requested_at,
        status: 'queued',
        feedback_available: result.feedback_available,
      });
      dialog.close();
      document.dispatchEvent(new CustomEvent('aquaguard:flash', {
        detail: { message: `Valve ${command} command queued for the kiosk.`, category: 'success' },
      }));
      void this.refresh();
    } catch (error) {
      console.error('Unable to send valve command.', error);
      document.dispatchEvent(new CustomEvent('aquaguard:flash', {
        detail: {
          message: error instanceof Error ? error.message : 'Valve command could not be sent.',
          category: 'danger',
        },
      }));
    } finally {
      buttons.forEach((button) => { button.disabled = false; });
    }
  }

  private updateValve(valve: ValveState | null): void {
    const command = valve?.command;
    const stateCommand = valve?.status === 'auto_closed' ? 'close' : command;
    const label = command
      ? this.toTitleCase(stateCommand ?? command)
      : 'Unknown';
    const badge = document.querySelector<HTMLElement>('[data-valve-state-badge]');
    if (badge) {
      badge.textContent = label;
      badge.classList.remove('open', 'closed', 'unknown');
      badge.classList.add(stateCommand === 'open' || stateCommand === 'close' ? stateCommand : 'unknown');
    }
    this.setText('[data-valve-state]', label);
    this.setText('[data-valve-command-text]', valve ? this.valveStatusText(valve) : 'No valve command recorded');
    const time = document.querySelector<HTMLTimeElement>('[data-valve-command-time]');
    const separator = document.querySelector<HTMLElement>('[data-valve-time-separator]');
    if (time) {
      time.hidden = !valve;
      if (valve) {
        time.dateTime = valve.requested_at;
        time.textContent = this.formatDateTime(valve.requested_at);
      } else {
        time.removeAttribute('datetime');
        time.textContent = '';
      }
    }
    if (separator) separator.hidden = !valve;
    const feedback = valve?.feedback_available
      ? 'Physical position feedback available'
      : 'No physical position sensor';
    this.setText('[data-valve-feedback]', feedback);

    const dialogBadge = document.querySelector<HTMLElement>('[data-dialog-valve-state]');
    if (dialogBadge) {
      dialogBadge.textContent = label;
      dialogBadge.classList.remove('open', 'closed', 'unknown');
      dialogBadge.classList.add(stateCommand === 'open' || stateCommand === 'close' ? stateCommand : 'unknown');
    }
    this.setText('[data-dialog-valve-time]', valve
      ? `Last command · ${this.formatDateTime(valve.requested_at)}`
      : 'No valve command recorded');
    this.setText('[data-dialog-valve-command-status]', valve ? this.valveStatusText(valve) : 'No command has been sent');
    this.setText('[data-dialog-valve-feedback]', valve?.feedback_available
      ? 'Physical position feedback available'
      : 'No hardware position feedback');
  }

  private async refreshValveStatus(): Promise<void> {
    try {
      const response = await fetch('/api/control/status', { cache: 'no-store' });
      if (!response.ok) throw new Error(`Valve status request failed (${response.status}).`);
      const status = await response.json() as Partial<ValveState> & { command?: string | null };
      if (!status.command || !status.requested_at) {
        this.updateValve(null);
        return;
      }
      this.updateValve({
        state: status.state ?? status.status ?? 'unknown',
        command: status.command,
        requested_at: status.requested_at,
        status: status.status ?? 'unknown',
        feedback_available: status.feedback_available ?? false,
      });
    } catch (error) {
      console.warn('Valve command status is unavailable.', error);
    }
  }

  private valveStatusText(valve: ValveState): string {
    const command = this.toTitleCase(valve.command);
    switch (valve.status) {
      case 'queued': return `${command} command pending delivery`;
      case 'applied': return `${command} command applied by kiosk`;
      case 'rejected': return `${command} command rejected by kiosk`;
      case 'expired': return `${command} command expired before delivery`;
      case 'superseded': return `${command} command replaced by a newer command`;
      case 'auto_closed': return 'Valve closed by the ESP32 safety limit';
      default: return `${command} command recorded`;
    }
  }

  // Estimated volume stays uncalibrated until a pump flow rate has been configured.
  private updateDispensing(data: DashboardResponse): void {
    const summary = data.dispensing;
    this.setText('#dispense-session-count', String(summary.session_count));
    const estimatedVolume = summary.estimated_volume_liters === null
      ? 'Not calibrated'
      : `${summary.estimated_volume_liters.toFixed(2)} L`;
    this.setText('#dispense-volume', estimatedVolume);
    this.setText('#estimated-volume-served', estimatedVolume);
    this.setText('#bottles-saved', summary.bottle_equivalents === null
      ? 'Not calibrated'
      : summary.bottle_equivalents.toFixed(1).replace(/\.0$/, ''));
    this.setText('#dispense-calibration-note', data.flow_rate_configured
      ? `At ${data.flow_rate_ml_per_second.toFixed(1)} mL/s`
      : 'Configure pump flow rate to estimate liters');
    this.setText('#estimated-volume-subtitle', data.flow_rate_configured
      ? `At ${data.flow_rate_ml_per_second.toFixed(1)} mL/s`
      : 'Configure pump flow rate to estimate liters');
    this.setText('#cold-usage-count', String(summary.cold_count));
    this.setText('#room-usage-count', String(summary.room_temperature_count));
    const totalCount = summary.cold_count + summary.room_temperature_count;
    const total = Math.max(1, totalCount);
    const coldBar = document.querySelector<HTMLElement>('#cold-usage-bar');
    const roomBar = document.querySelector<HTMLElement>('#room-usage-bar');
    if (coldBar) coldBar.style.width = `${summary.cold_count / total * 100}%`;
    if (roomBar) roomBar.style.width = `${summary.room_temperature_count / total * 100}%`;
    this.setText('#cold-usage-percent', `${Math.round(summary.cold_count / total * 100)}%`);
    this.setText('#room-usage-percent', `${Math.round(summary.room_temperature_count / total * 100)}%`);
    this.setText('#temperature-mix-total', `${totalCount} completed servings`);
    this.renderUsageBars('#hourly-usage-bars', summary.hourly.map((item) => ({
      label: this.formatDemandHour(item.hour),
      count: item.count,
    })));
    this.renderUsageBars('#daily-usage-bars', summary.daily.map((item) => ({
      label: item.date.slice(5),
      count: item.count,
    })));
  }

  // Keep the form's return destination and current value aligned with its opener.
  private bindFlowRateDialog(): void {
    const dialog = document.querySelector<HTMLDialogElement>('#flow-rate-dialog');
    const input = dialog?.querySelector<HTMLInputElement>('#flow-rate-input');
    dialog?.querySelector('[data-close-dialog]')?.addEventListener('click', () => dialog.close());
    dialog?.addEventListener('click', (event) => {
      if (event.target === dialog) dialog.close();
    });
    document.querySelectorAll<HTMLButtonElement>('[data-open-flow-rate]').forEach((button) => {
      button.addEventListener('click', () => {
        const returnTo = dialog?.querySelector<HTMLInputElement>('input[name="return_to"]');
        if (input) input.value = button.dataset.flowRate ?? '0';
        if (returnTo) returnTo.value = button.dataset.returnTo ?? 'analytics';
        dialog?.showModal();
        input?.focus();
      });
    });
  }

  // Show the matching empty state instead of a zero-height chart when there's no activity.
  private renderUsageBars(selector: string, rows: { label: string; count: number }[]): void {
    const chart = document.querySelector<HTMLElement>(selector);
    if (!chart) return;
    const isEmpty = rows.every((row) => row.count === 0);
    chart.hidden = isEmpty;
    const emptyState = document.querySelector<HTMLElement>(
      `[data-usage-empty="${selector === '#hourly-usage-bars' ? 'hourly' : 'daily'}"]`,
    );
    if (emptyState) emptyState.hidden = !isEmpty;
    if (isEmpty) {
      chart.replaceChildren();
      const peakSelector = selector === '#hourly-usage-bars' ? '[data-hourly-peak]' : '[data-daily-peak]';
      const peak = document.querySelector<HTMLElement>(peakSelector);
      if (peak) peak.textContent = '0';
      return;
    }
    const maximum = Math.max(1, ...rows.map((row) => row.count));
    const peakSelector = selector === '#hourly-usage-bars' ? '[data-hourly-peak]' : '[data-daily-peak]';
    const peak = document.querySelector<HTMLElement>(peakSelector);
    if (peak) peak.textContent = String(maximum);
    chart.replaceChildren(...rows.map((row) => {
      const column = document.createElement('div');
      column.className = 'usage-bar-column';
      const value = document.createElement('span');
      value.className = 'usage-bar-value';
      value.textContent = row.count ? String(row.count) : '';
      const bar = document.createElement('span');
      bar.className = 'usage-bar';
      bar.style.height = `${Math.max(3, row.count / maximum * 100)}%`;
      bar.title = `${row.count} completed serving${row.count === 1 ? '' : 's'}`;
      const label = document.createElement('small');
      label.textContent = row.label;
      column.append(value, bar, label);
      return column;
    }));
  }

  // Rebuild recent alert rows from text nodes so API messages remain plain text.
  private updateAlerts(alerts: DashboardResponse['alerts']): void {
    const list = document.querySelector<HTMLElement>('#dashboard-alert-list');
    if (!list) return;
    const count = document.querySelector<HTMLElement>('.alerts-panel .count-badge');
    if (count) {
      count.textContent = String(alerts.length);
      count.setAttribute('aria-label', `${alerts.length} recent alerts`);
    }
    list.replaceChildren();
    if (alerts.length === 0) {
      const empty = document.createElement('div');
      empty.className = 'empty-state';
      const icon = document.createElement('i');
      icon.className = 'fa-solid fa-shield-halved';
      const label = document.createElement('strong');
      label.textContent = 'No recent alerts';
      empty.append(icon, label);
      list.append(empty);
      return;
    }

    for (const alert of alerts) {
      const row = document.createElement('div');
      row.className = 'alert-row';
      const dot = document.createElement('span');
      dot.className = `alert-dot ${this.safeSeverity(alert.severity)}`;
      const content = document.createElement('div');
      const message = document.createElement('strong');
      message.textContent = alert.message;
      const timestamp = document.createElement('small');
      timestamp.textContent = this.formatAlertTime(alert.created_at);
      content.append(message, timestamp);
      row.append(dot, content);
      list.append(row);
    }
  }

  private setText(selector: string, value: string): void {
    const element = document.querySelector<HTMLElement>(selector);
    if (element) element.textContent = value;
  }

  private safeSeverity(severity: string): string {
    // Only known severity classes are allowed to reach the row's class attribute.
    return ['warning', 'critical'].includes(severity.toLowerCase()) ? severity.toLowerCase() : '';
  }

  private toTitleCase(value: string): string {
    return value.replace(/_/g, ' ').replace(/\b\w/g, (letter) => letter.toUpperCase());
  }

  private formatDateTime(value: string): string {
    const date = new Date(value);
    if (Number.isNaN(date.getTime())) return '—';
    const dateParts = new Intl.DateTimeFormat([], {
      day: '2-digit',
      month: 'short',
      year: 'numeric',
    }).formatToParts(date);
    const part = (type: Intl.DateTimeFormatPartTypes): string =>
      dateParts.find((item) => item.type === type)?.value ?? '';
    const time = new Intl.DateTimeFormat([], {
      hour: '2-digit',
      minute: '2-digit',
      hourCycle: 'h23',
    }).format(date);
    return `${part('day')} ${part('month')} ${part('year')} · ${time}`;
  }

  private formatDate(value: string): string {
    const date = new Date(value);
    if (Number.isNaN(date.getTime())) return '—';
    const parts = new Intl.DateTimeFormat([], {
      day: '2-digit',
      month: 'short',
      year: 'numeric',
    }).formatToParts(date);
    const part = (type: Intl.DateTimeFormatPartTypes): string =>
      parts.find((item) => item.type === type)?.value ?? '';
    return `${part('day')} ${part('month')} ${part('year')}`;
  }

  private formatDemandHour(hour: number): string {
    return String(hour).padStart(2, '0');
  }

  private formatAlertTime(value: string): string {
    const date = new Date(value);
    if (Number.isNaN(date.getTime())) return '';
    return new Intl.DateTimeFormat([], {
      month: 'short',
      day: '2-digit',
      hour: '2-digit',
      minute: '2-digit',
      hourCycle: 'h23',
    }).format(date);
  }

  // Chart data lives on the canvas so redraws and tooltips use the same snapshot.
  private readHistory(): Reading[] {
    if (!this.chart) return [];
    try {
      const history = JSON.parse(this.chart.dataset.history ?? '[]') as Reading[];
      return Array.isArray(history) ? history : [];
    } catch (error) {
      console.error('Unable to read dashboard chart data.', error);
      return [];
    }
  }

  // Draw both metrics on one canvas with separate left/right scales and warning lines.
  private drawTrendChart(): void {
    if (!this.chart) return;

    const rows = this.readHistory();
    const emptyState = document.querySelector<HTMLElement>('#chart-empty');
    this.chart.hidden = rows.length === 0;
    if (emptyState) emptyState.hidden = rows.length > 0;
    if (rows.length === 0) return;

    const context = this.chart.getContext('2d');
    if (!context) {
      console.error('Unable to draw the readings chart: canvas is unavailable.');
      return;
    }

    const bounds = this.chart.getBoundingClientRect();
    const pixelRatio = window.devicePixelRatio || 1;
    this.chart.width = Math.round(bounds.width * pixelRatio);
    this.chart.height = Math.round(bounds.height * pixelRatio);
    context.setTransform(pixelRatio, 0, 0, pixelRatio, 0, 0);

    const width = bounds.width;
    const height = bounds.height;
    context.clearRect(0, 0, width, height);

    const left = 56;
    const right = 43;
    const top = 14;
    const bottom = 25;
    const chartWidth = Math.max(width - left - right, 1);
    const chartHeight = Math.max(height - top - bottom, 1);
    this.chartPlot = { left, right, top, bottom };
    const tdsMaximum = Math.max(55, this.getMaximum(rows, 'tds_ppm'));
    const turbidityMaximum = Math.max(5.5, this.getMaximum(rows, 'turbidity_ntu'));

    context.font = '10px "Segoe UI", Arial, sans-serif';
    context.fillStyle = '#718394';
    context.textBaseline = 'middle';
    context.textAlign = 'right';
    context.strokeStyle = '#e8edf0';
    context.lineWidth = 1;
    for (let index = 0; index <= 4; index += 1) {
      const ratio = index / 4;
      const y = top + ratio * chartHeight;
      context.beginPath();
      context.moveTo(left, y);
      context.lineTo(width - right, y);
      context.stroke();
      context.fillText(this.formatTick(tdsMaximum * (1 - ratio)), left - 7, y);
      context.textAlign = 'left';
      context.fillText(this.formatTick(turbidityMaximum * (1 - ratio)), width - right + 7, y);
      context.textAlign = 'right';
    }

    const drawThreshold = (value: number, maximum: number, color: string, label: string): void => {
      const y = top + chartHeight - (value / maximum) * chartHeight;
      context.save();
      context.setLineDash([5, 4]);
      context.strokeStyle = color;
      context.lineWidth = 1;
      context.beginPath();
      context.moveTo(left, y);
      context.lineTo(width - right, y);
      context.stroke();
      context.setLineDash([]);
      context.fillStyle = color;
      context.font = '9px "Segoe UI", Arial, sans-serif';
      context.textAlign = 'left';
      context.textBaseline = 'bottom';
      context.fillText(label, left + 4, y - 2);
      context.restore();
    };
    drawThreshold(50, tdsMaximum, '#94651b', 'TDS warning 50 ppm');
    drawThreshold(5, turbidityMaximum, '#397c70', 'Turbidity warning 5 NTU');

    const tickIndexes = new Set<number>([0, rows.length - 1]);
    const tickStep = Math.max(1, Math.ceil((rows.length - 1) / 5));
    for (let index = tickStep; index < rows.length - 1; index += tickStep) {
      tickIndexes.add(index);
    }
    context.textBaseline = 'alphabetic';
    [...tickIndexes].sort((a, b) => a - b).forEach((index) => {
      const x = left + index / Math.max(1, rows.length - 1) * chartWidth;
      context.textAlign = index === 0 ? 'left' : index === rows.length - 1 ? 'right' : 'center';
      context.fillText(this.formatTime(rows[index].timestamp), x, height - 4);
    });

    this.drawSeries(context, rows, 'tds_ppm', '#7a1010', tdsMaximum, left, top, chartWidth, chartHeight);
    this.drawSeries(context, rows, 'turbidity_ntu', '#4b9b89', turbidityMaximum, left, top, chartWidth, chartHeight);
  }

  // Round the chart ceiling to a readable tick interval after adding a little headroom.
  private getMaximum(rows: Reading[], field: keyof Reading): number {
    let maximum = 0;
    for (const row of rows) {
      const value = row[field];
      if (typeof value === 'number' && Number.isFinite(value) && value > maximum) {
        maximum = value;
      }
    }

    if (maximum === 0) return 1;

    const paddedMaximum = maximum * 1.1;
    const magnitude = 10 ** Math.floor(Math.log10(paddedMaximum));
    const normalized = paddedMaximum / magnitude;
    const step = normalized <= 1 ? 1 : normalized <= 2 ? 2 : normalized <= 5 ? 5 : 10;
    return step * magnitude;
  }

  private formatTick(value: number): string {
    if (value >= 10 || Number.isInteger(value)) return value.toFixed(0);
    return value < 1 ? value.toFixed(2) : value.toFixed(1);
  }

  private formatTime(timestamp: string): string {
    const date = this.parseTimestamp(timestamp);
    if (Number.isNaN(date.getTime())) return '';
    return date.toLocaleTimeString('en-PH', {
      timeZone: 'Asia/Manila', hour: '2-digit', minute: '2-digit',
    });
  }

  private parseTimestamp(timestamp: string): Date {
    // API timestamps without a timezone suffix are UTC; display them consistently in Manila time.
    const includesTimezone = /(?:Z|[+-]\d{2}:\d{2})$/i.test(timestamp);
    return new Date(includesTimezone ? timestamp : `${timestamp}Z`);
  }

  // Plot valid samples, adding a light area fill and a visible dot for one-sample series.
  private drawSeries(
    context: CanvasRenderingContext2D,
    rows: Reading[],
    field: keyof Reading,
    color: string,
    maximum: number,
    left: number,
    top: number,
    chartWidth: number,
    chartHeight: number,
  ): void {
    const points = rows.map((row, index) => {
      const value = row[field];
      if (typeof value !== 'number' || !Number.isFinite(value) || value < 0) return null;
      const x = left + (index * chartWidth) / Math.max(rows.length - 1, 1);
      const y = top + chartHeight - (value / maximum) * chartHeight;
      return { x, y };
    });
    const validPoints = points.filter((point): point is { x: number; y: number } => point !== null);
    if (!validPoints.length) return;
    const gradient = context.createLinearGradient(0, top, 0, top + chartHeight);
    gradient.addColorStop(0, color === '#7a1010' ? 'rgba(122, 16, 16, 0.18)' : 'rgba(75, 155, 137, 0.18)');
    gradient.addColorStop(1, color === '#7a1010' ? 'rgba(122, 16, 16, 0.01)' : 'rgba(75, 155, 137, 0.01)');
    context.beginPath();
    validPoints.forEach((point, index) => {
      if (index === 0) context.moveTo(point.x, point.y);
      else context.lineTo(point.x, point.y);
    });
    if (validPoints.length > 1) {
      context.lineTo(validPoints[validPoints.length - 1].x, top + chartHeight);
      context.lineTo(validPoints[0].x, top + chartHeight);
      context.closePath();
      context.fillStyle = gradient;
      context.fill();
    }

    context.strokeStyle = color;
    context.lineWidth = 2;
    context.lineJoin = 'round';
    context.lineCap = 'round';
    context.beginPath();
    validPoints.forEach((point, index) => {
      if (index === 0) context.moveTo(point.x, point.y);
      else context.lineTo(point.x, point.y);
    });
    context.stroke();

    if (validPoints.length === 1) {
      context.beginPath();
      context.arc(validPoints[0].x, validPoints[0].y, 3, 0, Math.PI * 2);
      context.fillStyle = color;
      context.fill();
    }
  }
}

let activeDashboard: DashboardController | undefined;

function initializeDashboard(): void {
  // A page swap must dispose the old poller before creating the next controller.
  activeDashboard?.dispose();
  activeDashboard = document.querySelector('.dashboard-shell') ? new DashboardController() : undefined;
}

document.addEventListener('aquaguard:navigate', initializeDashboard);
initializeDashboard();

export {};
