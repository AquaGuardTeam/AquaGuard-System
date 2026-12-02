interface ReadingRecord {
  timestamp: string;
  ph: number;
  tds_ppm: number;
  turbidity_ntu: number;
}

class ReadingsController {
  private readonly tableBody = document.querySelector<HTMLTableSectionElement>('.data-table tbody');
  private readonly emptyState = document.querySelector<HTMLElement>('#reading-empty');
  private refreshing = false;
  private readonly timer: number;

  constructor() {
    void this.refresh();
    this.timer = window.setInterval(() => {
      if (!document.hidden) void this.refresh();
    }, 30_000);
  }

  dispose(): void {
    window.clearInterval(this.timer);
  }

  private async refresh(): Promise<void> {
    if (this.refreshing || !this.tableBody) return;
    this.refreshing = true;
    try {
      const response = await fetch('/api/readings/history?hours=24', { cache: 'no-store' });
      if (response.redirected) {
        window.location.assign(response.url);
        return;
      }
      if (!response.ok) throw new Error(`Reading refresh failed (${response.status}).`);

      const readings = await response.json() as ReadingRecord[];
      this.render(readings);
    } catch (error) {
      console.error('Unable to refresh reading history.', error);
    } finally {
      this.refreshing = false;
    }
  }

  private render(readings: ReadingRecord[]): void {
    const newestFirst = readings.slice(-200).reverse();
    const latest = newestFirst[0];
    this.setText('[data-current-reading="ph"]', latest ? latest.ph.toFixed(2) : '—');
    this.setText('[data-current-reading="tds_ppm"]', latest ? latest.tds_ppm.toFixed(1) : '—');
    this.setText('[data-current-reading="turbidity_ntu"]', latest ? latest.turbidity_ntu.toFixed(2) : '—');

    const count = document.querySelector<HTMLElement>('#reading-count');
    if (count) {
      count.textContent = `${newestFirst.length} record${newestFirst.length === 1 ? '' : 's'}`;
    }
    if (this.emptyState) this.emptyState.hidden = newestFirst.length > 0;
    if (!this.tableBody) return;

    this.tableBody.replaceChildren(...newestFirst.map((reading) => this.createRow(reading)));
  }

  private createRow(reading: ReadingRecord): HTMLTableRowElement {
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
    status.className = 'record-status active';
    status.textContent = 'Valid';
    statusCell.append(status);

    row.append(dateCell, phCell, tdsCell, turbidityCell, statusCell);
    return row;
  }

  private setText(selector: string, value: string): void {
    const element = document.querySelector<HTMLElement>(selector);
    if (element) element.textContent = value;
  }
}

let activeReadings: ReadingsController | undefined;

function initializeReadings(): void {
  activeReadings?.dispose();
  activeReadings = document.querySelector('#reading-count')
    ? new ReadingsController()
    : undefined;
}

document.addEventListener('aquaguard:navigate', initializeReadings);
initializeReadings();
