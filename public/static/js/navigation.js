// Replaces same-origin page content while leaving browser history and full-page links alone.
class PageNavigator {
    constructor() {
        this.navigationId = 0;
        this.boundBackdrops = new WeakSet();
        this.bindDrawer();
        this.bindBackdropListeners(document.querySelector('[data-nav-backdrop]'));
        document.addEventListener('click', (event) => this.handleClick(event));
        window.addEventListener('popstate', () => void this.navigate(window.location.href, false));
    }
    bindBackdropListeners(backdrop) {
        if (!backdrop || this.boundBackdrops.has(backdrop))
            return;
        const closeOnScrollAttempt = () => {
            if (document.body.classList.contains('nav-drawer-open'))
                this.setDrawerOpen(false);
        };
        backdrop.addEventListener('wheel', closeOnScrollAttempt, { passive: true });
        backdrop.addEventListener('touchmove', closeOnScrollAttempt, { passive: true });
        this.boundBackdrops.add(backdrop);
    }
    bindDrawer() {
        document.addEventListener('click', (event) => {
            if (!(event.target instanceof Element))
                return;
            if (event.target.closest('[data-nav-open]')) {
                this.setDrawerOpen(true);
                return;
            }
            if (event.target.closest('[data-nav-close], [data-nav-backdrop]')) {
                this.setDrawerOpen(false);
                return;
            }
            if (event.target.closest('.sidebar nav a'))
                this.setDrawerOpen(false, false);
        });
        document.addEventListener('keydown', (event) => {
            if (event.key === 'Escape' && document.body.classList.contains('nav-drawer-open'))
                this.setDrawerOpen(false);
        });
        window.addEventListener('resize', () => {
            if (window.innerWidth >= 768)
                this.setDrawerOpen(false, false);
        });
    }
    setDrawerOpen(open, restoreFocus = true) {
        const trigger = document.querySelector('[data-nav-open]');
        const drawer = document.querySelector('.mobile-nav-drawer');
        if (!trigger || !drawer)
            return;
        trigger.setAttribute('aria-expanded', String(open));
        const backdrop = document.querySelector('[data-nav-backdrop]');
        this.bindBackdropListeners(backdrop);
        if (backdrop)
            backdrop.hidden = !open;
        document.documentElement.classList.toggle('nav-drawer-open', open);
        document.body.classList.toggle('nav-drawer-open', open);
        if (open)
            drawer.querySelector('[data-nav-close]')?.focus();
        else if (restoreFocus && window.innerWidth < 768)
            trigger.focus();
    }
    handleClick(event) {
        // Let modified clicks, downloads, and links outside the app use normal browser behavior.
        if (event.defaultPrevented || event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey)
            return;
        if (!(event.target instanceof Element))
            return;
        const link = event.target.closest('.sidebar nav a');
        if (!link || link.target || link.hasAttribute('download'))
            return;
        const target = new URL(link.href, window.location.href);
        if (target.origin !== window.location.origin)
            return;
        if (target.pathname === window.location.pathname && target.search === window.location.search) {
            event.preventDefault();
            return;
        }
        event.preventDefault();
        void this.navigate(target.href, true);
    }
    // Ignore stale responses so a slower earlier click cannot replace a newer page.
    async navigate(url, addHistory) {
        const navigationId = ++this.navigationId;
        try {
            const response = await fetch(url, {
                headers: { Accept: 'text/html', 'X-Requested-With': 'fetch' },
                credentials: 'same-origin',
            });
            if (!response.ok)
                throw new Error(`Page navigation failed (${response.status}).`);
            if (navigationId !== this.navigationId)
                return;
            const finalUrl = new URL(response.url, window.location.href);
            const html = await response.text();
            if (navigationId !== this.navigationId)
                return;
            const nextDocument = new DOMParser().parseFromString(html, 'text/html');
            const nextShell = nextDocument.querySelector('.app-shell');
            const currentShell = document.querySelector('.app-shell');
            if (!nextShell || !currentShell) {
                window.location.assign(finalUrl.href);
                return;
            }
            // Load page-specific CSS before swapping markup to avoid a flash of unstyled content.
            const { addedStyles, previousStyles } = await this.updatePageStyles(nextDocument);
            if (navigationId !== this.navigationId) {
                addedStyles.forEach((style) => style.remove());
                return;
            }
            this.updateFlashLayer(nextDocument);
            const currentDrawer = document.querySelector('.mobile-nav-drawer');
            const nextDrawer = nextDocument.querySelector('.mobile-nav-drawer');
            if (currentDrawer && nextDrawer)
                currentDrawer.replaceWith(nextDrawer);
            const currentBackdrop = document.querySelector('[data-nav-backdrop]');
            const nextBackdrop = nextDocument.querySelector('[data-nav-backdrop]');
            if (currentBackdrop && nextBackdrop) {
                currentBackdrop.replaceWith(nextBackdrop);
                this.bindBackdropListeners(nextBackdrop);
            }
            this.updatePageDialogs(nextDocument);
            currentShell.replaceWith(nextShell);
            document.title = nextDocument.title;
            document.documentElement.lang = nextDocument.documentElement.lang;
            previousStyles.forEach((style) => style.remove());
            if (addHistory)
                window.history.pushState({}, '', finalUrl.href);
            else if (finalUrl.href !== window.location.href)
                window.history.replaceState({}, '', finalUrl.href);
            window.scrollTo({ top: 0, behavior: 'instant' });
            document.dispatchEvent(new Event('aquaguard:navigate'));
        }
        catch (error) {
            if (navigationId !== this.navigationId)
                return;
            console.error('Unable to navigate without reloading the page.', error);
            window.location.assign(url);
        }
    }
    updateFlashLayer(nextDocument) {
        const currentLayer = document.querySelector('#flash-layer');
        const nextLayer = nextDocument.querySelector('#flash-layer');
        if (currentLayer && nextLayer)
            currentLayer.replaceChildren(...Array.from(nextLayer.childNodes, (node) => node.cloneNode(true)));
    }
    updatePageDialogs(nextDocument) {
        document.querySelectorAll('body > dialog').forEach((dialog) => dialog.remove());
        nextDocument.querySelectorAll('body > dialog').forEach((dialog) => {
            document.body.append(document.importNode(dialog, true));
        });
    }
    // Stage new page styles first, then remove only styles the destination no longer needs.
    async updatePageStyles(nextDocument) {
        const currentStyles = document.querySelectorAll('link[data-page-style]');
        const nextStyles = Array.from(nextDocument.querySelectorAll('link[data-page-style]'));
        const currentHrefs = new Set(Array.from(currentStyles, (style) => style.href));
        const nextHrefs = new Set(nextStyles.map((style) => style.href));
        const stylesToLoad = nextStyles.filter((style) => !currentHrefs.has(style.href));
        const pendingStyles = stylesToLoad.map((style) => {
            const link = style.cloneNode(true);
            const ready = new Promise((resolve, reject) => {
                link.addEventListener('load', () => resolve(), { once: true });
                link.addEventListener('error', () => reject(new Error(`Unable to load page styles: ${link.href}`)), { once: true });
                document.head.append(link);
                if (link.sheet)
                    resolve();
            });
            return { link, ready };
        });
        const addedStyles = pendingStyles.map(({ link }) => link);
        try {
            await Promise.all(pendingStyles.map(({ ready }) => ready));
        }
        catch (error) {
            addedStyles.forEach((style) => style.remove());
            throw error;
        }
        return {
            addedStyles,
            previousStyles: Array.from(currentStyles).filter((style) => !nextHrefs.has(style.href)),
        };
    }
}
new PageNavigator();
export {};
