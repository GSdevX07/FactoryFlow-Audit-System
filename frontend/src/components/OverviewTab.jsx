import React from 'react';
import { Metric, OrdersTable, money, number } from './Shared.jsx';

export function OverviewTab({
  user,
  stock,
  orders,
  runs,
  receivables,
  ownerData,
  customers,
  products,
  loading,
  loadErrors,
  setTab,
}) {
  const isSales = user.role === 'salesman';
  const isProd = user.role === 'production';

  const totalFgStock = isSales
    ? products.reduce((s, p) => s + Number(p.finished_stock || 0), 0)
    : stock
        .filter(x => x.category === 'finished_goods')
        .reduce((s, x) => s + Number(x.balance || 0), 0);

  const pending = orders.filter(o =>
    ['submitted', 'stock_shortage'].includes(o.status)
  ).length;
  const outstanding = receivables.reduce(
    (sum, r) => sum + Number(r.outstanding || 0),
    0
  );
  const latestRun = runs[0];
  const alerts = ownerData?.variance_alerts || [];

  return (
    <>
      <section className="welcome">
        <div>
          <span className="eyebrow light">TODAY AT THE FACTORY</span>
          <h2>
            Clear numbers make
            <br />
            every shift easier.
          </h2>
          <p>
            Signed in as {user.full_name || user.username} ({user.role})
          </p>
        </div>
        <div className="welcome-symbol" aria-hidden="true">
          <svg width="42" height="42" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.2" strokeLinecap="round" strokeLinejoin="round">
            <line x1="7" y1="17" x2="17" y2="7" />
            <polyline points="7 7 17 7 17 17" />
          </svg>
        </div>
      </section>

      {alerts.length > 0 && !isSales && (
        <div className="panel alert-panel">
          <h3>Things to Check (Usage or Output Off by &gt; 3%)</h3>
          <ul className="alert-list">
            {alerts.map((a, idx) => (
              <li key={idx}>{a}</li>
            ))}
          </ul>
        </div>
      )}

      <section className="metric-grid">
        <Metric
          label="Ready-to-Sell Packets"
          value={loading && !totalFgStock ? '…' : `${number(totalFgStock)} pkts`}
          note="Total packed stock across all snacks"
        />
        {!isProd ? (
          <Metric
            label="Orders Waiting"
            value={loading && !orders.length ? '…' : pending}
            note="Waiting for approval or stock"
          />
        ) : (
          <Metric
            label="Batches Made"
            value={loading && !runs.length ? '…' : runs.length}
            note="Total recorded production batches"
          />
        )}
        <Metric
          label={isSales ? 'Your Orders' : isProd ? 'Store Items' : 'Money to Collect'}
          value={
            isSales
              ? orders.length
              : isProd
              ? stock.filter(x => x.category !== 'finished_goods').length
              : money(outstanding)
          }
          note={
            isSales
              ? 'Orders you have placed'
              : isProd
              ? 'Ingredients & packing materials'
              : 'Unpaid balance from customers'
          }
        />
        <Metric
          label={ownerData ? 'Sales This Month' : 'Latest Batch Yield'}
          value={
            ownerData
              ? money(ownerData.kpis?.month_sales || 0)
              : latestRun
              ? `${number(latestRun.yield_variance_percent)}%`
              : '—'
          }
          note={
            ownerData
              ? `Raw stock value: ${money(ownerData.kpis?.rm_inventory_value || 0)}`
              : 'Difference vs standard recipe'
          }
        />
      </section>

      {!ownerData?.product_margins?.length && products.length > 0 && (
        <>
          <div className="section-heading">
            <div>
              <span className="eyebrow">READY STOCK BREAKDOWN</span>
              <h2>Ready Packets by Snack</h2>
            </div>
          </div>
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Snack Product</th>
                  <th>Pack Size</th>
                  <th className="right">Packets in Stock</th>
                </tr>
              </thead>
              <tbody>
                {products.map(p => (
                  <tr key={p.id}>
                    <td className="strong">{p.name}</td>
                    <td>{p.pack_size}</td>
                    <td className="right numeric strong">{number(p.finished_stock)} pkts</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}

      {ownerData?.product_margins?.length > 0 && (
        <>
          <div className="section-heading">
            <div>
              <span className="eyebrow">PROFIT &amp; STOCK SUMMARY</span>
              <h2>Product Prices, Making Cost &amp; Profit</h2>
            </div>
          </div>
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Snack Product</th>
                  <th>Pack Size</th>
                  <th className="right">Packets in Stock</th>
                  <th className="right">Selling Price</th>
                  <th className="right">Making Cost / Pkt</th>
                  <th className="right">Profit / Pkt</th>
                  <th className="right">Profit %</th>
                </tr>
              </thead>
              <tbody>
                {ownerData.product_margins.map(pm => (
                  <tr key={pm.product_id}>
                    <td className="strong">{pm.product_name}</td>
                    <td>{pm.pack_size}</td>
                    <td className="right numeric">{number(pm.finished_stock)}</td>
                    <td className="right numeric">{money(pm.selling_price)}</td>
                    <td className="right numeric">
                      {pm.latest_cost_per_packet != null ? money(pm.latest_cost_per_packet) : '—'}
                    </td>
                    <td className="right numeric strong">
                      {pm.margin_per_packet != null ? money(pm.margin_per_packet) : '—'}
                    </td>
                    <td className="right numeric">
                      {pm.margin_percent != null ? `${pm.margin_percent}%` : '—'}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}

      {!isProd && (
        <>
          <div className="section-heading">
            <div>
              <span className="eyebrow">QUICK LOOK</span>
              <h2>Recent Orders</h2>
            </div>
            <button className="text-button" onClick={() => setTab('orders')}>
              See all orders →
            </button>
          </div>
          <OrdersTable
            orders={orders.slice(0, 5)}
            customers={customers}
            products={products}
            loading={loading}
            error={loadErrors?.orders}
          />
        </>
      )}
    </>
  );
}
