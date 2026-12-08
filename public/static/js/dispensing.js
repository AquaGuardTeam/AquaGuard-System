// Keeps the dispensing event table filtered by temperature mode and event status.
class DispensingFilters {
    constructor() {
        this.mode = 'all';
        this.status = 'all';
        this.rows = Array.from(document.querySelectorAll('[data-event-row]'));
        this.empty = document.querySelector('[data-no-event-results]');
        document.querySelectorAll('[data-event-mode]').forEach((button) => {
            button.addEventListener('click', () => {
                this.mode = button.dataset.eventMode ?? 'all';
                this.setPressed('[data-event-mode]', button);
                this.apply();
            });
        });
        document.querySelectorAll('[data-event-status]').forEach((button) => {
            button.addEventListener('click', () => {
                this.status = button.dataset.eventStatus ?? 'all';
                this.setPressed('[data-event-status]', button);
                this.apply();
            });
        });
    }
    setPressed(selector, selected) {
        document.querySelectorAll(selector).forEach((button) => {
            button.setAttribute('aria-pressed', String(button === selected));
        });
    }
    // Match both selected filters and show the empty state only when nothing remains.
    apply() {
        let visibleRows = 0;
        this.rows.forEach((row) => {
            const matchesMode = this.mode === 'all' || row.dataset.mode === this.mode;
            const matchesStatus = this.status === 'all' || row.dataset.status === this.status;
            const visible = matchesMode && matchesStatus;
            row.hidden = !visible;
            if (visible)
                visibleRows += 1;
        });
        if (this.empty)
            this.empty.hidden = visibleRows > 0;
    }
}
function initializeDispensingFilters() {
    // The page can be revisited without a reload; avoid binding its buttons twice.
    const page = document.querySelector('.dispensing-page');
    if (!page || page.dataset.filtersInitialized === 'true')
        return;
    page.dataset.filtersInitialized = 'true';
    new DispensingFilters();
}
document.addEventListener('aquaguard:navigate', initializeDispensingFilters);
initializeDispensingFilters();
export {};
