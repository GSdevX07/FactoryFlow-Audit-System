import React, { useEffect, useState } from 'react';
import { AnimatedSelect, Field, Variance, money, number } from './Shared.jsx';

const COMPATIBLE_UNITS = {
  kg: ['kg', 'g'],
  g: ['g', 'kg'],
  litre: ['litre', 'ml'],
  ml: ['ml', 'litre'],
  piece: ['piece', 'packet', 'carton'],
  packet: ['packet', 'piece', 'carton'],
  carton: ['carton', 'piece'],
};

function unitsForItem(name, baseUnit) {
  if ((name || '').toLowerCase().includes('carton')) {
    return ['piece', 'carton'];
  }
  return COMPATIBLE_UNITS[baseUnit] || [baseUnit];
}

export function ProductionTab({ boms, runs, busy, post }) {
  const [selectedBomId, setSelectedBomId] = useState(boms[0]?.bom_id || 1);
  const [batches, setBatches] = useState(1);
  const [goodPackets, setGoodPackets] = useState(188);
  const [damagedPouches, setDamagedPouches] = useState(6);
  const [cartonsUsed, setCartonsUsed] = useState(9);
  const [labour, setLabour] = useState(1200);
  const [utilities, setUtilities] = useState(600);
  const [consumption, setConsumption] = useState({});
  const [costForm, setCostForm] = useState({ run_id: 1, labour: 1200, utilities: 600 });

  const activeBom = boms.find(b => b.bom_id === Number(selectedBomId)) || boms[0];

  useEffect(() => {
    if (!activeBom) return;
    const next = {};
    for (const m of activeBom.materials || []) {
      next[m.item_id] = {
        quantity: Number((m.quantity_per_batch * batches).toFixed(3)),
        unit: m.unit,
      };
    }
    setConsumption(next);
    setGoodPackets(activeBom.expected_output_packets * batches);
    setDamagedPouches(0);
    const cartonLine = (activeBom.materials || []).find(m =>
      m.item_name.toLowerCase().includes('carton')
    );
    setCartonsUsed(cartonLine ? Math.round(cartonLine.quantity_per_batch * batches) : 0);
  }, [activeBom?.bom_id, batches]);

  useEffect(() => {
    if (runs[0]?.run_id) {
      setCostForm(v => ({ ...v, run_id: runs[0].run_id }));
    }
  }, [runs.length]);

  const expectedOutput = activeBom ? activeBom.expected_output_packets * batches : 0;

  return (
    <>
      <div className="section-heading">
        <div>
          <span className="eyebrow">KITCHEN &amp; PACKING</span>
          <h2>Make a Production Batch</h2>
          <p className="muted">
            Pick a snack recipe, enter how many good and damaged packets you made, and record the actual ingredients used. Stock and cost per packet update automatically.
          </p>
        </div>
      </div>

      {activeBom ? (
        <div className="panel">
          <form
            onSubmit={async e => {
              e.preventDefault();
              const payload = {
                bom_id: activeBom.bom_id,
                batches: Number(batches),
                good_packets: Number(goodPackets),
                damaged_pouches: Number(damagedPouches),
                cartons_used: Number(cartonsUsed),
                labour: Number(labour),
                utilities: Number(utilities),
                actual_consumption: consumption,
              };
              await post('/api/production/execute', payload, 'Batch saved; stock and cost per packet updated');
            }}
          >
            <div className="form-grid">
              <Field label="Snack Recipe">
                <AnimatedSelect
                  value={activeBom.bom_id}
                  options={boms.map(b => ({
                    value: b.bom_id,
                    label: `${b.product_name} · ${b.expected_output_packets} pkts per batch`,
                  }))}
                  onChange={val => setSelectedBomId(Number(val))}
                />
              </Field>
              <Field label="Number of Batches">
                <input
                  type="number"
                  min="1"
                  value={batches}
                  onChange={e => setBatches(Math.max(1, Number(e.target.value)))}
                />
              </Field>
              <Field label="Expected Packets (from Recipe)">
                <input type="number" value={expectedOutput} readOnly className="readonly-input" />
              </Field>
              <Field label="Good Packets Made">
                <input
                  type="number"
                  min="1"
                  max={expectedOutput}
                  value={goodPackets}
                  onChange={e => setGoodPackets(Number(e.target.value))}
                  required
                />
              </Field>
              <Field label="Damaged / Torn Pouches">
                <input
                  type="number"
                  min="0"
                  value={damagedPouches}
                  onChange={e => setDamagedPouches(Number(e.target.value))}
                />
              </Field>
              <Field label="Cartons Packed">
                <input
                  type="number"
                  min="0"
                  value={cartonsUsed}
                  onChange={e => setCartonsUsed(Number(e.target.value))}
                />
              </Field>
              <Field label="Staff Wages (₹)">
                <input
                  type="number"
                  min="0"
                  step="0.01"
                  value={labour}
                  onChange={e => setLabour(Number(e.target.value))}
                />
              </Field>
              <Field label="Gas & Electricity (₹)">
                <input
                  type="number"
                  min="0"
                  step="0.01"
                  value={utilities}
                  onChange={e => setUtilities(Number(e.target.value))}
                />
              </Field>
            </div>

            <h3 className="subheading">
              Actual Ingredients &amp; Packing Used (Total pouches must equal {goodPackets} good + {damagedPouches} damaged = {goodPackets + damagedPouches} pcs)
            </h3>
            <div className="consumption-grid">
              {(activeBom.materials || []).map(m => {
                const entry = consumption[m.item_id] || { quantity: m.quantity_per_batch * batches, unit: m.unit };
                const unitChoices = unitsForItem(m.item_name, m.base_unit);
                return (
                  <div className="field" key={m.item_id}>
                    <span>
                      {m.item_name} (Recipe: {number(m.quantity_per_batch * batches)} {m.unit} · In stock: {number(m.available_balance)} {m.base_unit})
                    </span>
                    <div style={{ display: 'flex', gap: '8px' }}>
                      <input
                        type="number"
                        min="0"
                        step="0.001"
                        value={entry.quantity}
                        onChange={e =>
                          setConsumption(v => ({
                            ...v,
                            [m.item_id]: { ...entry, quantity: Number(e.target.value) },
                          }))
                        }
                        required
                      />
                      <AnimatedSelect
                        style={{ width: '116px', flexShrink: 0 }}
                        value={entry.unit}
                        options={unitChoices.map(u => ({ value: u, label: u }))}
                        onChange={val =>
                          setConsumption(v => ({
                            ...v,
                            [m.item_id]: { ...entry, unit: String(val) },
                          }))
                        }
                      />
                    </div>
                  </div>
                );
              })}
            </div>
            <button className="primary" disabled={busy}>
              Save Batch &amp; Update Stock →
            </button>
          </form>
        </div>
      ) : (
        <div className="hint-card">No recipes configured yet. Add a recipe in Catalog &amp; Recipes.</div>
      )}

      <div className="section-heading compact">
        <div>
          <span className="eyebrow">PAST BATCHES &amp; COSTING</span>
          <h2>Finished Batches</h2>
        </div>
      </div>

      <div className="table-wrap">
        <table>
          <thead>
            <tr>
              <th>Batch</th>
              <th>Snack</th>
              <th>Date</th>
              <th className="right">Expected</th>
              <th className="right">Good</th>
              <th className="right">Damaged</th>
              <th className="right">Yield Diff</th>
              <th className="right">Ingredients</th>
              <th className="right">Wages &amp; Gas</th>
              <th className="right">Total Cost</th>
              <th className="right">Cost / Pkt</th>
              <th className="right">Profit / Pkt</th>
            </tr>
          </thead>
          <tbody>
            {runs.map(r => (
              <tr key={r.run_id}>
                <td className="strong">#{r.run_id}</td>
                <td>{r.product_name}</td>
                <td className="nowrap">{r.run_date}</td>
                <td className="right numeric">{r.expected}</td>
                <td className="right numeric">{r.actual}</td>
                <td className="right numeric">{r.damaged_pouches}</td>
                <td className="right">
                  <Variance value={r.yield_variance_percent} />
                </td>
                <td className="right numeric">{money(r.material_cost)}</td>
                <td className="right numeric">{money(Number(r.labour) + Number(r.utilities))}</td>
                <td className="right numeric strong">{money(r.total_cost)}</td>
                <td className="right numeric strong">{money(r.cost_per_packet)}</td>
                <td className="right numeric">{money(r.margin_per_packet)}</td>
              </tr>
            ))}
          </tbody>
        </table>
        {!runs.length && <div className="empty">No batches recorded yet.</div>}
      </div>

      {runs.map(r => (
        <div className="panel" key={`cons-${r.run_id}`}>
          <h3>
            Batch #{r.run_id} · {r.product_name} — What Was Used
          </h3>
          <div className="table-wrap" style={{ marginBottom: 0 }}>
            <table>
              <thead>
                <tr>
                  <th>Material</th>
                  <th className="right">Recipe Plan</th>
                  <th className="right">Actually Used</th>
                  <th className="right">Difference</th>
                  <th className="right">Avg Rate</th>
                  <th className="right">Cost</th>
                </tr>
              </thead>
              <tbody>
                {(r.consumption || []).map(c => (
                  <tr key={c.item_id}>
                    <td className="strong">{c.item}</td>
                    <td className="right numeric">
                      {number(c.planned)} {c.unit}
                    </td>
                    <td className="right numeric">
                      {number(c.actual)} {c.unit}
                    </td>
                    <td className="right">
                      <Variance value={c.variance_percent} />
                    </td>
                    <td className="right numeric">{money(c.unit_rate)}/{c.unit}</td>
                    <td className="right numeric strong">{money(c.material_cost)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      ))}

      <div className="panel cost-panel">
        <h3>Update Wages or Gas Cost for a Past Batch</h3>
        <form
          className="form-grid"
          onSubmit={e => {
            e.preventDefault();
            post('/api/production/cost', costForm, 'Batch costs updated');
          }}
        >
          <Field label="Batch Number">
            <input
              type="number"
              min="1"
              value={costForm.run_id}
              onChange={e => setCostForm(v => ({ ...v, run_id: Number(e.target.value) }))}
            />
          </Field>
          <Field label="Staff Wages (₹)">
            <input
              type="number"
              min="0"
              step="0.01"
              value={costForm.labour}
              onChange={e => setCostForm(v => ({ ...v, labour: Number(e.target.value) }))}
            />
          </Field>
          <Field label="Gas & Electricity (₹)">
            <input
              type="number"
              min="0"
              step="0.01"
              value={costForm.utilities}
              onChange={e => setCostForm(v => ({ ...v, utilities: Number(e.target.value) }))}
            />
          </Field>
          <div className="form-action">
            <button className="secondary" disabled={busy}>
              Update Batch Cost
            </button>
          </div>
        </form>
      </div>
    </>
  );
}
