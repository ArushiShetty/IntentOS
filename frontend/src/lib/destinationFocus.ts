export interface DestinationFocusRequest {
  id: number;
  route: string;
  selectors: string[];
  highlightAllSelector?: string;
}

export interface DestinationSelectorInput {
  objective?: string | null;
  targetService?: string | null;
  txReference?: string | null;
  ticketIds?: string[];
  selectedTicketId?: string | null;
  expandedRunId?: string | null;
}

export function resolveDestinationSelectors(input: DestinationSelectorInput): {
  selectors: string[];
  highlightAllSelector?: string;
} {
  const obj = input.objective || '';
  const svc = input.targetService || '';

  if (obj === 'investigate_payment') {
    const rowSel = input.txReference ? `tr[data-testid="tx-row-${input.txReference}"]` : null;
    return {
      selectors: [
        '[data-testid="transaction-detail-panel"]',
        ...(rowSel ? [rowSel] : []),
        '[data-testid="payments-results"]',
      ],
      highlightAllSelector: rowSel ?? undefined,
    };
  }

  if (obj === 'filter_payments' || svc === 'transactions') {
    return {
      selectors: ['[data-testid="payments-results"]', '[data-testid="payments-metrics"]'],
    };
  }

  if (
    obj === 'open_linked_ticket' ||
    obj === 'list_tickets' ||
    obj === 'triage_failed_payments' ||
    obj === 'resolve_ticket' ||
    svc === 'tickets'
  ) {
    const selRow = input.selectedTicketId ? `tr[data-testid="ticket-row-${input.selectedTicketId}"]` : null;
    const selectors = [
      ...(input.selectedTicketId ? ['[data-testid="ticket-detail-panel"]'] : []),
      ...(selRow ? [selRow] : []),
      ...(input.ticketIds && input.ticketIds.length > 0 ? ['tr.highlighted-row'] : []),
      'tr.highlighted-row',
      '[data-testid="ticket-detail-panel"]',
      '[data-testid="support-results"]',
    ];
    return {
      selectors: Array.from(new Set(selectors)),
      highlightAllSelector: selRow || 'tr.highlighted-row',
    };
  }

  if (obj === 'compare_products' || svc === 'products') {
    return {
      selectors: [
        '[data-testid="product-comparison-panel"]',
        '[data-testid="products-grid"]',
        '[data-testid="products-empty"]',
      ],
    };
  }

  if (obj === 'monthly_report' || svc === 'reports') {
    return {
      selectors: ['[data-testid="report-heading"]', '[data-testid="report-summary-panel"]'],
      highlightAllSelector: '[data-testid="report-summary-panel"]',
    };
  }

  if (obj === 'query_activity' || svc === 'history') {
    const runRow = input.expandedRunId ? `tr[data-testid="activity-row-${input.expandedRunId}"]` : null;
    return {
      selectors: [
        '[data-testid="run-timeline-drawer"]',
        ...(runRow ? [runRow] : []),
        '[data-testid="activity-results"]',
      ],
    };
  }

  return { selectors: [] };
}

/**
 * Measure any sticky top navigation or intent console height so programmatic scrolling
 * never positions destination content behind sticky bars.
 */
export function computeStickyClearance(doc: Document = document): number {
  let maxBottom = 0;
  const stickyCandidates = doc.querySelectorAll<HTMLElement>('.topbar, .intent-console');
  stickyCandidates.forEach((el) => {
    const style = window.getComputedStyle(el);
    if (style.position === 'sticky' || style.position === 'fixed') {
      const rect = el.getBoundingClientRect();
      if (rect.height > 0 && rect.top <= 8) {
        maxBottom = Math.max(maxBottom, rect.bottom);
      }
    }
  });
  return Math.min(200, Math.max(20, Math.round(maxBottom + 18)));
}

const FOCUSED_CLASS = 'destination-focused';
const FOCUSED_ATTR = 'data-destination-focused';

export function clearDestinationHighlights(doc: Document = document): void {
  doc.querySelectorAll<HTMLElement>(`.${FOCUSED_CLASS}, [${FOCUSED_ATTR}]`).forEach((el) => {
    el.classList.remove(FOCUSED_CLASS);
    el.removeAttribute(FOCUSED_ATTR);
  });
}

function isComfortablyInViewport(el: HTMLElement, clearance: number): boolean {
  const rect = el.getBoundingClientRect();
  if (rect.width === 0 && rect.height === 0) return false;
  const vh = window.innerHeight || 800;
  const topVisible = rect.top >= clearance;
  const bottomVisible = rect.bottom <= vh - 20;
  if (topVisible && bottomVisible) return true;
  // Tall panels (e.g. tables or reports): consider visible if top is cleanly below header and >= 55% fits in viewport
  if (rect.height > vh * 0.55) {
    return rect.top >= clearance && rect.top <= vh * 0.45;
  }
  return false;
}

/**
 * Apply cancellable destination focus after route, data, and UI state have committed.
 * Never loops or waits on arbitrary animation timers, and immediately cancels on user scroll
 * or route/intent changes.
 */
export function scheduleDestinationFocus(
  req: DestinationFocusRequest,
  options: {
    isCancelled: () => boolean;
    onApplied?: (primaryEl: HTMLElement) => void;
  },
): () => void {
  let disposed = false;
  let raf1 = 0;
  let raf2 = 0;
  let clearTimer: number | null = null;

  const stop = () => {
    disposed = true;
    if (raf1) window.cancelAnimationFrame(raf1);
    if (raf2) window.cancelAnimationFrame(raf2);
    if (clearTimer !== null) window.clearTimeout(clearTimer);
    window.removeEventListener('wheel', onUserScroll);
    window.removeEventListener('touchstart', onUserScroll);
  };

  const onUserScroll = () => {
    stop();
  };

  window.addEventListener('wheel', onUserScroll, { passive: true, once: true });
  window.addEventListener('touchstart', onUserScroll, { passive: true, once: true });

  const execute = () => {
    if (disposed || options.isCancelled()) {
      stop();
      return;
    }
    if (window.location.pathname !== req.route) {
      stop();
      return;
    }

    let primary: HTMLElement | null = null;
    for (const sel of req.selectors) {
      const candidate = document.querySelector<HTMLElement>(sel);
      if (candidate && candidate.offsetParent !== null) {
        primary = candidate;
        break;
      }
      if (candidate && window.getComputedStyle(candidate).position === 'fixed') {
        primary = candidate;
        break;
      }
    }

    if (!primary) {
      stop();
      return;
    }

    const reducedMotion =
      typeof window !== 'undefined' && window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    const clearance = computeStickyClearance(document);
    primary.style.scrollMarginTop = `${clearance}px`;

    // Scroll only if the resolved destination element is not already comfortably visible
    if (!isComfortablyInViewport(primary, clearance)) {
      const rect = primary.getBoundingClientRect();
      const targetTop = Math.max(0, window.scrollY + rect.top - clearance);
      window.scrollTo({
        top: targetTop,
        behavior: reducedMotion ? 'auto' : 'smooth',
      });
    }

    clearDestinationHighlights(document);
    primary.classList.add(FOCUSED_CLASS);
    primary.setAttribute(FOCUSED_ATTR, 'true');

    if (req.highlightAllSelector) {
      document.querySelectorAll<HTMLElement>(req.highlightAllSelector).forEach((el) => {
        el.classList.add(FOCUSED_CLASS);
        el.setAttribute(FOCUSED_ATTR, 'true');
      });
    }

    // Preserve keyboard focus accessibility without stealing focus from an active input or open drawer close button
    const active = document.activeElement;
    const activeInsideInput =
      active instanceof HTMLInputElement ||
      active instanceof HTMLTextAreaElement ||
      active instanceof HTMLSelectElement;
    const activeInsidePrimary = Boolean(active && primary.contains(active));
    if (!activeInsideInput && !activeInsidePrimary && (active === document.body || active?.getAttribute('type') === 'submit')) {
      if (!primary.hasAttribute('tabindex')) {
        primary.setAttribute('tabindex', '-1');
      }
      primary.focus({ preventScroll: true });
    }

    options.onApplied?.(primary);

    clearTimer = window.setTimeout(() => {
      if (!disposed) {
        clearDestinationHighlights(document);
      }
    }, reducedMotion ? 900 : 1800);
  };

  // Wait two animation frames for React route + data + detail panel commit without arbitrary delays
  raf1 = window.requestAnimationFrame(() => {
    if (disposed || options.isCancelled()) {
      stop();
      return;
    }
    raf2 = window.requestAnimationFrame(execute);
  });

  return stop;
}
