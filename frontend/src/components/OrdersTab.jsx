import React, { useEffect, useState } from 'react';
import { AnimatedSelect, Field, OrdersTable, money, number } from './Shared.jsx';

export function OrdersTab({
  user,
  customers,
  products,
  orders,
  invoices,
  dispatches,
  busy,
  loading,
  ordersError,
  post,
  put,
  action,
  download,
}) {
  const isAdmin = user.role === 'admin';
  const isSales = user.role === 'salesman';

  const [orderForm, setOrderForm] = useState({
    customer_id: customers[0]?.id || 1,
    product_id: products[0]?.id || 1,
    quantity: 150,
    notes: '',
  });
  const [shortageNotice, setShortageNotice] = useState(null);
  const [editingOrder, setEditingOrder] = useState(null);
  const [cancelTarget, setCancelTarget] = useState(null);
  const [cancelReason, setCancelReason] = useState('Cancelled by admin');

  useEffect(() => {
    setOrderForm(v => ({
      ...v,
      customer_id: customers.some(c => c.id === Number(v.customer_id)) ? v.customer_id : (customers[0]?.id || ''),
      product_id: products.some(p => p.id === Number(v.product_id)) ? v.product_id : (products[0]?.id || ''),
    }));
  }, [customers, products]);

  const selectedProduct = products.find(p => p.id === Number(orderForm.product_id));
  const customerOptions = customers.map(c => ({
    value: c.id,
    label: `${c.name} · ${c.state}`,
  }));
  const productOptions = products.map(p => ({
    value: p.id,
    label: `${p.name} (${p.pack_size}) · ${money(p.price)}`,
  }));

  async function submitOrder(payload) {
    const res = await post('/api/orders', payload, 'Order placed successfully');
    if (res) {
      setShortageNotice(null);
      setOrderForm(v => ({ ...v, quantity: payload.quantity, notes: '' }));
    }
  }

  return (
    <>
      <div className="section-heading">
        <div>
          <span className="eyebrow">CUSTOMER SALES</span>
          <h2>{isSales ? 'Place a New Order' : 'Orders, Tax Bills & Deliveries'}</h2>
          <p className="muted">
            Take an order, approve it after checking stock, create a GST tax bill, and then send out the packets.
          </p>
        </div>
      </div>

      {!isSales && (
        <div className="step-bar">
          <span className="step-chip">1. Place Order</span>
          <span>→</span>
          <span className="step-chip">2. Check Stock &amp; Approve</span>
          <span>→</span>
          <span className="step-chip">3. Create Tax Bill</span>
          <span>→</span>
          <span className="step-chip">4. Send Goods</span>
        </div>
      )}

      {(isSales || isAdmin) && (!customers.length || !products.length) && (
        <div className="hint-card">
          Add at least one Customer and one Snack Product in <b>Catalog &amp; Recipes</b> before placing an order.
        </div>
      )}

      {(isSales || isAdmin) && customers.length > 0 && products.length > 0 && (
        <form
          className="panel form-grid"
          onSubmit={async e => {
            e.preventDefault();
            const available = Number(selectedProduct?.finished_stock || 0);
            const requested = Number(orderForm.quantity || 0);
            if (selectedProduct && requested > available) {
              setShortageNotice({
                productName: selectedProduct.name,
                requested,
                available,
                shortage: requested - available,
              });
              return;
            }
            await submitOrder(orderForm);
          }}
        >
          <Field label="Customer">
            <AnimatedSelect
              value={orderForm.customer_id}
              options={customerOptions}
              onChange={val => {
                setShortageNotice(null);
                setOrderForm(v => ({ ...v, customer_id: Number(val) }));
              }}
            />
          </Field>
          <Field
            label={`Snack Item ${
              selectedProduct ? `(${number(selectedProduct.finished_stock)} pkts ready)` : ''
            }`}
          >
            <AnimatedSelect
              value={orderForm.product_id}
              options={productOptions}
              onChange={val => {
                setShortageNotice(null);
                setOrderForm(v => ({ ...v, product_id: Number(val) }));
              }}
            />
          </Field>
          <Field label="How many packets?">
            <input
              type="number"
              min="1"
              value={orderForm.quantity}
              onChange={e => {
                setShortageNotice(null);
                setOrderForm(v => ({ ...v, quantity: Number(e.target.value) }));
              }}
              required
            />
          </Field>
          <Field label="Delivery Note (optional)">
            <input
              value={orderForm.notes}
              onChange={e => setOrderForm(v => ({ ...v, notes: e.target.value }))}
              placeholder="Any special request"
            />
          </Field>
          <div className="form-action">
            <button className="primary" disabled={busy}>
              Place Order →
            </button>
          </div>

          {shortageNotice && (
            <div className="hint-card" style={{ gridColumn: '1 / -1', margin: '4px 0 0' }}>
              <div style={{ fontWeight: 700, marginBottom: 6 }}>
                Stock Notice: Only {number(shortageNotice.available)} packets ready in stock
              </div>
              <div style={{ marginBottom: 12 }}>
                You entered <b>{number(shortageNotice.requested)} packets</b> of{' '}
                <b>{shortageNotice.productName}</b>, which is{' '}
                <b>{number(shortageNotice.shortage)} packets more</b> than current finished stock. Choose how you want to proceed:
              </div>
              <div style={{ display: 'flex', gap: 10, flexWrap: 'wrap' }}>
                {shortageNotice.available > 0 && (
                  <button
                    type="button"
                    className="secondary"
                    disabled={busy}
                    onClick={() => submitOrder({ ...orderForm, quantity: shortageNotice.available })}
                  >
                    Order Available Stock Only ({number(shortageNotice.available)} pkts)
                  </button>
                )}
                <button
                  type="button"
                  className="primary"
                  disabled={busy}
                  onClick={() => submitOrder(orderForm)}
                >
                  Place Full Order ({number(shortageNotice.requested)} pkts · Need {number(shortageNotice.shortage)} from Production)
                </button>
                <button
                  type="button"
                  className="secondary"
                  disabled={busy}
                  onClick={() => setShortageNotice(null)}
                >
                  Cancel &amp; Change Quantity
                </button>
              </div>
            </div>
          )}
        </form>
      )}

      {editingOrder && (
        <form
          className="panel form-grid"
          onSubmit={async e => {
            e.preventDefault();
            const res = await put(
              `/api/orders/${editingOrder.id}`,
              {
                customer_id: Number(editingOrder.customer_id),
                product_id: Number(editingOrder.product_id),
                quantity: Number(editingOrder.quantity),
                notes: editingOrder.notes || '',
              },
              `Order #${editingOrder.id} updated`
            );
            if (res) setEditingOrder(null);
          }}
        >
          <div style={{ gridColumn: '1 / -1' }}>
            <h3>Change Order #{editingOrder.id}</h3>
          </div>
          <Field label="Customer">
            <AnimatedSelect
              value={editingOrder.customer_id}
              options={customerOptions}
              onChange={val => setEditingOrder(v => ({ ...v, customer_id: Number(val) }))}
            />
          </Field>
          <Field label="Snack Item">
            <AnimatedSelect
              value={editingOrder.product_id}
              options={products.map(p => ({ value: p.id, label: p.name }))}
              onChange={val => setEditingOrder(v => ({ ...v, product_id: Number(val) }))}
            />
          </Field>
          <Field label="Packets">
            <input
              type="number"
              min="1"
              value={editingOrder.quantity}
              onChange={e => setEditingOrder(v => ({ ...v, quantity: Number(e.target.value) }))}
              required
            />
          </Field>
          <div className="form-action">
            <button className="primary" disabled={busy}>
              Save Changes
            </button>
            <button type="button" className="secondary" onClick={() => setEditingOrder(null)}>
              Cancel
            </button>
          </div>
        </form>
      )}

      <OrdersTable
        orders={orders}
        customers={customers}
        products={products}
        admin={isAdmin}
        canEdit={isAdmin || isSales}
        loading={loading}
        error={ordersError}
        onEdit={o => setEditingOrder({ ...o })}
        onApprove={id => action(`/api/orders/${id}/approve`, 'Order stock check completed')}
        onReject={id => post(`/api/orders/${id}/reject`, { reason: 'Declined by admin' }, 'Order declined')}
        onInvoice={id => action(`/api/orders/${id}/invoice`, 'Tax bill created')}
      />

      {!isSales && (
        <>
          <div className="section-heading compact">
            <div>
              <span className="eyebrow">TAX BILLS &amp; DISPATCH</span>
              <h2>Tax Bills (Invoices)</h2>
              <p className="muted">Bills calculate CGST+SGST for Tamil Nadu or IGST for other states. Sending goods deducts stock separately.</p>
            </div>
          </div>
          <div className="table-wrap">
            <table>
              <thead>
                <tr>
                  <th>Bill No.</th>
                  <th>Date</th>
                  <th>Customer</th>
                  <th>Item</th>
                  <th className="right">Qty</th>
                  <th className="right">Amount</th>
                  <th className="right">CGST</th>
                  <th className="right">SGST</th>
                  <th className="right">IGST</th>
                  <th className="right">Total</th>
                  <th>Delivery</th>
                  <th>Actions</th>
                </tr>
              </thead>
              <tbody>
                {invoices.map(inv => (
                  <tr key={inv.invoice_id}>
                    <td className="strong nowrap">
                      {inv.invoice_no}
                      {inv.status === 'cancelled' && <span className="status warn" style={{ marginLeft: 8 }}>cancelled</span>}
                    </td>
                    <td className="nowrap">{inv.invoice_date}</td>
                    <td>{inv.customer_name}</td>
                    <td>{inv.product_name}</td>
                    <td className="right numeric">{inv.quantity}</td>
                    <td className="right numeric">{money(inv.taxable)}</td>
                    <td className="right numeric">{money(inv.cgst)}</td>
                    <td className="right numeric">{money(inv.sgst)}</td>
                    <td className="right numeric">{money(inv.igst)}</td>
                    <td className="right numeric strong">{money(inv.total)}</td>
                    <td>
                      <span className={inv.dispatched ? 'status good' : 'status warn'}>
                        {inv.dispatched ? 'Sent Out' : 'Waiting'}
                      </span>
                    </td>
                    <td className="actions">
                      <div className="actions-list">
                        <button
                          className="mini"
                          onClick={() => download(`/api/invoices/${inv.invoice_id}/pdf`, `${inv.invoice_no}.pdf`)}
                        >
                          PDF
                        </button>
                        {isAdmin && inv.status === 'posted' && !inv.dispatched && (
                          <button
                            className="mini"
                            onClick={() =>
                              action(`/api/invoices/${inv.invoice_id}/dispatch`, `Sent goods for ${inv.invoice_no}; stock updated`)
                            }
                          >
                            Send Goods
                          </button>
                        )}
                        {isAdmin && inv.status === 'posted' && Number(inv.paid) === 0 && (
                          <button
                            className="mini"
                            onClick={() => setCancelTarget(inv)}
                          >
                            Cancel Bill
                          </button>
                        )}
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
            {!invoices.length && <div className="empty">No tax bills created yet.</div>}
          </div>

          {cancelTarget && (
            <form
              className="panel form-grid"
              onSubmit={async e => {
                e.preventDefault();
                const res = await post(
                  `/api/invoices/${cancelTarget.invoice_id}/cancel`,
                  { reason: cancelReason },
                  `Bill ${cancelTarget.invoice_no} cancelled via credit note`
                );
                if (res) setCancelTarget(null);
              }}
            >
              <div style={{ gridColumn: '1 / -1' }}>
                <h3>Cancel Bill {cancelTarget.invoice_no} (Issues a Credit Note &amp; Returns Stock)</h3>
              </div>
              <Field label="Reason for Cancellation">
                <input value={cancelReason} onChange={e => setCancelReason(e.target.value)} required />
              </Field>
              <div className="form-action">
                <button className="primary" disabled={busy}>
                  Confirm Cancel
                </button>
                <button type="button" className="secondary" onClick={() => setCancelTarget(null)}>
                  Close
                </button>
              </div>
            </form>
          )}

          {dispatches.length > 0 && (
            <>
              <div className="section-heading compact">
                <div>
                  <span className="eyebrow">DELIVERY HISTORY</span>
                  <h2>Sent Shipments</h2>
                </div>
              </div>
              <div className="table-wrap">
                <table>
                  <thead>
                    <tr>
                      <th>ID</th>
                      <th>Bill No.</th>
                      <th>Product</th>
                      <th className="right">Packets Sent</th>
                      <th>Date</th>
                      <th>Status</th>
                    </tr>
                  </thead>
                  <tbody>
                    {dispatches.map(d => (
                      <tr key={d.dispatch_id}>
                        <td>#{d.dispatch_id}</td>
                        <td className="strong">{d.invoice_no}</td>
                        <td>{d.product_name}</td>
                        <td className="right numeric">{d.quantity_dispatched}</td>
                        <td>{d.dispatch_date}</td>
                        <td><span className="status good">Sent Out</span></td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </>
          )}
        </>
      )}
    </>
  );
}
