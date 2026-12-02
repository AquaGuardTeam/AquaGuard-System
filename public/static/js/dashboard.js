class DashboardController {
    constructor() {
        this.chart = document.querySelector('#trend-chart');
        this.refreshUrl = document.querySelector('.dashboard-shell')?.dataset.refreshUrl;
        this.refreshing = false;
        this.handleResize = () => this.drawTrendChart();
        window.addEventListener('resize', this.handleResize);
        this.drawTrendChart();
        void this.refresh();
        this.refreshTimer = window.setInterval(() => {
            if (!document.hidden)
                void this.refresh();
        }, 30000);
    }
    dispose() {
        window.clearInterval(this.refreshTimer);
        window.removeEventListener('resize', this.handleResize);
    }
    async refresh() {
        if (!this.refreshUrl || this.refreshing)
            return;
        this.refreshing = true;
        try {
            const response = await fetch(this.refreshUrl, {
                headers: { Accept: 'application/json' },
                cache: 'no-store',
            });
            if (response.redirected) {
                window.location.assign(response.url);
                return;
            }
            if (!response.ok)
                throw new Error(`Dashboard refresh failed (${response.status}).`);
            this.updateDashboard(await response.json());
        }
        catch (error) {
            console.error('Unable to refresh dashboard data.', error);
        }
        finally {
            this.refreshing = false;
        }
    }
    updateDashboard(data) {
        const condition = data.condition || 'Unknown';
        const conditionStrip = document.querySelector('#system-condition');
        const conditionLabel = conditionStrip?.querySelector('[data-condition]');
        if (conditionStrip && conditionLabel) {
            conditionStrip.className = `status-strip ${condition.toLowerCase()}`;
            conditionLabel.textContent = condition;
            const icon = conditionStrip.querySelector('.status-icon i');
            if (icon) {
                const conditionIcons = {
                    Critical: 'fa-triangle-exclamation',
                    Warning: 'fa-circle-exclamation',
                    Normal: 'fa-circle-check',
                };
                icon.className = `fa-solid ${conditionIcons[condition] ?? 'fa-circle-question'}`;
            }
        }
        const deviceStatus = document.querySelector('#device-status');
        if (deviceStatus) {
            deviceStatus.className = `live-status ${data.device_status}`;
            const label = deviceStatus.childNodes[1];
            if (label)
                label.textContent = `Device ${this.toTitleCase(data.device_status)}`;
        }
        const reading = data.reading;
        this.setText('[data-reading-value="ph"]', reading ? reading.ph.toFixed(2) : '—');
        this.setText('[data-reading-value="tds_ppm"]', reading ? reading.tds_ppm.toFixed(0) : '—');
        this.setText('[data-reading-value="turbidity_ntu"]', reading ? reading.turbidity_ntu.toFixed(2) : '—');
        this.setText('#last-updated', reading ? this.formatDateTime(reading.timestamp) : '—');
        this.setText('[data-valve-state]', data.valve ? this.toTitleCase(data.valve.state) : 'Unknown');
        this.setText('[data-valve-feedback]', data.valve ? (data.valve.feedback_available ? 'Feedback available' : 'No feedback') : 'No valve data');
        this.setText('[data-active-filter]', data.active_filter?.filter_type ?? 'No active filter');
        this.setText('[data-filter-installed]', data.active_filter ? `Installed ${this.formatDate(data.active_filter.installed_at)}` : 'None installed');
        this.updateAlerts(data.alerts);
        if (this.chart) {
            this.chart.dataset.history = JSON.stringify(data.history);
            this.drawTrendChart();
        }
    }
    updateAlerts(alerts) {
        const list = document.querySelector('#dashboard-alert-list');
        if (!list)
            return;
        const count = document.querySelector('.alerts-panel .count-badge');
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
    setText(selector, value) {
        const element = document.querySelector(selector);
        if (element)
            element.textContent = value;
    }
    safeSeverity(severity) {
        return ['warning', 'critical'].includes(severity.toLowerCase()) ? severity.toLowerCase() : '';
    }
    toTitleCase(value) {
        return value.replace(/_/g, ' ').replace(/\b\w/g, (letter) => letter.toUpperCase());
    }
    formatDateTime(value) {
        const date = new Date(value);
        if (Number.isNaN(date.getTime()))
            return '—';
        const dateParts = new Intl.DateTimeFormat([], {
            day: '2-digit',
            month: 'short',
            year: 'numeric',
        }).formatToParts(date);
        const part = (type) => dateParts.find((item) => item.type === type)?.value ?? '';
        const time = new Intl.DateTimeFormat([], {
            hour: '2-digit',
            minute: '2-digit',
            hourCycle: 'h23',
        }).format(date);
        return `${part('day')} ${part('month')} ${part('year')} · ${time}`;
    }
    formatDate(value) {
        const date = new Date(value);
        if (Number.isNaN(date.getTime()))
            return '—';
        const parts = new Intl.DateTimeFormat([], {
            day: '2-digit',
            month: 'short',
            year: 'numeric',
        }).formatToParts(date);
        const part = (type) => parts.find((item) => item.type === type)?.value ?? '';
        return `${part('day')} ${part('month')} ${part('year')}`;
    }
    formatAlertTime(value) {
        const date = new Date(value);
        if (Number.isNaN(date.getTime()))
            return '';
        return new Intl.DateTimeFormat([], {
            month: 'short',
            day: '2-digit',
            hour: '2-digit',
            minute: '2-digit',
            hourCycle: 'h23',
        }).format(date);
    }
    readHistory() {
        if (!this.chart)
            return [];
        try {
            const history = JSON.parse(this.chart.dataset.history ?? '[]');
            return Array.isArray(history) ? history : [];
        }
        catch (error) {
            console.error('Unable to read dashboard chart data.', error);
            return [];
        }
    }
    drawTrendChart() {
        if (!this.chart)
            return;
        const rows = this.readHistory();
        const emptyState = document.querySelector('#chart-empty');
        this.chart.hidden = rows.length === 0;
        if (emptyState)
            emptyState.hidden = rows.length > 0;
        if (rows.length === 0)
            return;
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
        const left = 43;
        const right = 43;
        const top = 14;
        const bottom = 25;
        const chartWidth = Math.max(width - left - right, 1);
        const chartHeight = Math.max(height - top - bottom, 1);
        const tdsMaximum = this.getMaximum(rows, 'tds_ppm');
        const turbidityMaximum = this.getMaximum(rows, 'turbidity_ntu');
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
        context.fillStyle = '#718394';
        context.textBaseline = 'alphabetic';
        context.textAlign = 'left';
        context.fillText('ppm', 3, 10);
        context.textAlign = 'right';
        context.fillText('NTU', width - 3, 10);
        const first = rows[0]?.timestamp;
        const last = rows[rows.length - 1]?.timestamp;
        context.textBaseline = 'alphabetic';
        context.textAlign = 'left';
        if (first)
            context.fillText(this.formatTime(first), left, height - 4);
        context.textAlign = 'right';
        if (last)
            context.fillText(this.formatTime(last), width - right, height - 4);
        this.drawSeries(context, rows, 'tds_ppm', '#7a1010', tdsMaximum, left, top, chartWidth, chartHeight);
        this.drawSeries(context, rows, 'turbidity_ntu', '#4b9b89', turbidityMaximum, left, top, chartWidth, chartHeight);
    }
    getMaximum(rows, field) {
        let maximum = 0;
        for (const row of rows) {
            const value = row[field];
            if (typeof value === 'number' && Number.isFinite(value) && value > maximum) {
                maximum = value;
            }
        }
        if (maximum === 0)
            return 1;
        const paddedMaximum = maximum * 1.1;
        const magnitude = 10 ** Math.floor(Math.log10(paddedMaximum));
        const normalized = paddedMaximum / magnitude;
        const step = normalized <= 1 ? 1 : normalized <= 2 ? 2 : normalized <= 5 ? 5 : 10;
        return step * magnitude;
    }
    formatTick(value) {
        if (value >= 10 || Number.isInteger(value))
            return value.toFixed(0);
        return value < 1 ? value.toFixed(2) : value.toFixed(1);
    }
    formatTime(timestamp) {
        const date = new Date(timestamp);
        if (Number.isNaN(date.getTime()))
            return '';
        return date.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
    }
    drawSeries(context, rows, field, color, maximum, left, top, chartWidth, chartHeight) {
        context.strokeStyle = color;
        context.lineWidth = 2;
        context.lineJoin = 'round';
        context.lineCap = 'round';
        context.beginPath();
        let activeSegment = false;
        let validCount = 0;
        let onlyPoint = { x: 0, y: 0 };
        rows.forEach((row, index) => {
            const value = row[field];
            if (typeof value !== 'number' || !Number.isFinite(value) || value < 0) {
                activeSegment = false;
                return;
            }
            const x = left + (index * chartWidth) / Math.max(rows.length - 1, 1);
            const y = top + chartHeight - (value / maximum) * chartHeight;
            validCount += 1;
            onlyPoint = { x, y };
            if (activeSegment)
                context.lineTo(x, y);
            else
                context.moveTo(x, y);
            activeSegment = true;
        });
        context.stroke();
        if (validCount === 1) {
            context.beginPath();
            context.arc(onlyPoint.x, onlyPoint.y, 3, 0, Math.PI * 2);
            context.fillStyle = color;
            context.fill();
        }
    }
}
let activeDashboard;
function initializeDashboard() {
    activeDashboard?.dispose();
    activeDashboard = document.querySelector('.dashboard-shell') ? new DashboardController() : undefined;
}
document.addEventListener('aquaguard:navigate', initializeDashboard);
initializeDashboard();
export {};
