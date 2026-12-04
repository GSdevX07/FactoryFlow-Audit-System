import React, { useEffect, useId, useRef, useState } from 'react';

export const money = n =>
  new Intl.NumberFormat('en-IN', {
    style: 'currency',
    currency: 'INR',
    maximumFractionDigits: 2,
  }).format(Number(n || 0));

export const number = n =>
  new Intl.NumberFormat('en-IN', { maximumFractionDigits: 3 }).format(Number(n || 0));

const STATUS_LABELS = {
  submitted: 'New Order',
  stock_shortage: 'Low Stock',
  approved: 'Ready to Bill',
  invoiced: 'Billed',
  dispatched: 'Sent Out',
  rejected: 'Declined',
};

export function Metric({ label, value, note }) {
  return (
    <div className="metric-card">
      <span>{label}</span>
      <strong>{value}</strong>
      <small>{note}</small>
    </div>
  );
}

export function Field({ label, children }) {
  return (
    <div className="field">
      <span className="field-label">{label}</span>
      {children}
    </div>
  );
}

/**
 * Custom animated dropdown replacing native OS <select> popups so labels
 * never get clipped and options open in a rounded, animated menu.
 */
export function AnimatedSelect({
  value,
  onChange,
  options = [],
  placeholder = 'Select an option',
  disabled = false,
  className = '',
  style,
}) {
  const [open, setOpen] = useState(false);
  const [openUp, setOpenUp] = useState(false);
  const [activeIndex, setActiveIndex] = useState(-1);
  const rootRef = useRef(null);
  const listId = useId();

  const selectedIndex = options.findIndex(o => String(o.value) === String(value));
  const selectedOption = selectedIndex >= 0 ? options[selectedIndex] : null;

  useEffect(() => {
    if (!open) return undefined;
    const handleOutside = e => {
      if (rootRef.current && !rootRef.current.contains(e.target)) {
        setOpen(false);
      }
    };
    const handleEscape = e => {
      if (e.key === 'Escape') setOpen(false);
    };
    document.addEventListener('mousedown', handleOutside);
    document.addEventListener('keydown', handleEscape);
    return () => {
      document.removeEventListener('mousedown', handleOutside);
      document.removeEventListener('keydown', handleEscape);
    };
  }, [open]);

  function toggleOpen() {
    if (disabled) return;
    if (!open && rootRef.current) {
      const rect = rootRef.current.getBoundingClientRect();
      const spaceBelow = window.innerHeight - rect.bottom;
      setOpenUp(spaceBelow < 240 && rect.top > spaceBelow);
      setActiveIndex(selectedIndex >= 0 ? selectedIndex : 0);
    }
    setOpen(prev => !prev);
  }

  function selectOption(opt) {
    if (disabled) return;
    onChange(opt.value);
    setOpen(false);
  }

  function handleKeyDown(e) {
    if (disabled) return;
    if (e.key === 'ArrowDown') {
      e.preventDefault();
      if (!open) {
        toggleOpen();
      } else if (options.length) {
        setActiveIndex(i => (i + 1) % options.length);
      }
    } else if (e.key === 'ArrowUp') {
      e.preventDefault();
      if (!open) {
        toggleOpen();
      } else if (options.length) {
        setActiveIndex(i => (i - 1 + options.length) % options.length);
      }
    } else if (e.key === 'Enter' || e.key === ' ') {
      e.preventDefault();
      if (!open) {
        toggleOpen();
      } else if (activeIndex >= 0 && options[activeIndex]) {
        selectOption(options[activeIndex]);
      }
    } else if (e.key === 'Tab' && open) {
      setOpen(false);
    }
  }

  return (
    <div
      ref={rootRef}
      className={`animated-select ${open ? 'open' : ''} ${openUp ? 'open-up' : ''} ${className}`.trim()}
      style={style}
    >
      <button
        type="button"
        className="animated-select-trigger"
        onClick={toggleOpen}
        onKeyDown={handleKeyDown}
        disabled={disabled}
        aria-haspopup="listbox"
        aria-expanded={open}
        aria-controls={listId}
        title={selectedOption ? selectedOption.label : placeholder}
      >
        <span className={`animated-select-value ${selectedOption ? '' : 'placeholder'}`}>
          {selectedOption ? selectedOption.label : placeholder}
        </span>
        <svg
          className="animated-select-arrow"
          width="16"
          height="16"
          viewBox="0 0 16 16"
          fill="none"
          aria-hidden="true"
        >
          <path
            d="M4 6L8 10L12 6"
            stroke="currentColor"
            strokeWidth="1.8"
            strokeLinecap="round"
            strokeLinejoin="round"
          />
        </svg>
      </button>

      {open && (
        <div className="animated-select-menu" id={listId} role="listbox">
          {options.length === 0 ? (
            <div className="animated-select-empty">No options available</div>
          ) : (
            options.map((opt, idx) => {
              const isSelected = String(opt.value) === String(value);
              const isHighlighted = idx === activeIndex;
              return (
                <button
                  key={`${String(opt.value)}-${idx}`}
                  type="button"
                  role="option"
                  aria-selected={isSelected}
                  className={`animated-select-option ${isSelected ? 'selected' : ''} ${
                    isHighlighted ? 'highlighted' : ''
                  }`.trim()}
                  onMouseEnter={() => setActiveIndex(idx)}
                  onClick={() => selectOption(opt)}
                >
                  <span className="animated-select-option-label">{opt.label}</span>
                  {isSelected && (
                    <span className="animated-select-check" aria-hidden="true">
                      ✓
                    </span>
                  )}
                </button>
              );
            })
          )}
        </div>
      )}
    </div>
  );
}

const MONTH_SHORT = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
const MONTH_LONG = [
  'January', 'February', 'March', 'April', 'May', 'June',
  'July', 'August', 'September', 'October', 'November', 'December',
];

function parseYearMonth(value) {
  const m = String(value || '').match(/^(\d{4})-(\d{2})$/);
  if (m) {
    const year = Number(m[1]);
    const monthIdx = Math.min(11, Math.max(0, Number(m[2]) - 1));
    return { year, monthIdx };
  }
  const now = new Date();
  return { year: now.getFullYear(), monthIdx: now.getMonth() };
}

/**
 * Custom animated Month & Year picker replacing browser-inconsistent <input type="month">.
 */
export function MonthYearPicker({ value, onChange }) {
  const { year: selectedYear, monthIdx: selectedMonthIdx } = parseYearMonth(value);
  const [open, setOpen] = useState(false);
  const [viewYear, setViewYear] = useState(selectedYear);
  const [pickingYear, setPickingYear] = useState(false);
  const rootRef = useRef(null);

  useEffect(() => {
    setViewYear(selectedYear);
  }, [selectedYear]);

  useEffect(() => {
    if (!open) return undefined;
    const handleOutside = e => {
      if (rootRef.current && !rootRef.current.contains(e.target)) {
        setOpen(false);
        setPickingYear(false);
      }
    };
    const handleEscape = e => {
      if (e.key === 'Escape') {
        setOpen(false);
        setPickingYear(false);
      }
    };
    document.addEventListener('mousedown', handleOutside);
    document.addEventListener('keydown', handleEscape);
    return () => {
      document.removeEventListener('mousedown', handleOutside);
      document.removeEventListener('keydown', handleEscape);
    };
  }, [open]);

  function toggleOpen() {
    if (!open) {
      setViewYear(selectedYear);
      setPickingYear(false);
    }
    setOpen(prev => !prev);
  }

  function pickMonth(idx) {
    onChange(`${viewYear}-${String(idx + 1).padStart(2, '0')}`);
    setOpen(false);
    setPickingYear(false);
  }

  function jumpToToday() {
    const now = new Date();
    const y = now.getFullYear();
    const m = String(now.getMonth() + 1).padStart(2, '0');
    setViewYear(y);
    onChange(`${y}-${m}`);
    setOpen(false);
    setPickingYear(false);
  }

  const startYear = viewYear - (viewYear % 12);
  const yearChoices = Array.from({ length: 12 }, (_, i) => startYear + i);

  return (
    <div ref={rootRef} className={`animated-select month-picker ${open ? 'open' : ''}`}>
      <button
        type="button"
        className="animated-select-trigger"
        onClick={toggleOpen}
        aria-haspopup="dialog"
        aria-expanded={open}
      >
        <span className="month-picker-trigger-label">
          <svg width="16" height="16" viewBox="0 0 16 16" fill="none" aria-hidden="true">
            <rect x="2" y="3" width="12" height="11" rx="2" stroke="currentColor" strokeWidth="1.5" />
            <path d="M5 1.5V4M11 1.5V4M2 6.5H14" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" />
          </svg>
          <span>{MONTH_LONG[selectedMonthIdx]} {selectedYear}</span>
        </span>
        <svg
          className="animated-select-arrow"
          width="16"
          height="16"
          viewBox="0 0 16 16"
          fill="none"
          aria-hidden="true"
        >
          <path
            d="M4 6L8 10L12 6"
            stroke="currentColor"
            strokeWidth="1.8"
            strokeLinecap="round"
            strokeLinejoin="round"
          />
        </svg>
      </button>

      {open && (
        <div className="animated-select-menu month-picker-menu" role="dialog" aria-label="Choose month and year">
          <div className="month-picker-header">
            <button
              type="button"
              className="month-picker-nav"
              aria-label={pickingYear ? 'Previous years' : 'Previous year'}
              onClick={() => setViewYear(y => (pickingYear ? y - 12 : y - 1))}
            >
              ‹
            </button>
            <button
              type="button"
              className="month-picker-year-btn"
              onClick={() => setPickingYear(v => !v)}
            >
              {pickingYear ? `${yearChoices[0]} – ${yearChoices[11]}` : `${viewYear} ▾`}
            </button>
            <button
              type="button"
              className="month-picker-nav"
              aria-label={pickingYear ? 'Next years' : 'Next year'}
              onClick={() => setViewYear(y => (pickingYear ? y + 12 : y + 1))}
            >
              ›
            </button>
          </div>

          {pickingYear ? (
            <div className="month-picker-grid">
              {yearChoices.map(y => (
                <button
                  key={y}
                  type="button"
                  className={`month-picker-cell ${y === selectedYear ? 'active' : ''}`}
                  onClick={() => {
                    setViewYear(y);
                    setPickingYear(false);
                  }}
                >
                  {y}
                </button>
              ))}
            </div>
          ) : (
            <div className="month-picker-grid">
              {MONTH_SHORT.map((label, idx) => {
                const isActive = viewYear === selectedYear && idx === selectedMonthIdx;
                return (
                  <button
                    key={label}
                    type="button"
                    className={`month-picker-cell ${isActive ? 'active' : ''}`}
                    onClick={() => pickMonth(idx)}
                  >
                    {label}
                  </button>
                );
              })}
            </div>
          )}

          <button type="button" className="month-picker-today" onClick={jumpToToday}>
            This Month
          </button>
        </div>
      )}
    </div>
  );
}

export function Variance({ value }) {
  const v = Number(value || 0);
  return (
    <span className={Math.abs(v) > 3 ? 'variance alert' : 'variance'}>
      {v > 0 ? '+' : ''}
      {number(v)}%
    </span>
  );
}

export function TableState({ loading, error, count, emptyText = 'Nothing to show here yet.' }) {
  if (error) {
    return <div className="empty error-text">Could not load data: {error}</div>;
  }
  if (loading && !count) {
    return <div className="empty">Loading…</div>;
  }
  if (!count) {
    return <div className="empty">{emptyText}</div>;
  }
  return null;
}

export function OrdersTable({
  orders,
  customers,
  products,
  admin,
  canEdit,
  loading,
  error,
  onEdit,
  onApprove,
  onReject,
  onInvoice,
}) {
  const customer = id => customers.find(c => c.id === id)?.name || `Customer #${id}`;
  const product = id => products.find(p => p.id === id)?.name || `Product #${id}`;

  return (
    <div className="table-wrap">
      <table>
        <thead>
          <tr>
            <th>Order</th>
            <th>Customer</th>
            <th>Item</th>
            <th>Taken By</th>
            <th className="right">Packets</th>
            <th>Stage</th>
            <th>Need More</th>
            <th>Bill No.</th>
            {(admin || canEdit) && <th>Next Step</th>}
          </tr>
        </thead>
        <tbody>
          {orders.map(o => (
            <tr key={o.id}>
              <td className="strong">#{o.id}</td>
              <td>{o.customer_name || customer(o.customer_id)}</td>
              <td>{o.product_name || product(o.product_id)}</td>
              <td>{o.salesman_name || `#${o.salesman_id}`}</td>
              <td className="right numeric">{number(o.quantity)}</td>
              <td>
                <span
                  className={
                    o.status === 'dispatched'
                      ? 'status good'
                      : o.status.includes('shortage') || o.status === 'rejected'
                      ? 'status warn'
                      : 'status'
                  }
                >
                  {STATUS_LABELS[o.status] || o.status.replaceAll('_', ' ')}
                </span>
              </td>
              <td>{o.shortage || 0}</td>
              <td className="nowrap">{o.invoice_no || '—'}</td>
              {(admin || canEdit) && (
                <td className="actions">
                  <div className="actions-list">
                    {canEdit && ['submitted', 'stock_shortage'].includes(o.status) && onEdit && (
                      <button className="mini" onClick={() => onEdit(o)}>
                        Edit
                      </button>
                    )}
                    {admin && ['submitted', 'stock_shortage'].includes(o.status) && onApprove && (
                      <>
                        <button className="mini" onClick={() => onApprove(o.id)}>
                          Approve
                        </button>
                        {onReject && (
                          <button className="mini" onClick={() => onReject(o.id)}>
                            Decline
                          </button>
                        )}
                      </>
                    )}
                    {admin && o.status === 'approved' && onInvoice && (
                      <button className="mini" onClick={() => onInvoice(o.id)}>
                        Create Bill
                      </button>
                    )}
                  </div>
                </td>
              )}
            </tr>
          ))}
        </tbody>
      </table>
      <TableState loading={loading} error={error} count={orders.length} emptyText="No orders yet." />
    </div>
  );
}
