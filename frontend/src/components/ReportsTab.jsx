import React from 'react';
import { Field, Metric, MonthYearPicker, Variance, money, number } from './Shared.jsx';

export function ReportsTab({ user, month, setMonth, monthly, download, loading, error }) {
  const isProd = user.role === 'production';
  const gst = monthly?.gst_summary || { taxable: 0, cgst: 0, sgst: 0, igst: 0, total: 0 };

  return (
    <>
      <div className="section-heading">
        <div>
          <span className="eyebrow">MONTH-END SUMMARIES</span>
          <h2>Monthly Reports &amp; Downloads</h2>
          <p className="muted">
            {isProd
              ? 'Download spreadsheets of your stock, production batches, and material purchases.'
              : 'Review monthly sales, GST tax totals, purchases, stock balances, and download CSV or Excel files.'}
          </p>
        </div>
        {!isProd && (
          <div style={{ width: 'min(240px, 100%)', minWidth: 210 }}>
            <Field label="Choose Month">
              <MonthYearPicker value={month} onChange={setMonth} />
            </Field>
          </div>
        )}
      </div>

      <div className="report-grid">
        <ReportCard title="Stock Summary" desc="What is currently in the store room." ext="CSV" onClick={() => download('/api/reports/stock.csv', 'stock.csv')} />
        <ReportCard title="Production Batches" desc="Expected vs actual packets, waste, and packet cost." ext="CSV" onClick={() => download('/api/reports/production.csv', 'production.csv')} />
        <ReportCard title="Material Purchases" desc={`All ingredients bought in ${month}.`} ext="CSV" onClick={() => download(`/api/reports/purchases.csv?month=${month}`, `purchases_${month}.csv`)} />
        {!isProd && (
          <>
            <ReportCard title="Sales Orders List" desc="Every customer order and delivery status." ext="CSV" onClick={() => download('/api/reports/sales.csv', 'sales.csv')} />
            <ReportCard title="GST Tax Register" desc={`Taxable sales, CGST, SGST, and IGST for ${month}.`} ext="CSV" onClick={() => download(`/api/reports/gst.csv?month=${month}`, `gst_${month}.csv`)} />
            <ReportCard title="Customer Dues Ageing" desc="Who owes money and how old each bill is." ext="CSV" onClick={() => download('/api/reports/receivables.csv', 'receivables_ageing.csv')} />
            <ReportCard title="Sales Register (Excel)" desc="Clean .xlsx spreadsheet of all tax bills." ext="XLSX" onClick={() => download('/api/reports/sales.xlsx', 'sales_register.xlsx')} />
            <ReportCard title="Full Monthly Pack (Excel)" desc={`All-in-one workbook (Sales, GST, Purchases, Stock, Batches, Dues) for ${month}.`} ext="XLSX" onClick={() => download(`/api/reports/monthly.xlsx?month=${month}`, `monthly_report_${month}.xlsx`)} />
          </>
        )}
      </div>

      {error && !isProd && (
        <div className="panel error-text">Could not load monthly report: {error}</div>
      )}
      {loading && !monthly && !isProd && !error && (
        <div className="panel">Loading monthly report…</div>
      )}

      {!isProd && monthly && (
        <>
          {monthly.variance_alerts?.length > 0 && (
            <div className="panel alert-panel" style={{ marginTop: 20 }}>
              <h3>Things to Check (&gt; 3% Difference from Recipe)</h3>
              <ul className="alert-list">
                {monthly.variance_alerts.map((a, i) => <li key={i}>{a}</li>)}
              </ul>
            </div>
          )}

          <div className="section-heading compact"><div><span className="eyebrow">TAX SUMMARY · {monthly.month}</span><h2>Monthly GST Totals</h2></div></div>
          <section className="metric-grid">
            <Metric label="Sales Before Tax" value={money(gst.taxable)} note={`${gst.invoice_count || 0} bills`} />
            <Metric label="CGST" value={money(gst.cgst)} note="Tamil Nadu (Central share)" />
            <Metric label="SGST" value={money(gst.sgst)} note="Tamil Nadu (State share)" />
            <Metric label="IGST" value={money(gst.igst)} note="Out-of-state sales" />
          </section>

          <div className="section-heading compact"><div><span className="eyebrow">BILLS THIS MONTH</span><h2>Sales Bills ({monthly.month})</h2></div></div>
          <div className="table-wrap">
            <table>
              <thead>
                <tr><th>Bill No.</th><th>Date</th><th>Customer</th><th>Item</th><th className="right">Qty</th><th className="right">Amount</th><th className="right">CGST</th><th className="right">SGST</th><th className="right">IGST</th><th className="right">Total</th></tr>
              </thead>
              <tbody>
                {monthly.sales.map(s => (
                  <tr key={s.invoice_id}>
                    <td className="strong nowrap">{s.invoice_no}</td><td className="nowrap">{s.invoice_date}</td><td>{s.customer}</td><td>{s.product}</td>
                    <td className="right numeric">{s.qty}</td><td className="right numeric">{money(s.taxable)}</td>
                    <td className="right numeric">{money(s.cgst)}</td><td className="right numeric">{money(s.sgst)}</td>
                    <td className="right numeric">{money(s.igst)}</td><td className="right numeric strong">{money(s.total)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
            {!monthly.sales.length && <div className="empty">No tax bills in {monthly.month}.</div>}
          </div>

          <div className="section-heading compact"><div><span className="eyebrow">STOCK CHECK</span><h2>Opening + Bought/Made − Used/Sent = In Stock</h2></div></div>
          <div className="table-wrap">
            <table>
              <thead>
                <tr><th>Item</th><th>Type</th><th>Unit</th><th className="right">Started With</th><th className="right">Added</th><th className="right">Used / Sent</th><th className="right">Left Now</th><th className="right">Value</th></tr>
              </thead>
              <tbody>
                {monthly.stock.map(s => (
                  <tr key={s.item_id}>
                    <td className="strong">{s.name}</td><td><span className="tag">{s.category === 'raw_material' ? 'Ingredient' : s.category === 'packaging' ? 'Packing Item' : 'Ready Snack'}</span></td><td>{s.unit}</td>
                    <td className="right numeric">{number(s.opening)}</td><td className="right numeric">{number(s.receipts)}</td>
                    <td className="right numeric">{number(s.issues)}</td><td className="right numeric strong">{number(s.closing)}</td>
                    <td className="right numeric">{s.closing_value ? money(s.closing_value) : '—'}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          <div className="section-heading compact"><div><span className="eyebrow">PRODUCTION SUMMARY</span><h2>Batches Made ({monthly.month})</h2></div></div>
          <div className="table-wrap">
            <table>
              <thead>
                <tr><th>Batch</th><th>Date</th><th>Snack</th><th className="right">Expected</th><th className="right">Good</th><th className="right">Yield Diff</th><th className="right">Total Cost</th><th className="right">Cost / Pkt</th></tr>
              </thead>
              <tbody>
                {monthly.production.map(p => (
                  <tr key={p.run_id}>
                    <td className="strong">#{p.run_id}</td><td className="nowrap">{p.run_date}</td><td>{p.product}</td>
                    <td className="right numeric">{p.expected}</td><td className="right numeric">{p.actual}</td>
                    <td className="right"><Variance value={p.yield_variance_percent} /></td>
                    <td className="right numeric">{money(p.total_cost)}</td><td className="right numeric strong">{money(p.cost_per_packet)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
            {!monthly.production.length && <div className="empty">No batches recorded in {monthly.month}.</div>}
          </div>
        </>
      )}
    </>
  );
}

function ReportCard({ title, desc, ext, onClick }) {
  return (
    <button className="report-card" onClick={onClick}>
      <span className="report-icon" aria-hidden="true">↓</span>
      <b>{title}</b>
      <small>{desc}</small>
      <span className="report-link">Download {ext} →</span>
    </button>
  );
}
