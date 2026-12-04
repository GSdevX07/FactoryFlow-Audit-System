import React, { useEffect, useState } from 'react';
import { AnimatedSelect, Field, money, number } from './Shared.jsx';

const CATEGORY_LABELS = {
  raw_material: 'Ingredient',
  packaging: 'Packing Item',
  finished_goods: 'Ready Snack',
};

export function MastersTab({ user, products, customers, suppliers, items, boms, busy, post }) {
  const isAdmin = user.role === 'admin';

  const [prodForm, setProdForm] = useState({
    sku: '', name: '', pack_size: '200g', packets_per_carton: 20, price: 50, gst: 5, hsn: '1905', opening_stock: 0,
  });
  const [custForm, setCustForm] = useState({
    name: '', customer_type: 'Retailer', state: 'Tamil Nadu', gstin: '', address: '', phone: '',
  });
  const [supForm, setSupForm] = useState({
    supplier_name: '', state: 'Tamil Nadu', gstin: '', phone: '',
  });
  const [itemForm, setItemForm] = useState({
    sku: '', name: '', category: 'raw_material', unit: 'kg', avg_rate: 0, opening_stock: 0,
  });

  const rmItems = items.filter(i => i.category !== 'finished_goods');
  const [bomForm, setBomForm] = useState({
    product_id: products[0]?.id || '',
    expected_output_packets: 200,
    materials: [{ item_id: rmItems[0]?.id || '', quantity_per_batch: 10, unit: rmItems[0]?.unit || 'kg' }],
  });

  useEffect(() => {
    setBomForm(v => ({
      ...v,
      product_id: products.some(p => p.id === Number(v.product_id)) ? v.product_id : (products[0]?.id || ''),
      materials: v.materials.map(line => {
        if (rmItems.some(i => i.id === Number(line.item_id))) return line;
        const first = rmItems[0];
        return first ? { ...line, item_id: first.id, unit: first.unit } : line;
      }),
    }));
  }, [products, items]);

  return (
    <>
      <div className="section-heading">
        <div>
          <span className="eyebrow">YOUR CATALOG &amp; CONTACTS</span>
          <h2>Snacks, Customers, Suppliers &amp; Recipes</h2>
          <p className="muted">
            {isAdmin ? 'Add or review the snack items you sell, your buyers, suppliers, and batch recipes.' : 'View-only directory of snacks, buyers, suppliers, and recipes.'}
          </p>
        </div>
      </div>

      <div className="table-wrap">
        <table>
          <thead>
            <tr>
              <th>Code</th>
              <th>Snack Item</th>
              <th>Pack Size</th>
              <th>HSN Code</th>
              <th className="right">Selling Price</th>
              <th className="right">GST %</th>
              <th className="right">Ready Packets</th>
            </tr>
          </thead>
          <tbody>
            {products.map(p => (
              <tr key={p.id}>
                <td className="muted nowrap">{p.sku}</td>
                <td className="strong">{p.name}</td>
                <td>{p.pack_size}</td>
                <td>{p.hsn}</td>
                <td className="right numeric">{money(p.price)}</td>
                <td className="right numeric">{p.gst}%</td>
                <td className="right numeric strong">{number(p.finished_stock)} pkts</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      {isAdmin && (
        <form
          className="panel form-grid"
          onSubmit={async e => {
            e.preventDefault();
            const res = await post('/api/products', prodForm, 'New snack product added');
            if (res) setProdForm({ sku: '', name: '', pack_size: '200g', packets_per_carton: 20, price: 50, gst: 5, hsn: '1905', opening_stock: 0 });
          }}
        >
          <div style={{ gridColumn: '1 / -1' }}><h3>Add a New Snack Product</h3></div>
          <Field label="Short Code (SKU)"><input value={prodForm.sku} onChange={e => setProdForm(v => ({ ...v, sku: e.target.value }))} placeholder="e.g. SEV-200" /></Field>
          <Field label="Snack Name"><input value={prodForm.name} onChange={e => setProdForm(v => ({ ...v, name: e.target.value }))} required /></Field>
          <Field label="Pack Size"><input value={prodForm.pack_size} onChange={e => setProdForm(v => ({ ...v, pack_size: e.target.value }))} required /></Field>
          <Field label="Selling Price (₹)"><input type="number" step="0.01" min="0.01" value={prodForm.price} onChange={e => setProdForm(v => ({ ...v, price: Number(e.target.value) }))} required /></Field>
          <Field label="Tax Rate (GST %)"><input type="number" step="0.01" min="0" value={prodForm.gst} onChange={e => setProdForm(v => ({ ...v, gst: Number(e.target.value) }))} required /></Field>
          <Field label="HSN Code"><input value={prodForm.hsn} onChange={e => setProdForm(v => ({ ...v, hsn: e.target.value }))} /></Field>
          <Field label="Starting Packets in Stock"><input type="number" min="0" value={prodForm.opening_stock} onChange={e => setProdForm(v => ({ ...v, opening_stock: Number(e.target.value) }))} /></Field>
          <div className="form-action"><button className="primary" disabled={busy}>Add Snack</button></div>
        </form>
      )}

      <div className="section-heading compact"><div><span className="eyebrow">BUYERS &amp; SELLERS</span><h2>Customers &amp; Suppliers</h2></div></div>
      <div className="table-wrap">
        <table>
          <thead><tr><th>Customer</th><th>Type</th><th>State</th><th>GSTIN</th><th>Address</th></tr></thead>
          <tbody>
            {customers.map(c => (
              <tr key={c.id}><td className="strong">{c.name}</td><td>{c.customer_type}</td><td>{c.state}</td><td>{c.gstin || 'Not registered'}</td><td>{c.address || '—'}</td></tr>
            ))}
          </tbody>
        </table>
      </div>

      {isAdmin && (
        <form
          className="panel form-grid"
          onSubmit={async e => {
            e.preventDefault();
            const res = await post('/api/customers', custForm, 'Customer added');
            if (res) setCustForm({ name: '', customer_type: 'Retailer', state: 'Tamil Nadu', gstin: '', address: '', phone: '' });
          }}
        >
          <div style={{ gridColumn: '1 / -1' }}><h3>Add a Customer</h3></div>
          <Field label="Business / Shop Name"><input value={custForm.name} onChange={e => setCustForm(v => ({ ...v, name: e.target.value }))} required /></Field>
          <Field label="Buyer Type">
            <AnimatedSelect
              value={custForm.customer_type}
              options={[
                { value: 'Retailer', label: 'Retailer' },
                { value: 'Distributor', label: 'Distributor' },
              ]}
              onChange={val => setCustForm(v => ({ ...v, customer_type: String(val) }))}
            />
          </Field>
          <Field label="State"><input value={custForm.state} onChange={e => setCustForm(v => ({ ...v, state: e.target.value }))} required /></Field>
          <Field label="GSTIN (if any)"><input value={custForm.gstin} onChange={e => setCustForm(v => ({ ...v, gstin: e.target.value }))} /></Field>
          <Field label="Address"><input value={custForm.address} onChange={e => setCustForm(v => ({ ...v, address: e.target.value }))} /></Field>
          <div className="form-action"><button className="primary" disabled={busy}>Add Customer</button></div>
        </form>
      )}

      <div className="table-wrap">
        <table>
          <thead><tr><th>ID</th><th>Supplier Name</th><th>State</th><th>GSTIN</th><th>Phone</th></tr></thead>
          <tbody>
            {suppliers.map(s => (
              <tr key={s.supplier_id}><td>#{s.supplier_id}</td><td className="strong">{s.supplier_name}</td><td>{s.state}</td><td>{s.gstin || '—'}</td><td>{s.phone || '—'}</td></tr>
            ))}
          </tbody>
        </table>
      </div>

      {isAdmin && (
        <>
          <form
            className="panel form-grid"
            onSubmit={async e => {
              e.preventDefault();
              const res = await post('/api/suppliers', supForm, 'Supplier added');
              if (res) setSupForm({ supplier_name: '', state: 'Tamil Nadu', gstin: '', phone: '' });
            }}
          >
            <div style={{ gridColumn: '1 / -1' }}><h3>Add a Supplier</h3></div>
            <Field label="Supplier Name"><input value={supForm.supplier_name} onChange={e => setSupForm(v => ({ ...v, supplier_name: e.target.value }))} required /></Field>
            <Field label="State"><input value={supForm.state} onChange={e => setSupForm(v => ({ ...v, state: e.target.value }))} required /></Field>
            <Field label="GSTIN (if any)"><input value={supForm.gstin} onChange={e => setSupForm(v => ({ ...v, gstin: e.target.value }))} /></Field>
            <Field label="Phone"><input value={supForm.phone} onChange={e => setSupForm(v => ({ ...v, phone: e.target.value }))} /></Field>
            <div className="form-action"><button className="primary" disabled={busy}>Add Supplier</button></div>
          </form>

          <form
            className="panel form-grid"
            onSubmit={async e => {
              e.preventDefault();
              const res = await post('/api/items', itemForm, 'Store item added');
              if (res) setItemForm({ sku: '', name: '', category: 'raw_material', unit: 'kg', avg_rate: 0, opening_stock: 0 });
            }}
          >
            <div style={{ gridColumn: '1 / -1' }}><h3>Add an Ingredient or Packing Item</h3></div>
            <Field label="Code (SKU)"><input value={itemForm.sku} onChange={e => setItemForm(v => ({ ...v, sku: e.target.value }))} placeholder="e.g. RM-CHILLI" /></Field>
            <Field label="Item Name"><input value={itemForm.name} onChange={e => setItemForm(v => ({ ...v, name: e.target.value }))} required /></Field>
            <Field label="Type">
              <AnimatedSelect
                value={itemForm.category}
                options={[
                  { value: 'raw_material', label: 'Ingredient' },
                  { value: 'packaging', label: 'Packing Item' },
                ]}
                onChange={val => setItemForm(v => ({ ...v, category: String(val) }))}
              />
            </Field>
            <Field label="Unit">
              <AnimatedSelect
                value={itemForm.unit}
                options={[
                  { value: 'kg', label: 'kg' },
                  { value: 'g', label: 'g' },
                  { value: 'litre', label: 'litre' },
                  { value: 'ml', label: 'ml' },
                  { value: 'piece', label: 'piece' },
                  { value: 'packet', label: 'packet' },
                  { value: 'carton', label: 'carton' },
                ]}
                onChange={val => setItemForm(v => ({ ...v, unit: String(val) }))}
              />
            </Field>
            <Field label="Starting Rate (₹)"><input type="number" step="0.01" min="0" value={itemForm.avg_rate} onChange={e => setItemForm(v => ({ ...v, avg_rate: Number(e.target.value) }))} /></Field>
            <Field label="Starting Stock"><input type="number" step="0.001" min="0" value={itemForm.opening_stock} onChange={e => setItemForm(v => ({ ...v, opening_stock: Number(e.target.value) }))} /></Field>
            <div className="form-action"><button className="primary" disabled={busy}>Add Item</button></div>
          </form>
        </>
      )}

      <div className="section-heading compact"><div><span className="eyebrow">BATCH RECIPES (BOM)</span><h2>Standard Recipes</h2></div></div>
      {boms.map(b => (
        <div className="panel" key={b.bom_id}>
          <h3>Recipe #{b.bom_id} · {b.product_name} (Makes {b.expected_output_packets} packets per batch)</h3>
          <div className="table-wrap" style={{ marginBottom: 0 }}>
            <table>
              <thead><tr><th>Ingredient / Packing</th><th>Type</th><th className="right">Needed per Batch</th><th>Unit</th></tr></thead>
              <tbody>
                {b.materials.map(m => (
                  <tr key={m.item_id}><td className="strong">{m.item_name}</td><td><span className="tag">{CATEGORY_LABELS[m.category] || (m.category || '').replace('_', ' ')}</span></td><td className="right numeric">{number(m.quantity_per_batch)}</td><td>{m.unit}</td></tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      ))}

      {isAdmin && (products.length === 0 || rmItems.length === 0) && (
        <div className="hint-card">
          Add at least one snack product and one ingredient/packing item above before creating a batch recipe.
        </div>
      )}

      {isAdmin && products.length > 0 && rmItems.length > 0 && (
        <form
          className="panel"
          onSubmit={async e => {
            e.preventDefault();
            await post('/api/bom', bomForm, 'Recipe saved');
          }}
        >
          <h3>Create a New Batch Recipe</h3>
          <div className="form-grid" style={{ marginBottom: 16 }}>
            <Field label="For Snack Product">
              <AnimatedSelect
                value={bomForm.product_id}
                options={products.map(p => ({ value: p.id, label: p.name }))}
                onChange={val => setBomForm(v => ({ ...v, product_id: Number(val) }))}
              />
            </Field>
            <Field label="Packets Expected per Batch">
              <input type="number" min="1" value={bomForm.expected_output_packets} onChange={e => setBomForm(v => ({ ...v, expected_output_packets: Number(e.target.value) }))} required />
            </Field>
          </div>
          {bomForm.materials.map((line, idx) => (
            <div className="form-grid" key={idx} style={{ marginBottom: 12 }}>
              <Field label="Ingredient / Packing">
                <AnimatedSelect
                  value={line.item_id}
                  options={rmItems.map(i => ({ value: i.id, label: `${i.name} (${i.unit})` }))}
                  onChange={val => {
                    const id = Number(val);
                    const it = rmItems.find(x => x.id === id);
                    setBomForm(v => {
                      const next = [...v.materials];
                      next[idx] = { ...next[idx], item_id: id, unit: it?.unit || next[idx].unit };
                      return { ...v, materials: next };
                    });
                  }}
                />
              </Field>
              <Field label="Quantity per Batch">
                <input
                  type="number"
                  step="0.001"
                  min="0.001"
                  value={line.quantity_per_batch}
                  onChange={e => {
                    const val = Number(e.target.value);
                    setBomForm(v => {
                      const next = [...v.materials];
                      next[idx] = { ...next[idx], quantity_per_batch: val };
                      return { ...v, materials: next };
                    });
                  }}
                  required
                />
              </Field>
              <div className="form-action">
                <button type="button" className="secondary" onClick={() => setBomForm(v => ({ ...v, materials: v.materials.filter((_, i) => i !== idx) }))} disabled={bomForm.materials.length <= 1}>
                  Remove
                </button>
              </div>
            </div>
          ))}
          <div style={{ display: 'flex', gap: 12, flexWrap: 'wrap' }}>
            <button type="button" className="secondary" onClick={() => setBomForm(v => ({ ...v, materials: [...v.materials, { item_id: rmItems[0].id, quantity_per_batch: 1, unit: rmItems[0].unit }] }))}>
              + Add Another Item
            </button>
            <button className="primary" disabled={busy}>Save Recipe</button>
          </div>
        </form>
      )}
    </>
  );
}
