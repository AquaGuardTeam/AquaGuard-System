interface Reading {
  tds_ppm: number | null;
  turbidity_ntu: number | null;
}

declare global {
  interface Window {
    AQUAGUARD_HISTORY?: Reading[];
  }
}

class DashboardController {
  private readonly chart = document.querySelector<HTMLCanvasElement>('#trend-chart');

  constructor() {
    window.addEventListener('load', () => this.drawTrendChart());
    window.addEventListener('resize', () => this.drawTrendChart());

    if (document.querySelector('.workspace')) {
      window.setInterval(() => window.location.reload(), 30_000);
    }
  }

  private drawTrendChart(): void {
    if (!this.chart) return;

    const context = this.chart.getContext('2d');
    if (!context) {
      console.error('Unable to draw the readings chart: canvas is unavailable.');
      return;
    }

    const rows = window.AQUAGUARD_HISTORY ?? [];
    if (rows.length === 0) return;

    const bounds = this.chart.getBoundingClientRect();
    const pixelRatio = window.devicePixelRatio || 1;
    this.chart.width = Math.round(bounds.width * pixelRatio);
    this.chart.height = Math.round(bounds.height * pixelRatio);
    context.setTransform(pixelRatio, 0, 0, pixelRatio, 0, 0);

    const width = bounds.width;
    const height = bounds.height;
    context.clearRect(0, 0, width, height);

    context.strokeStyle = '#edf1f5';
    context.lineWidth = 1;
    for (let index = 0; index <= 4; index += 1) {
      const y = 10 + (index * (height - 30)) / 4;
      context.beginPath();
      context.moveTo(34, y);
      context.lineTo(width - 8, y);
      context.stroke();
    }

    this.drawSeries(context, rows, 'tds_ppm', '#7a1010', 200, width, height);
    this.drawSeries(context, rows, 'turbidity_ntu', '#67b7a3', 20, width, height);
  }

  private drawSeries(
    context: CanvasRenderingContext2D,
    rows: Reading[],
    field: keyof Reading,
    color: string,
    maximum: number,
    width: number,
    height: number,
  ): void {
    context.strokeStyle = color;
    context.lineWidth = 2;
    context.beginPath();

    rows.forEach((row, index) => {
      const x = 34 + (index * (width - 42)) / Math.max(rows.length - 1, 1);
      const value = row[field] ?? 0;
      const y = height - 20 - (value / maximum) * (height - 35);
      if (index === 0) context.moveTo(x, y);
      else context.lineTo(x, y);
    });

    context.stroke();
  }
}

new DashboardController();

export {};
