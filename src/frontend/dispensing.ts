// Keeps the dispensing event table filtered by temperature mode and event status.
class DispensingFilters {
  private mode = 'all';
  private status = 'all';
  private readonly rows = Array.from(document.querySelectorAll<HTMLTableRowElement>('[data-event-row]'));
  private readonly empty = document.querySelector<HTMLElement>('[data-no-event-results]');

  constructor() {
    document.querySelectorAll<HTMLButtonElement>('[data-event-mode]').forEach((button) => {
      button.addEventListener('click', () => {
        this.mode = button.dataset.eventMode ?? 'all';
        this.setPressed('[data-event-mode]', button);
        this.apply();
      });
    });
    document.querySelectorAll<HTMLButtonElement>('[data-event-status]').forEach((button) => {
      button.addEventListener('click', () => {
        this.status = button.dataset.eventStatus ?? 'all';
        this.setPressed('[data-event-status]', button);
        this.apply();
      });
    });
  }

  private setPressed(selector: string, selected: HTMLButtonElement): void {
    document.querySelectorAll<HTMLButtonElement>(selector).forEach((button) => {
      button.setAttribute('aria-pressed', String(button === selected));
    });
  }

  // Match both selected filters and show the empty state only when nothing remains.
  private apply(): void {
    let visibleRows = 0;
    this.rows.forEach((row) => {
      const matchesMode = this.mode === 'all' || row.dataset.mode === this.mode;
      const matchesStatus = this.status === 'all' || row.dataset.status === this.status;
      const visible = matchesMode && matchesStatus;
      row.hidden = !visible;
      if (visible) visibleRows += 1;
    });
    if (this.empty) this.empty.hidden = visibleRows > 0;
  }
}

function initializeDispensingFilters(): void {
  // The page can be revisited without a reload; avoid binding its buttons twice.
  const page = document.querySelector<HTMLElement>('.dispensing-page');
  if (!page || page.dataset.filtersInitialized === 'true') return;
  page.dataset.filtersInitialized = 'true';
  new DispensingFilters();
}

document.addEventListener('aquaguard:navigate', initializeDispensingFilters);
initializeDispensingFilters();

export {};
