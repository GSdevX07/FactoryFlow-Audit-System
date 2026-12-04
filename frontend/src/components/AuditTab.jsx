import React, { useState } from 'react';
import { AnimatedSelect, Field } from './Shared.jsx';

export function AuditTab({ audit }) {
  const [entityFilter, setEntityFilter] = useState('');
  const entities = [...new Set(audit.map(a => a.entity_type))];
  const filtered = entityFilter ? audit.filter(a => a.entity_type === entityFilter) : audit;
  const filterOptions = [
    { value: '', label: 'All activities' },
    ...entities.map(en => ({ value: en, label: en.replaceAll('_', ' ') })),
  ];

  return (
    <>
      <div className="section-heading">
        <div>
          <span className="eyebrow">COMPLETE RECORD</span>
          <h2>Activity Log (Who Did What &amp; When)</h2>
          <p className="muted">
            Every order, bill, dispatch, purchase, batch, and payment is permanently recorded for audit review.
          </p>
        </div>
        <div style={{ width: 'min(280px, 100%)', minWidth: 220 }}>
          <Field label="Show Only">
            <AnimatedSelect
              value={entityFilter}
              options={filterOptions}
              onChange={val => setEntityFilter(String(val))}
            />
          </Field>
        </div>
      </div>

      <div className="table-wrap">
        <table>
          <thead>
            <tr>
              <th>Time</th>
              <th>Item / Record</th>
              <th>What Happened</th>
              <th>Done By</th>
              <th>Summary</th>
            </tr>
          </thead>
          <tbody>
            {filtered.map(x => (
              <tr key={x.audit_id}>
                <td className="muted nowrap">{x.event_time?.replace('T', ' ').slice(0, 19)}</td>
                <td className="strong nowrap">
                  {x.entity_type.replaceAll('_', ' ')} #{x.entity_id}
                </td>
                <td><span className="tag">{x.action.replaceAll('_', ' ')}</span></td>
                <td>
                  {x.performed_by_username
                    ? `${x.performed_by_username} (${x.performed_by_role})`
                    : x.performed_by_user_id ?? '—'}
                </td>
                <td>{x.details}</td>
              </tr>
            ))}
          </tbody>
        </table>
        {!filtered.length && <div className="empty">No activity recorded yet.</div>}
      </div>
    </>
  );
}
