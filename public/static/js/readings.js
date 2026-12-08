"use strict";
// Drives the live reading summary, filters, and paged history table.
class ReadingsController {
    constructor() {
        this.tableBody = document.querySelector('.data-table tbody');
        this.emptyState = document.querySelector('#reading-empty');
        this.startDate = document.querySelector('#reading-from');
        this.endDate = document.querySelector('#reading-to');
        this.validityFilter = document.querySelector('#reading-validity');
        this.previousButton = document.querySelector('#reading-previous');
        this.nextButton = document.querySelector('#reading-next');
        this.records = [];
        this.page = 0;
        this.pageSize = 25;
        this.refreshing = false;
        this.startDate?.addEventListener('change', () => this.resetAndRender());
        this.endDate?.addEventListener('change', () => this.resetAndRender());
        this.validityFilter?.addEventListener('change', () => this.resetAndRender());
        this.previousButton?.addEventListener('click', () => {
            this.page = Math.max(0, this.page - 1);
            this.renderPage();
        });
        this.nextButton?.addEventListener('click', () => {
            this.page += 1;
            this.renderPage();
        });
        document.querySelector('#reading-filters')?.addEventListener('reset', () => {
            this.page = 0;
            window.setTimeout(() => this.renderPage());
        });
        void this.refresh();
        this.timer = window.setInterval(() => {
            if (!document.hidden)
                void this.refresh();
        }, 30000);
    }
    // Stop polling before this page is replaced during in-app navigation.
    dispose() {
        window.clearInterval(this.timer);
    }
    // Keep the table current without overlapping requests or polling hidden tabs.
    async refresh() {
        if (this.refreshing || !this.tableBody)
            return;
        this.refreshing = true;
        try {
            const response = await fetch('/api/readings/history?hours=0', { cache: 'no-store' });
            if (response.redirected) {
                window.location.assign(response.url);
                return;
            }
            if (!response.ok)
                throw new Error(`Reading refresh failed (${response.status}).`);
            this.records = await response.json();
            this.page = 0;
            this.renderPage();
        }
        catch (error) {
            console.error('Unable to refresh reading history.', error);
        }
        finally {
            this.refreshing = false;
        }
    }
    resetAndRender() {
        this.page = 0;
        this.renderPage();
    }
    // Apply local-date and validity filters, then keep the selected page in range.
    renderPage() {
        const newestFirst = this.records;
        const latest = newestFirst[0];
        this.setText('[data-current-reading="ph"]', latest ? latest.ph.toFixed(2) : '—');
        this.setText('[data-current-reading="tds_ppm"]', latest ? latest.tds_ppm.toFixed(1) : '—');
        this.setText('[data-current-reading="turbidity_ntu"]', latest ? latest.turbidity_ntu.toFixed(2) : '—');
        const latestTime = latest
            ? new Intl.DateTimeFormat('en-PH', {
                timeZone: 'Asia/Manila', dateStyle: 'medium', timeStyle: 'short',
            }).format(this.parseTimestamp(latest.timestamp))
            : 'No reading timestamp';
        document.querySelectorAll('.latest-reading-time').forEach((element) => {
            element.textContent = latest ? `Latest reading · ${latestTime}` : latestTime;
        });
        const from = this.startDate?.value ?? '';
        const to = this.endDate?.value ?? '';
        const validity = this.validityFilter?.value ?? 'all';
        const filtered = newestFirst.filter((reading) => {
            const timestamp = new Date(reading.timestamp);
            if (Number.isNaN(timestamp.getTime()))
                return false;
            const localDate = [
                timestamp.getFullYear(),
                String(timestamp.getMonth() + 1).padStart(2, '0'),
                String(timestamp.getDate()).padStart(2, '0'),
            ].join('-');
            return (!from || localDate >= from)
                && (!to || localDate <= to)
                && (validity === 'all' || reading.validity_status === validity);
        });
        const pageCount = Math.max(1, Math.ceil(filtered.length / this.pageSize));
        this.page = Math.min(this.page, pageCount - 1);
        const pageRows = filtered.slice(this.page * this.pageSize, (this.page + 1) * this.pageSize);
        this.setText('#reading-count', `${filtered.length} record${filtered.length === 1 ? '' : 's'}`);
        this.setText('#reading-page-status', filtered.length
            ? `Page ${this.page + 1} of ${pageCount}`
            : 'No matching readings');
        if (this.previousButton)
            this.previousButton.disabled = this.page === 0;
        if (this.nextButton)
            this.nextButton.disabled = this.page >= pageCount - 1;
        if (this.emptyState)
            this.emptyState.hidden = filtered.length > 0;
        if (!this.tableBody)
            return;
        this.tableBody.replaceChildren(...pageRows.map((reading) => this.createRow(reading)));
    }
    createRow(reading) {
        const row = document.createElement('tr');
        const timestamp = new Date(reading.timestamp);
        const dateCell = document.createElement('td');
        dateCell.textContent = Number.isNaN(timestamp.getTime())
            ? '—'
            : timestamp.toLocaleString([], {
                day: '2-digit',
                month: 'short',
                year: 'numeric',
                hour: '2-digit',
                minute: '2-digit',
            });
        const phCell = document.createElement('td');
        const phValue = document.createElement('strong');
        phValue.textContent = reading.ph.toFixed(2);
        phCell.append(phValue);
        const tdsCell = document.createElement('td');
        const tdsValue = document.createElement('strong');
        tdsValue.textContent = reading.tds_ppm.toFixed(1);
        tdsCell.append(tdsValue, document.createTextNode(' ppm'));
        const turbidityCell = document.createElement('td');
        const turbidityValue = document.createElement('strong');
        turbidityValue.textContent = reading.turbidity_ntu.toFixed(2);
        turbidityCell.append(turbidityValue, document.createTextNode(' NTU'));
        const statusCell = document.createElement('td');
        const status = document.createElement('span');
        status.className = `record-status ${reading.validity_status === 'valid' ? 'active' : 'invalid'}`;
        status.textContent = reading.validity_status === 'valid' ? 'Valid' : 'Invalid';
        statusCell.append(status);
        row.append(dateCell, phCell, tdsCell, turbidityCell, statusCell);
        return row;
    }
    setText(selector, value) {
        const element = document.querySelector(selector);
        if (element)
            element.textContent = value;
    }
    parseTimestamp(timestamp) {
        // History timestamps without an offset are UTC, not the browser's local time.
        const includesTimezone = /(?:Z|[+-]\d{2}:\d{2})$/i.test(timestamp);
        return new Date(includesTimezone ? timestamp : `${timestamp}Z`);
    }
}
let activeReadings;
function initializeReadings() {
    // PJAX navigation reuses this module, so tear down the old page's poller first.
    activeReadings?.dispose();
    activeReadings = document.querySelector('#reading-count')
        ? new ReadingsController()
        : undefined;
}
document.addEventListener('aquaguard:navigate', initializeReadings);
initializeReadings();
