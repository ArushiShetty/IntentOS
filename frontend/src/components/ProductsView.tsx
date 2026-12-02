import { useMemo, useState } from 'react';

import type { Product, ProductFilters } from '../types';

interface ProductsViewProps {
  products: Product[];
  filters: ProductFilters;
  selectedProductIds: string[];
  comparisonOpen: boolean;
  onFiltersChange: (next: ProductFilters) => void;
  onSelectedProductIdsChange: (ids: string[], openComparison: boolean) => void;
}

const CATEGORIES = ['all', 'Laptop', 'Payment Gateway', 'Treasury & Payouts', 'POS & Hardware'];

function formatInr(minor: number, currency = 'INR'): string {
  return `${currency} ${(minor / 100).toLocaleString('en-IN', { minimumFractionDigits: 2 })}`;
}

export function ProductsView({
  products,
  filters,
  selectedProductIds,
  comparisonOpen,
  onFiltersChange,
  onSelectedProductIdsChange,
}: ProductsViewProps) {
  const [activeProductId, setActiveProductId] = useState<string | null>(null);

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

  function toggleSelect(id: string) {
    if (selectedProductIds.includes(id)) {
      onSelectedProductIdsChange(
        selectedProductIds.filter((x) => x !== id),
        comparisonOpen,
      );
      return;
    }
    const next = selectedProductIds.length >= 3 ? [...selectedProductIds.slice(1), id] : [...selectedProductIds, id];
    onSelectedProductIdsChange(next, comparisonOpen);
  }

  return (
    <div className="canvas-stack">
      {comparisonOpen && comparedProducts.length > 0 && (
        <section className="panel compact-panel" data-testid="product-comparison-panel">
          <div className="panel-head">
            <div>
              <p className="eyebrow">SIDE-BY-SIDE COMPARISON</p>
              <h2>Comparing {comparedProducts.length} Products</h2>
            </div>
            <button
              type="button"
              className="btn-secondary"
              onClick={() => onSelectedProductIdsChange(selectedProductIds, false)}
            >
              Close Comparison
            </button>
          </div>
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Attribute</th>
                  {comparedProducts.map((p) => (
                    <th key={p.id}>{p.name}</th>
                  ))}
                </tr>
              </thead>
              <tbody>
                <tr>
                  <td>SKU</td>
                  {comparedProducts.map((p) => (
                    <td key={p.id} className="mono">{p.sku}</td>
                  ))}
                </tr>
                <tr>
                  <td>Category</td>
                  {comparedProducts.map((p) => (
                    <td key={p.id}>{p.category}</td>
                  ))}
                </tr>
                <tr>
                  <td>Price</td>
                  {comparedProducts.map((p) => (
                    <td key={p.id} className="mono">{formatInr(p.monthly_price_minor, p.currency)}</td>
                  ))}
                </tr>
                <tr>
                  <td>Availability &amp; Stock</td>
                  {comparedProducts.map((p) => (
                    <td key={p.id}>
                      <span className="badge neutral">{p.availability} ({p.stock_quantity})</span>
                    </td>
                  ))}
                </tr>
                <tr>
                  <td>Settlement SLA / Fee</td>
                  {comparedProducts.map((p) => (
                    <td key={p.id} className="mono">{p.settlement_sla_hours}h · {p.transaction_fee_bps} bps</td>
                  ))}
                </tr>
                <tr>
                  <td>Specifications</td>
                  {comparedProducts.map((p) => (
                    <td key={p.id} className="muted-sub">
                      {Object.entries(p.specs || {})
                        .map(([k, v]) => `${k}: ${String(v)}`)
                        .join(' · ') || p.supported_rails}
                    </td>
                  ))}
                </tr>
              </tbody>
            </table>
          </div>
        </section>
      )}

      <div className="split-layout">
        <section className="panel compact-panel">
          <div className="panel-head">
            <div>
              <p className="eyebrow">PRODUCTS SERVICE</p>
              <h2>Catalogue</h2>
            </div>
            <div className="action-bar" style={{ marginTop: 0 }}>
              <span className="badge neutral">{selectedProductIds.length}/3 selected</span>
              <button
                type="button"
                className="btn-primary"
                disabled={selectedProductIds.length !== 3}
                onClick={() => onSelectedProductIdsChange(selectedProductIds, true)}
              >
                Compare Selected (3)
              </button>
            </div>
          </div>

          <div className="toolbar">
            <div className="filter-pills">
              {CATEGORIES.map((cat) => (
                <button
                  key={cat}
                  type="button"
                  className={filters.category === cat ? 'pill active' : 'pill'}
                  onClick={() => onFiltersChange({ ...filters, category: cat })}
                >
                  {cat}
                </button>
              ))}
            </div>
          </div>

          <div className="toolbar">
            <input
              type="search"
              className="input"
              placeholder="Search products or SKU…"
              value={filters.search}
              onChange={(e) => onFiltersChange({ ...filters, search: e.target.value })}
            />
            <input
              type="number"
              className="input"
              style={{ maxWidth: 180 }}
              placeholder="Max price (INR)"
              value={filters.maxPriceInr}
              onChange={(e) => onFiltersChange({ ...filters, maxPriceInr: e.target.value })}
            />
            <select
              className="input"
              style={{ maxWidth: 180 }}
              value={filters.sortBy}
              onChange={(e) => onFiltersChange({ ...filters, sortBy: e.target.value as ProductFilters['sortBy'] })}
              aria-label="Sort products"
            >
              <option value="price_asc">Price: Low to High</option>
              <option value="price_desc">Price: High to Low</option>
              <option value="name">Name: A to Z</option>
            </select>
          </div>

          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Compare</th>
                  <th>Product</th>
                  <th>Category</th>
                  <th>Price</th>
                  <th>Stock</th>
                </tr>
              </thead>
              <tbody>
                {filtered.map((p) => {
                  const checked = selectedProductIds.includes(p.id);
                  return (
                    <tr
                      key={p.id}
                      data-testid={`product-row-${p.sku}`}
                      className={activeProductId === p.id ? 'selected-row' : undefined}
                      onClick={() => setActiveProductId(p.id)}
                    >
                      <td onClick={(e) => e.stopPropagation()}>
                        <input
                          type="checkbox"
                          checked={checked}
                          onChange={() => toggleSelect(p.id)}
                          aria-label={`Select ${p.name} for comparison`}
                        />
                      </td>
                      <td>
                        <strong>{p.name}</strong>
                        <div className="mono-sub">{p.sku}</div>
                      </td>
                      <td>{p.category}</td>
                      <td className="mono">{formatInr(p.monthly_price_minor, p.currency)}</td>
                      <td>
                        <span className="badge neutral">{p.availability} ({p.stock_quantity})</span>
                      </td>
                    </tr>
                  );
                })}
                {filtered.length === 0 && (
                  <tr>
                    <td colSpan={5} className="empty-cell">
                      No products match the current filters.
                    </td>
                  </tr>
                )}
              </tbody>
            </table>
          </div>
        </section>

        <aside className="panel compact-panel drawer-panel" aria-label="Product detail">
          <p className="eyebrow">PRODUCT DETAIL</p>
          {!detailProduct ? (
            <p className="muted-copy">Select any product row to inspect specifications and availability.</p>
          ) : (
            <div className="detail-stack">
              <h3>{detailProduct.name}</h3>
              <p className="mono-sub">{detailProduct.sku} · {detailProduct.category}</p>
              <p className="muted-copy">{detailProduct.description}</p>
              <dl className="kv-list">
                <div>
                  <dt>Price</dt>
                  <dd className="mono">{formatInr(detailProduct.monthly_price_minor, detailProduct.currency)}</dd>
                </div>
                <div>
                  <dt>Availability</dt>
                  <dd>{detailProduct.availability} ({detailProduct.stock_quantity} units)</dd>
                </div>
                <div>
                  <dt>Supported Rails</dt>
                  <dd>{detailProduct.supported_rails}</dd>
                </div>
                <div>
                  <dt>Specifications</dt>
                  <dd className="muted-sub">
                    {Object.entries(detailProduct.specs || {})
                      .map(([k, v]) => `${k}: ${String(v)}`)
                      .join(' · ') || 'Standard'}
                  </dd>
                </div>
              </dl>
            </div>
          )}
        </aside>
      </div>
    </div>
  );
}
