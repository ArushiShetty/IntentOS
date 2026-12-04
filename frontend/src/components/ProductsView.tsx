import { useEffect, useMemo, useRef, useState } from 'react';
import { Check, Plus, X } from 'lucide-react';

import type { Product, ProductFilters } from '../types';

interface ProductsViewProps {
  products: Product[];
  loading?: boolean;
  filters: ProductFilters;
  selectedProductIds: string[];
  comparisonOpen: boolean;
  onFiltersChange: (next: ProductFilters) => void;
  onSelectedProductIdsChange: (ids: string[], openComparison: boolean) => void;
}

const CATEGORIES = ['all', 'Laptop', 'Payment Gateway', 'Treasury & Payouts', 'POS & Hardware'];

function formatInr(minor: number, currency = 'INR'): string {
  return `${currency === 'INR' ? '₹' : `${currency} `}${(minor / 100).toLocaleString('en-IN')}`;
}

export function ProductsView({
  products,
  loading = false,
  filters,
  selectedProductIds,
  comparisonOpen,
  onFiltersChange,
  onSelectedProductIdsChange,
}: ProductsViewProps) {
  const [activeProductId, setActiveProductId] = useState<string | null>(null);
  const detailDialogRef = useRef<HTMLDialogElement>(null);
  const detailTriggerRef = useRef<HTMLButtonElement>(null);

  const filtered = useMemo(() => {
    const maxMinor = filters.maxPriceInr.trim() ? Number(filters.maxPriceInr) * 100 : null;
    const rows = products.filter((p) => {
      if (filters.category !== 'all' && p.category.toLowerCase() !== filters.category.toLowerCase()) return false;
      if (maxMinor !== null && !Number.isNaN(maxMinor) && p.monthly_price_minor > maxMinor) return false;
      if (filters.search.trim()) {
        const q = filters.search.trim().toLowerCase();
        const hay = `${p.name} ${p.sku} ${p.description} ${p.category}`.toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });

    return [...rows].sort((a, b) => {
      if (filters.sortBy === 'price_desc') return b.monthly_price_minor - a.monthly_price_minor;
      if (filters.sortBy === 'name') return a.name.localeCompare(b.name);
      return a.monthly_price_minor - b.monthly_price_minor;
    });
  }, [products, filters]);

  const comparedProducts = useMemo(
    () => products.filter((p) => selectedProductIds.includes(p.id)),
    [products, selectedProductIds],
  );

  const detailProduct = useMemo(
    () => products.find((p) => p.id === activeProductId) ?? null,
    [products, activeProductId],
  );

  const detailId = detailProduct?.id;
  useEffect(() => {
    const dialog = detailDialogRef.current;
    if (!detailId || !dialog) return;
    const trigger = detailTriggerRef.current;
    dialog.showModal();
    return () => {
      dialog.close();
      trigger?.focus({ preventScroll: true });
    };
  }, [detailId]);

  const specKeys = useMemo(
    () => Array.from(new Set(comparedProducts.flatMap((p) => Object.keys(p.specs || {})))),
    [comparedProducts],
  );

  const differs = (values: (string | number | boolean)[]) => new Set(values.map(String)).size > 1;

  function toggleSelect(id: string) {
    const next = selectedProductIds.includes(id)
      ? selectedProductIds.filter((x) => x !== id)
      : selectedProductIds.length < 3
        ? [...selectedProductIds, id]
        : selectedProductIds;
    onSelectedProductIdsChange(next, next.length >= 2 ? comparisonOpen : false);
  }

  return (
    <>
      <div className="page-head">
        <p className="eyebrow">Products</p>
        <h1>Catalogue</h1>
        <p>Search, constrain, select up to 3 items, and compare specifications side by side.</p>
      </div>

      <div className="toolbar product-toolbar">
        <input
          type="search"
          className="inline-search"
          placeholder="Search products or SKU…"
          value={filters.search}
          onChange={(e) => onFiltersChange({ ...filters, search: e.target.value })}
          aria-label="Search products"
        />
        <select
          value={filters.category}
          onChange={(e) => onFiltersChange({ ...filters, category: e.target.value })}
          aria-label="Filter by category"
        >
          {CATEGORIES.map((cat) => (
            <option key={cat} value={cat}>
              {cat === 'all' ? 'All categories' : cat}
            </option>
          ))}
        </select>
        <input
          type="number"
          className="product-budget"
          placeholder="Max budget (₹)"
          value={filters.maxPriceInr}
          onChange={(e) => onFiltersChange({ ...filters, maxPriceInr: e.target.value })}
          aria-label="Max price INR"
        />
        <select
          value={filters.sortBy}
          onChange={(e) => onFiltersChange({ ...filters, sortBy: e.target.value as ProductFilters['sortBy'] })}
          aria-label="Sort products"
        >
          <option value="price_asc">Price ↑</option>
          <option value="price_desc">Price ↓</option>
          <option value="name">Name</option>
        </select>
        <button
          type="button"
          className="btn btn-ghost"
          onClick={() => {
            onFiltersChange({ category: 'all', maxPriceInr: '', sortBy: 'price_asc', search: '' });
            onSelectedProductIdsChange([], false);
          }}
        >
          Clear
        </button>
        <button
          type="button"
          className="btn btn-primary"
          disabled={comparedProducts.length < 2}
          onClick={() => onSelectedProductIdsChange(selectedProductIds, true)}
        >
          Compare {comparedProducts.length || ''}
        </button>
      </div>

      {filtered.length === 0 ? (
        <div className="empty" data-testid="products-empty">{loading ? 'Loading products…' : 'No products match the current category or budget constraints.'}</div>
      ) : (
        <div className="product-grid" data-testid="products-grid">
          {filtered.map((p) => {
            const isSelected = selectedProductIds.includes(p.id);
            const availTone = p.availability === 'in_stock' ? 'mint' : p.availability === 'preorder' ? 'rose' : 'amber';
            const availability = p.availability === 'in_stock' ? 'In stock' : p.availability === 'preorder' ? 'Preorder' : 'Limited stock';
            const SelectionIcon = isSelected ? Check : Plus;
            return (
              <article
                key={p.id}
                data-testid={'product-card-' + p.sku}
                className={'product-card' + (isSelected ? ' selected' : '')}
              >
                <div className="product-card-meta">
                  <span className="mono">{p.sku}</span>
                  <span className={'product-stock tone-' + availTone}>
                    <i aria-hidden="true" /> {availability} <strong>{p.stock_quantity}</strong>
                  </span>
                </div>
                <h3>{p.name}</h3>
                <p>{p.description}</p>
                <div className="product-card-price">
                  <b>{formatInr(p.monthly_price_minor, p.currency)}</b>
                  <span>{p.category === 'Laptop' ? '/ unit' : '/ month'}</span>
                </div>
                <div className="product-card-actions">
                  <button
                    type="button"
                    className="product-card-select"
                    aria-label={'Select for comparison: ' + p.name}
                    aria-pressed={isSelected}
                    disabled={!isSelected && selectedProductIds.length >= 3}
                    onClick={() => toggleSelect(p.id)}
                  >
                    <SelectionIcon size={14} aria-hidden="true" />
                    {isSelected ? 'Selected' : 'Compare'}
                  </button>
                  <button
                    type="button"
                    className="quiet product-card-details"
                    aria-label={'Details: ' + p.name}
                    onClick={(event) => {
                      detailTriggerRef.current = event.currentTarget;
                      setActiveProductId(p.id);
                    }}
                  >
                    Details
                  </button>
                </div>
              </article>
            );
          })}
        </div>
      )}

      {comparisonOpen && comparedProducts.length >= 2 && (
        <div className="compare-table" style={{ marginTop: 18 }} data-testid="product-comparison-panel">
          <table>
            <thead>
              <tr>
                <th>Specification</th>
                {comparedProducts.map((p) => (
                  <th key={p.id}>
                    {p.name}
                    <div className="mono">{p.sku}</div>
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              <tr className={differs(comparedProducts.map((p) => p.monthly_price_minor)) ? 'diff' : ''}>
                <td>Price</td>
                {comparedProducts.map((p) => (
                  <td key={p.id}>{formatInr(p.monthly_price_minor, p.currency)}</td>
                ))}
              </tr>
              <tr className={differs(comparedProducts.map((p) => p.category)) ? 'diff' : ''}>
                <td>Category</td>
                {comparedProducts.map((p) => (
                  <td key={p.id}>{p.category}</td>
                ))}
              </tr>
              <tr className={differs(comparedProducts.map((p) => p.availability)) ? 'diff' : ''}>
                <td>Availability</td>
                {comparedProducts.map((p) => (
                  <td key={p.id}>
                    {p.availability.replace('_', ' ')} · {p.stock_quantity}
                  </td>
                ))}
              </tr>
              <tr className={differs(comparedProducts.map((p) => p.settlement_sla_hours)) ? 'diff' : ''}>
                <td>Settlement / Delivery SLA</td>
                {comparedProducts.map((p) => (
                  <td key={p.id}>{p.settlement_sla_hours}h</td>
                ))}
              </tr>
              {specKeys.map((k) => (
                <tr key={k} className={differs(comparedProducts.map((p) => String(p.specs?.[k] ?? 'N/A'))) ? 'diff' : ''}>
                  <td>{k}</td>
                  {comparedProducts.map((p) => (
                    <td key={p.id}>{String(p.specs?.[k] ?? 'N/A')}</td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {detailProduct && (
        <dialog
          ref={detailDialogRef}
          className="drawer product-detail-dialog"
          data-testid="product-detail-panel"
          aria-labelledby="product-detail-title"
          onClose={() => setActiveProductId(null)}
          onClick={(event) => {
            if (event.target === event.currentTarget) {
              const bounds = event.currentTarget.getBoundingClientRect();
              if (event.clientX < bounds.left) event.currentTarget.close();
            }
          }}
        >
          <div className="inspector-head">
            <div>
              <p className="eyebrow">{detailProduct.sku}</p>
              <h2 id="product-detail-title" style={{ margin: '6px 0 0', fontFamily: 'var(--heading)' }}>{detailProduct.name}</h2>
            </div>
            <button className="quiet" type="button" onClick={() => detailDialogRef.current?.close()} aria-label="Close">
              <X size={16} />
            </button>
          </div>
          <p>{detailProduct.description}</p>
          <h3>{formatInr(detailProduct.monthly_price_minor, detailProduct.currency)}</h3>
          <p className="muted">
            Category: {detailProduct.category} · Stock: {detailProduct.stock_quantity}
          </p>
          {Object.entries(detailProduct.specs || {}).map(([k, v]) => (
            <p key={k}>
              <b>{k}:</b> {String(v)}
            </p>
          ))}
        </dialog>
      )}
    </>
  );
}
