import React from 'react';
import { TableState, number, money } from './Shared.jsx';

const CATEGORY_LABELS = {
  raw_material: 'Ingredient',
  packaging: 'Packing Item',
  finished_goods: 'Ready Snack',
};

export function InventoryTab({ stock, ledger, loading, stockError, ledgerError }) {
  return (
    <>
      <div className="section-heading">
        <div>
          <span className="eyebrow">STORE ROOM</span>
          <h2>Current Stock &amp; Value</h2>
          <p className="muted">
            Every stock balance is calculated automatically from incoming purchases, batch production, and customer deliveries.
          </p>
        </div>
      </div>

      <div className="table-wrap">
        <table>
          <thead>
            <tr>
              <th>Code</th>
              <th>Item Name</th>
              <th>Type</th>
              <th>Unit</th>
              <th className="right">Average Cost</th>
              <th className="right">In Stock Now</th>
              <th className="right">Total Value</th>
            </tr>
          </thead>
          <tbody>
            {stock.map(x => (
              <tr key={x.item_id}>
                <td className="muted nowrap">{x.sku}</td>
                <td className="strong">{x.name}</td>
                <td><span className="tag">{CATEGORY_LABELS[x.category] || x.category.replace('_', ' ')}</span></td>
                <td>{x.unit}</td>
                <td className="right numeric">{x.avg_rate != null ? money(x.avg_rate) : '—'}</td>
                <td className="right numeric strong">{number(x.balance)}</td>
                <td className="right numeric">{x.stock_value != null ? money(x.stock_value) : '—'}</td>
              </tr>
            ))}
          </tbody>
        </table>
        <TableState loading={loading} error={stockError} count={stock.length} emptyText="No stock items found." />
      </div>

      <div className="section-heading compact">
        <div>
          <span className="eyebrow">IN &amp; OUT LOG</span>
          <h2>Stock History (Every Movement)</h2>
        </div>
      </div>
      <div className="table-wrap">
        <table>
          <thead>
            <tr>
              <th>Entry</th>
              <th>Item</th>
              <th>Reason</th>
              <th>Document</th>
              <th>Notes</th>
              <th className="right">Change</th>
            </tr>
          </thead>
          <tbody>
            {ledger.map(r => (
              <tr key={r.movement_id}>
                <td>#{r.movement_id}</td>
                <td className="strong">{r.item}</td>
                <td>{r.source}</td>
                <td>{r.reference_type ? `${r.reference_type} #${r.reference_id || ''}` : 'Opening Balance'}</td>
                <td className="muted">{r.notes || '—'}</td>
                <td className="right numeric strong">
                  {r.delta > 0 ? '+' : ''}
                  {number(r.delta)} {r.unit}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
        <TableState loading={loading} error={ledgerError} count={ledger.length} emptyText="No stock movements recorded yet." />
      </div>
    </>
  );
}
