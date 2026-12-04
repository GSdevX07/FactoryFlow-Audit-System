import React, { useCallback, useEffect, useMemo, useState } from 'react';
import { createRoot } from 'react-dom/client';
import axios from 'axios';
import './style.css';
import { OverviewTab } from './components/OverviewTab.jsx';
import { OrdersTab } from './components/OrdersTab.jsx';
import { InventoryTab } from './components/InventoryTab.jsx';
import { ProductionTab } from './components/ProductionTab.jsx';
import { PurchasesTab } from './components/PurchasesTab.jsx';
import { AccountsTab } from './components/AccountsTab.jsx';
import { MastersTab } from './components/MastersTab.jsx';
import { AuditTab } from './components/AuditTab.jsx';
import { ReportsTab } from './components/ReportsTab.jsx';

const API = import.meta.env.VITE_API_URL || 'http://127.0.0.1:8000';

function extractError(error) {
  const detail = error?.response?.data?.detail;
  if (typeof detail === 'string') return detail;
  if (detail?.message) return detail.message;
  if (Array.isArray(detail)) return detail.map(d => d.msg || JSON.stringify(d)).join('; ');
  return error?.message || 'Request failed';
}

function App() {
  const [token, setToken] = useState(() => localStorage.getItem('ota_token') || '');
  const [user, setUser] = useState(() => {
    try {
      return JSON.parse(localStorage.getItem('ota_user') || 'null');
    } catch {
      return null;
    }
  });
  const [tab, setTab] = useState('overview');
  const [notice, setNotice] = useState({ type: '', text: '' });
  const [busy, setBusy] = useState(false);
  const [loading, setLoading] = useState(false);
  const [loadErrors, setLoadErrors] = useState({});
  const [month, setMonth] = useState(() => new Date().toISOString().slice(0, 7));

  const [customers, setCustomers] = useState([]);
  const [suppliers, setSuppliers] = useState([]);
  const [products, setProducts] = useState([]);
  const [items, setItems] = useState([]);
  const [orders, setOrders] = useState([]);
  const [invoices, setInvoices] = useState([]);
  const [dispatches, setDispatches] = useState([]);
  const [stock, setStock] = useState([]);
  const [ledger, setLedger] = useState([]);
  const [boms, setBoms] = useState([]);
  const [runs, setRuns] = useState([]);
  const [purchases, setPurchases] = useState([]);
  const [receivables, setReceivables] = useState([]);
  const [customerAgeing, setCustomerAgeing] = useState([]);
  const [payments, setPayments] = useState([]);
  const [audit, setAudit] = useState([]);
  const [monthly, setMonthly] = useState(null);
  const [ownerData, setOwnerData] = useState(null);
  const [login, setLogin] = useState({ username: 'admin', password: '' });

  const clearSession = useCallback((message = '') => {
    localStorage.removeItem('ota_token');
    localStorage.removeItem('ota_user');
    setToken('');
    setUser(null);
    setTab('overview');
    setLoadErrors({});
    setCustomers([]);
    setSuppliers([]);
    setProducts([]);
    setItems([]);
    setOrders([]);
    setInvoices([]);
    setDispatches([]);
    setStock([]);
    setLedger([]);
    setBoms([]);
    setRuns([]);
    setPurchases([]);
    setReceivables([]);
    setCustomerAgeing([]);
    setPayments([]);
    setAudit([]);
    setMonthly(null);
    setOwnerData(null);
    if (message) {
      setNotice({ text: message, type: 'error' });
    }
  }, []);

  const api = useMemo(() => {
    const client = axios.create({
      baseURL: API,
      headers: token ? { Authorization: `Bearer ${token}` } : {},
    });
    client.interceptors.response.use(
      res => res,
      error => {
        if (error?.response?.status === 401 && token) {
          clearSession('Session expired or token invalid. Please sign in again.');
        }
        return Promise.reject(error);
      }
    );
    return client;
  }, [token, clearSession]);

  const notify = (text, type = 'success') => {
    const msg = typeof text === 'string' ? text : JSON.stringify(text);
    setNotice({ text: msg, type });
    window.setTimeout(() => setNotice({ text: '', type: '' }), 6000);
  };

  const refresh = useCallback(async () => {
    if (!token || !user) return;
    setLoading(true);
    const errors = {};
    const fetchKey = async (key, path, setter) => {
      try {
        const res = await api.get(path);
        setter(res.data);
      } catch (err) {
        if (err?.response?.status === 401) return;
        errors[key] = extractError(err);
      }
    };

    const role = user.role;
    const isAdmin = role === 'admin';
    const isSales = role === 'salesman';
    const isProd = role === 'production';
    const isFinanceOrExec = isAdmin || role === 'auditor' || role === 'accountant' || role === 'owner';

    const tasks = [fetchKey('products', '/api/products', setProducts)];

    if (isSales || isFinanceOrExec) {
      tasks.push(fetchKey('customers', '/api/customers', setCustomers));
      tasks.push(fetchKey('orders', '/api/orders', setOrders));
    }
    if (isProd || isFinanceOrExec) {
      tasks.push(fetchKey('suppliers', '/api/suppliers', setSuppliers));
      tasks.push(fetchKey('items', '/api/items', setItems));
      tasks.push(fetchKey('inventory', '/api/inventory', setStock));
      tasks.push(fetchKey('ledger', '/api/inventory/ledger', setLedger));
      tasks.push(fetchKey('boms', '/api/bom', setBoms));
      tasks.push(fetchKey('runs', '/api/production/history', setRuns));
      tasks.push(fetchKey('purchases', '/api/purchases', setPurchases));
    }
    if (isFinanceOrExec) {
      tasks.push(fetchKey('invoices', '/api/invoices', setInvoices));
      tasks.push(fetchKey('dispatches', '/api/dispatches', setDispatches));
      tasks.push(
        fetchKey('ageing', '/api/reports/receivables-ageing', data => {
          setReceivables(data.invoices || []);
          setCustomerAgeing(data.by_customer || []);
        })
      );
      tasks.push(fetchKey('payments', '/api/payments', setPayments));
      tasks.push(fetchKey('audit', '/api/audit-log', setAudit));
      tasks.push(fetchKey('monthly', `/api/reports/monthly?month=${month}`, setMonthly));
      tasks.push(fetchKey('owner', `/api/dashboard/owner?month=${month}`, setOwnerData));
    }

    await Promise.all(tasks);
    setLoadErrors(errors);
    setLoading(false);
  }, [api, token, user, month]);

  useEffect(() => {
    if (token && user) refresh();
  }, [token, user, refresh]);

  const request = async (promise, successText) => {
    setBusy(true);
    try {
      const response = await promise;
      if (successText) notify(successText);
      await refresh();
      return response.data;
    } catch (error) {
      if (error?.response?.status !== 401) {
        notify(extractError(error), 'error');
      }
      return null;
    } finally {
      setBusy(false);
    }
  };

  async function signIn(e) {
    e.preventDefault();
    setBusy(true);
    try {
      const { data } = await axios.post(`${API}/api/login`, login);
      localStorage.setItem('ota_token', data.access_token);
      localStorage.setItem('ota_user', JSON.stringify(data.user));
      setToken(data.access_token);
      setUser(data.user);
      setLoadErrors({});
      notify(`Signed in as ${data.user.role}`);
    } catch (error) {
      notify(extractError(error) || 'Login failed', 'error');
    } finally {
      setBusy(false);
    }
  }

  function signOut() {
    clearSession('');
  }

  async function post(path, body, message) {
    return request(api.post(path, body), message);
  }
  async function put(path, body, message) {
    return request(api.put(path, body), message);
  }
  async function action(path, message) {
    return request(api.post(path), message);
  }
  async function download(path, filename) {
    try {
      const r = await api.get(path, { responseType: 'blob' });
      const url = URL.createObjectURL(r.data);
      const a = document.createElement('a');
      a.href = url;
      a.download = filename;
      a.click();
      URL.revokeObjectURL(url);
      notify(`${filename} downloaded`);
    } catch (error) {
      if (error?.response?.status !== 401) {
        let msg = extractError(error);
        if (error?.response?.data instanceof Blob) {
          try {
            const text = await error.response.data.text();
            const parsed = JSON.parse(text);
            msg = parsed.detail || msg;
          } catch {
            // keep default msg
          }
        }
        notify(msg || 'Download failed', 'error');
      }
    }
  }

  if (!token || !user) {
    return (
      <div className="login-shell">
        <div className="login-art">
          <div className="brand-mark">FF</div>
          <span className="eyebrow light">FACTORY MANAGEMENT</span>
          <h1>
            From customer order
            <br />
            to final audit.
          </h1>
          <p>A simple, reliable workspace to track orders, kitchen batches, stock, tax bills, and payments in one place.</p>
          <div className="login-3d-card">
            <b>How your daily work flows</b>
            <span>1. Take customer order → 2. Make &amp; pack batches → 3. Create tax bill &amp; send goods → 4. Record payments → 5. Check monthly reports</span>
          </div>
          <div className="login-foot">NIT Trichy · Centre for Digital Infrastructure</div>
        </div>
        <form className="login-card" onSubmit={signIn}>
          <span className="eyebrow">WELCOME BACK</span>
          <h2>Sign in to FactoryFlow</h2>
          <p className="muted">Enter your details or tap a role below to try it out.</p>
          <label>
            Username
            <input
              autoComplete="username"
              value={login.username}
              onChange={e => setLogin(v => ({ ...v, username: e.target.value }))}
              required
            />
          </label>
          <label>
            Password
            <input
              type="password"
              autoComplete="current-password"
              value={login.password}
              onChange={e => setLogin(v => ({ ...v, password: e.target.value }))}
              required
            />
          </label>
          <button className="primary full" disabled={busy}>
            <span>{busy ? 'Signing in…' : 'Sign in'}</span>
            <span aria-hidden="true">→</span>
          </button>
          <div>
            <p className="hint" style={{ marginBottom: 8 }}>
              Quick-fill demo account (password: <code>Demo@123</code>):
            </p>
            <div className="demo-pills">
              {[
                ['admin', 'Admin'],
                ['sales_a', 'Sales A'],
                ['production', 'Production'],
                ['auditor', 'Auditor'],
                ['owner', 'Owner'],
              ].map(([uname, label]) => (
                <button
                  key={uname}
                  type="button"
                  className="demo-pill"
                  onClick={() => setLogin({ username: uname, password: 'Demo@123' })}
                >
                  {label}
                </button>
              ))}
            </div>
          </div>
          {notice.text && <p className="error-text">{notice.text}</p>}
        </form>
      </div>
    );
  }

  const isAdmin = user.role === 'admin';
  const isSales = user.role === 'salesman';
  const isProduction = user.role === 'production';
  const isAuditor = user.role === 'auditor' || user.role === 'accountant';
  const isOwner = user.role === 'owner';

  const tabs = [
    ['overview', isOwner ? 'Owner Summary' : 'Home', true],
    ['orders', 'Orders & Bills', isSales || isAdmin || isAuditor || isOwner],
    ['inventory', 'Stock Room', isAdmin || isProduction || isAuditor || isOwner],
    ['production', 'Make Batches', isAdmin || isProduction],
    ['purchases', 'Buy Materials', isAdmin || isProduction],
    ['accounts', 'Money to Collect', isAdmin || isAuditor || isOwner],
    ['masters', 'Catalog & Recipes', isAdmin || isOwner],
    ['audit', 'Activity Log', isAdmin || isAuditor || isOwner],
    ['reports', 'Monthly Reports', isAdmin || isProduction || isAuditor || isOwner],
  ].filter(x => x[2]);

  const errorEntries = Object.entries(loadErrors);

  return (
    <div className="app-shell">
      <aside className="sidebar">
        <div className="brand">
          <div className="brand-mark small">FF</div>
          <div>
            <b>FactoryFlow</b>
            <small>ORDER-TO-AUDIT</small>
          </div>
        </div>
        <div className="side-label">WORKSPACE</div>
        <nav>
          {tabs.map(([id, label]) => (
            <button
              key={id}
              className={tab === id ? 'nav-item active' : 'nav-item'}
              onClick={() => setTab(id)}
            >
              <span className="nav-dot" />
              {label}
            </button>
          ))}
        </nav>
        <div className="side-bottom">
          <div className="user-avatar">{user.username.slice(0, 1).toUpperCase()}</div>
          <div className="user-meta">
            <b>{user.full_name || user.username}</b>
            <small>{user.role}</small>
          </div>
          <button className="icon-button" title="Sign out" aria-label="Sign out" onClick={signOut}>
            ↗
          </button>
        </div>
      </aside>

      <main className="main-area">
        <header className="topbar">
          <div>
            <span className="eyebrow">YOUR WORKSPACE</span>
            <h1>{tabs.find(x => x[0] === tab)?.[1] || 'Home'}</h1>
          </div>
          <div className="top-actions">
            <span className="role-pill">{user.role}</span>
            <button className="secondary" onClick={refresh} disabled={busy || loading}>
              {loading ? 'Loading…' : '↻ Refresh'}
            </button>
          </div>
        </header>

        {notice.text && (
          <div className={`notice ${notice.type}`} role="status">
            <span>{notice.text}</span>
            <button aria-label="Dismiss notification" onClick={() => setNotice({ text: '', type: '' })}>×</button>
          </div>
        )}

        {errorEntries.length > 0 && (
          <div className="notice error">
            <span>
              <strong>Data load error:</strong>{' '}
              {errorEntries.map(([k, msg]) => `${k}: ${msg}`).join(' | ')}
            </span>
            <button className="mini" onClick={refresh}>Retry</button>
          </div>
        )}

        {tab === 'overview' && (
          <OverviewTab
            user={user}
            stock={stock}
            orders={orders}
            runs={runs}
            receivables={receivables}
            ownerData={ownerData}
            customers={customers}
            products={products}
            loading={loading}
            loadErrors={loadErrors}
            setTab={setTab}
          />
        )}
        {tab === 'orders' && (
          <OrdersTab
            user={user}
            customers={customers}
            products={products}
            orders={orders}
            invoices={invoices}
            dispatches={dispatches}
            busy={busy}
            loading={loading}
            ordersError={loadErrors.orders}
            post={post}
            put={put}
            action={action}
            download={download}
          />
        )}
        {tab === 'inventory' && (
          <InventoryTab
            stock={stock}
            ledger={ledger}
            loading={loading}
            stockError={loadErrors.inventory}
            ledgerError={loadErrors.ledger}
          />
        )}
        {tab === 'production' && (
          <ProductionTab boms={boms} runs={runs} busy={busy} post={post} />
        )}
        {tab === 'purchases' && (
          <PurchasesTab
            api={api}
            suppliers={suppliers}
            stock={stock}
            purchases={purchases}
            busy={busy}
            post={post}
          />
        )}
        {tab === 'accounts' && (
          <AccountsTab
            user={user}
            receivables={receivables}
            customerAgeing={customerAgeing}
            payments={payments}
            busy={busy}
            post={post}
          />
        )}
        {tab === 'masters' && (
          <MastersTab
            user={user}
            products={products}
            customers={customers}
            suppliers={suppliers}
            items={items}
            boms={boms}
            busy={busy}
            post={post}
          />
        )}
        {tab === 'audit' && <AuditTab audit={audit} />}
        {tab === 'reports' && (
          <ReportsTab
            user={user}
            month={month}
            setMonth={setMonth}
            monthly={monthly}
            download={download}
            loading={loading}
            error={loadErrors.monthly}
          />
        )}

        <footer className="footer">
          FactoryFlow · NIT Trichy Unified Order-to-Audit System
          <span>FastAPI + SQLAlchemy + React</span>
        </footer>
      </main>
    </div>
  );
}

createRoot(document.getElementById('root')).render(<App />);
