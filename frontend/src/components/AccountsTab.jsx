import React, { useEffect, useState } from 'react';
import { AnimatedSelect, Field, Metric, money } from './Shared.jsx';

export function AccountsTab({
  user,
  receivables,
  customerAgeing,
  payments,
  busy,
  post,
}) {
  const isAdmin = user.role === 'admin';
  const unpaid = receivables.filter(r => Number(r.outstanding) > 0);
  const [paymentForm, setPaymentForm] = useState({
    invoice_id: unpaid[0]?.invoice_id || '',
    amount: 4000,
    method: 'Bank',
    notes: '',
  });

  useEffect(() => {
    setPaymentForm(v => ({
      ...v,
      invoice_id: unpaid.some(r => r.invoice_id === Number(v.invoice_id))
        ? v.invoice_id
        : (unpaid[0]?.invoice_id || ''),
    }));
  }, [receivables]);

  const totalOutstanding = receivables.reduce((sum, r) => sum + Number(r.outstanding || 0), 0);

  return (
    <>
      <div className="section-heading">
        <div>
          <span className="eyebrow">PAYMENTS &amp; DUES</span>
          <h2>Money to Collect from Customers</h2>
          <p className="muted">Track partial payments, unpaid balances, and how long bills have been waiting.</p>
        </div>
      </div>

      <div className="metric-grid one">
        <Metric label="Total Still to Collect" value={money(totalOutstanding)} note="Across all active customer bills" />
      </div>

      <div className="section-heading compact">
        <div>
          <span className="eyebrow">BY CUSTOMER</span>
          <h2>Who Owes How Much (And How Long)</h2>
        </div>
      </div>
      <div className="table-wrap">
        <table>
          <thead>
            <tr>
              <th>Customer</th>
              <th>State</th>
              <th className="right">Total Billed</th>
              <th className="right">Paid So Far</th>
              <th className="right">0–30 Days</th>
              <th className="right">31–60 Days</th>
              <th className="right">60+ Days</th>
              <th className="right">Balance Due</th>
            </tr>
          </thead>
          <tbody>
            {customerAgeing.map(c => (
              <tr key={c.customer_id}>
                <td className="strong">{c.customer_name}</td>
                <td>{c.state}</td>
                <td className="right numeric">{money(c.total_invoiced)}</td>
                <td className="right numeric">{money(c.total_paid)}</td>
                <td className="right numeric">{money(c.bucket_0_30)}</td>
                <td className="right numeric">{money(c.bucket_31_60)}</td>
                <td className="right numeric">{money(c.bucket_60_plus)}</td>
                <td className="right numeric strong">{money(c.total_outstanding)}</td>
              </tr>
            ))}
          </tbody>
        </table>
        {!customerAgeing.length && <div className="empty">No customer dues yet.</div>}
      </div>

      <div className="section-heading compact">
        <div>
          <span className="eyebrow">BILL BY BILL</span>
          <h2>Individual Bill Balances</h2>
        </div>
      </div>
      <div className="table-wrap">
        <table>
          <thead>
            <tr>
              <th>Bill No.</th>
              <th>Date</th>
              <th>Customer</th>
              <th className="right">Total</th>
              <th className="right">Paid</th>
              <th className="right">Due</th>
              <th className="right">Days Old</th>
              <th>Age Group</th>
              <th>Delivery</th>
            </tr>
          </thead>
          <tbody>
            {receivables.map(r => (
              <tr key={r.invoice_id}>
                <td className="strong nowrap">{r.invoice_no || `#${r.invoice_id}`}</td>
                <td className="nowrap">{r.invoice_date}</td>
                <td>{r.customer}</td>
                <td className="right numeric">{money(r.total)}</td>
                <td className="right numeric">{money(r.paid)}</td>
                <td className="right numeric strong">{money(r.outstanding)}</td>
                <td className="right numeric">{r.days}</td>
                <td><span className="tag">{r.bucket}</span></td>
                <td>
                  <span className={r.dispatched ? 'status good' : 'status warn'}>
                    {r.dispatched ? 'Sent Out' : 'Waiting'}
                  </span>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
        {!receivables.length && <div className="empty">No active customer bills yet.</div>}
      </div>

      {isAdmin && (
        <div className="panel">
          <h3>Record a Customer Payment</h3>
          {!unpaid.length ? (
            <div className="empty">
              {!receivables.length
                ? 'No customer bills yet. Create a tax bill in Orders & Bills first before recording a payment.'
                : 'All customer bills are paid in full — no pending dues to collect.'}
            </div>
          ) : (
            <form
              className="form-grid"
              onSubmit={e => {
                e.preventDefault();
                post('/api/payments', paymentForm, 'Payment recorded');
              }}
            >
              <Field label="Which Bill?">
                <AnimatedSelect
                  value={paymentForm.invoice_id}
                  options={unpaid.map(r => ({
                    value: r.invoice_id,
                    label: `${r.invoice_no || `#${r.invoice_id}`} · ${r.customer} (due ${money(r.outstanding)})`,
                  }))}
                  onChange={val => setPaymentForm(v => ({ ...v, invoice_id: Number(val) }))}
                />
              </Field>
              <Field label="Amount Received (₹)">
                <input
                  type="number"
                  min="0.01"
                  step="0.01"
                  value={paymentForm.amount}
                  onChange={e => setPaymentForm(v => ({ ...v, amount: Number(e.target.value) }))}
                  required
                />
              </Field>
              <Field label="Paid Via">
                <AnimatedSelect
                  value={paymentForm.method}
                  options={[
                    { value: 'Bank', label: 'Bank Transfer' },
                    { value: 'Cash', label: 'Cash' },
                    { value: 'UPI', label: 'UPI' },
                  ]}
                  onChange={val => setPaymentForm(v => ({ ...v, method: String(val) }))}
                />
              </Field>
              <Field label="Reference / Note (optional)">
                <input
                  value={paymentForm.notes}
                  onChange={e => setPaymentForm(v => ({ ...v, notes: e.target.value }))}
                  placeholder="UTR or receipt note"
                />
              </Field>
              <div className="form-action">
                <button className="primary" disabled={busy}>
                  Save Payment
                </button>
              </div>
            </form>
          )}
        </div>
      )}

      {payments.length > 0 && (
        <>
          <div className="section-heading compact">
            <div>
              <span className="eyebrow">PAYMENT LOG</span>
              <h2>Payments Received</h2>
            </div>
          </div>
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Date</th>
                  <th>Bill No.</th>
                  <th>Customer</th>
                  <th>Paid Via</th>
                  <th className="right">Amount</th>
                  <th>Notes</th>
                </tr>
              </thead>
              <tbody>
                {payments.map(p => (
                  <tr key={p.payment_id}>
                    <td className="nowrap">{p.payment_date}</td>
                    <td className="strong nowrap">{p.invoice_no}</td>
                    <td>{p.customer_name}</td>
                    <td>{p.method}</td>
                    <td className="right numeric strong">{money(p.amount)}</td>
                    <td>{p.notes || '—'}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}
    </>
  );
}
