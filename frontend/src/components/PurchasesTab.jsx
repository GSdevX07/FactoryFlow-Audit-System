import React, { useEffect, useState } from 'react';
import { AnimatedSelect, Field, money, number } from './Shared.jsx';

const COMPATIBLE_UNITS = {
  kg: ['kg', 'g'],
  g: ['g', 'kg'],
  litre: ['litre', 'ml'],
  ml: ['ml', 'litre'],
  piece: ['piece', 'packet', 'carton'],
  packet: ['packet', 'piece', 'carton'],
  carton: ['carton', 'piece'],
};

export function PurchasesTab({ api, suppliers, stock, purchases, busy, post }) {
  const rmItems = stock.filter(x => x.category !== 'finished_goods');
  const [form, setForm] = useState({
    supplier_id: suppliers[0]?.supplier_id || '',
    item_id: rmItems[0]?.item_id || '',
    quantity: 60,
    unit: rmItems[0]?.unit || 'kg',
    unit_rate: 45,
    reference_no: '',
  });
  const [checking, setChecking] = useState(false);
  const [dupPrompt, setDupPrompt] = useState(null);

  useEffect(() => {
    setForm(v => {
      const nextSup = suppliers.some(s => s.supplier_id === Number(v.supplier_id))
        ? v.supplier_id
        : (suppliers[0]?.supplier_id || '');
      const validItem = rmItems.find(x => x.item_id === Number(v.item_id)) || rmItems[0];
      return {
        ...v,
        supplier_id: nextSup,
        item_id: validItem?.item_id || '',
        unit: validItem && !rmItems.some(x => x.item_id === Number(v.item_id)) ? validItem.unit : v.unit,
      };
    });
  }, [suppliers, stock]);

  const selectedItem = rmItems.find(x => x.item_id === Number(form.item_id)) || rmItems[0];
  const unitChoices = selectedItem
    ? selectedItem.name.toLowerCase().includes('carton')
      ? ['piece', 'carton']
      : COMPATIBLE_UNITS[selectedItem.unit] || [selectedItem.unit]
    : ['kg'];

  async function submitPurchase() {
    const res = await post('/api/purchases', form, 'Purchase saved; stock and average cost updated');
    if (res) {
      setDupPrompt(null);
      setForm(v => ({ ...v, reference_no: '' }));
    }
  }

  async function handleFormSubmit(e) {
    e.preventDefault();
    setChecking(true);
    try {
      let latestList = purchases;
      if (api) {
        try {
          latestList = (await api.get('/api/purchases')).data;
        } catch {
          // fallback to current state list if check fails
        }
      }
      const today = new Date().toISOString().slice(0, 10);
      const recentMatch = latestList.find(
        p => p.item_id === Number(form.item_id) && p.purchase_date === today
      );
      if (recentMatch) {
        setDupPrompt(recentMatch);
        return;
      }
      await submitPurchase();
    } finally {
      setChecking(false);
    }
  }

  return (
    <>
      <div className="section-heading">
        <div>
          <span className="eyebrow">BUYING INGREDIENTS &amp; PACKING</span>
          <h2>Record a Material Purchase</h2>
          <p className="muted">
            Log incoming flour, oil, spices, or packing items. If someone already bought the same material today, you will be asked to confirm before saving.
          </p>
        </div>
      </div>

      {dupPrompt && (
        <div className="panel alert-panel" role="alert">
          <h3>Recently Bought Today — Do You Want to Buy Again?</h3>
          <p style={{ margin: '0 0 16px' }}>
            <b>{dupPrompt.item}</b> ({number(dupPrompt.quantity)} {dupPrompt.unit} from{' '}
            <b>{dupPrompt.supplier}</b>, Bill <b>{dupPrompt.reference_no}</b>) was already recorded today by{' '}
            <b>{dupPrompt.recorded_by || 'another user'}</b>.
          </p>
          <div style={{ display: 'flex', gap: '12px', flexWrap: 'wrap' }}>
            <button
              type="button"
              className="primary"
              disabled={busy}
              onClick={submitPurchase}
            >
              Yes, Continue &amp; Buy Again
            </button>
            <button
              type="button"
              className="secondary"
              disabled={busy}
              onClick={() => setDupPrompt(null)}
            >
              Cancel, Don&apos;t Buy
            </button>
          </div>
        </div>
      )}

      {(!suppliers.length || !rmItems.length) ? (
        <div className="hint-card">
          Add at least one Supplier and one Ingredient / Packing Item in <b>Catalog &amp; Recipes</b> before recording a purchase.
        </div>
      ) : (
      <form
        className="panel form-grid"
        onSubmit={handleFormSubmit}
      >
        <Field label="Bought From (Supplier)">
          <AnimatedSelect
            value={form.supplier_id}
            options={suppliers.map(s => ({
              value: s.supplier_id,
              label: `${s.supplier_name} · ${s.state}`,
            }))}
            onChange={val => {
              setDupPrompt(null);
              setForm(v => ({ ...v, supplier_id: Number(val) }));
            }}
          />
        </Field>
        <Field label="Ingredient / Packing Item">
          <AnimatedSelect
            value={form.item_id}
            options={rmItems.map(x => ({
              value: x.item_id,
              label: `${x.name} (${number(x.balance)} ${x.unit} in stock · Avg ${money(x.avg_rate)})`,
            }))}
            onChange={val => {
              const id = Number(val);
              const it = rmItems.find(x => x.item_id === id);
              setDupPrompt(null);
              setForm(v => ({ ...v, item_id: id, unit: it?.unit || v.unit }));
            }}
          />
        </Field>
        <Field label="Quantity Bought">
          <input
            type="number"
            min="0.001"
            step="0.001"
            value={form.quantity}
            onChange={e => setForm(v => ({ ...v, quantity: Number(e.target.value) }))}
            required
          />
        </Field>
        <Field label="Unit">
          <AnimatedSelect
            value={form.unit}
            options={unitChoices.map(u => ({ value: u, label: u }))}
            onChange={val => setForm(v => ({ ...v, unit: String(val) }))}
          />
        </Field>
        <Field label={`Price per ${form.unit} (₹)`}>
          <input
            type="number"
            min="0.01"
            step="0.01"
            value={form.unit_rate}
            onChange={e => setForm(v => ({ ...v, unit_rate: Number(e.target.value) }))}
            required
          />
        </Field>
        <Field label="Supplier Bill / Receipt No.">
          <input
            value={form.reference_no}
            onChange={e => setForm(v => ({ ...v, reference_no: e.target.value }))}
            placeholder="e.g. BILL-2026-002"
            required
          />
        </Field>
        <div className="form-action">
          <button className="primary" disabled={busy || checking}>
            {checking ? 'Checking…' : 'Save Purchase →'}
          </button>
        </div>
      </form>
      )}

      <div className="section-heading compact">
        <div>
          <span className="eyebrow">PAST PURCHASES</span>
          <h2>Purchase History</h2>
        </div>
      </div>
      <div className="table-wrap">
        <table>
          <thead>
            <tr>
              <th>Bill No.</th>
              <th>Date</th>
              <th>Supplier</th>
              <th>Item</th>
              <th>Recorded By</th>
              <th className="right">Quantity</th>
              <th className="right">Rate</th>
              <th className="right">Total Paid</th>
            </tr>
          </thead>
          <tbody>
            {purchases.map(p => (
              <tr key={p.purchase_id}>
                <td className="strong nowrap">{p.reference_no}</td>
                <td className="nowrap">{p.purchase_date}</td>
                <td>{p.supplier}</td>
                <td>{p.item}</td>
                <td>{p.recorded_by || '—'}</td>
                <td className="right numeric">{number(p.quantity)} {p.unit}</td>
                <td className="right numeric">{money(p.unit_rate)}</td>
                <td className="right numeric strong">{money(p.line_total)}</td>
              </tr>
            ))}
          </tbody>
        </table>
        {!purchases.length && <div className="empty">No purchases recorded yet.</div>}
      </div>
    </>
  );
}
