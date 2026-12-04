-- ============================================================================
-- Unified Order-to-Audit System — Supabase PostgreSQL Schema
-- Paste and run this script once in the Supabase Dashboard -> SQL Editor.
-- Note: On first backend startup, app/seed.py will automatically seed the
-- benchmark users, products, BOMs, customers, suppliers, and opening stock
-- if the users table is empty.
-- ============================================================================

CREATE TABLE IF NOT EXISTS users (
  id SERIAL PRIMARY KEY,
  username VARCHAR(80) UNIQUE NOT NULL,
  password_hash VARCHAR(255) NOT NULL,
  full_name VARCHAR(120) NOT NULL DEFAULT '',
  role VARCHAR(20) NOT NULL
);

CREATE TABLE IF NOT EXISTS customers (
  id SERIAL PRIMARY KEY,
  name VARCHAR(160) NOT NULL,
  customer_type VARCHAR(40) NOT NULL DEFAULT 'Retailer',
  state VARCHAR(80) NOT NULL,
  gstin VARCHAR(20),
  address VARCHAR(255),
  phone VARCHAR(30)
);

CREATE TABLE IF NOT EXISTS items (
  id SERIAL PRIMARY KEY,
  sku VARCHAR(40) UNIQUE,
  name VARCHAR(160) UNIQUE NOT NULL,
  category VARCHAR(30) NOT NULL,
  unit VARCHAR(20) NOT NULL,
  avg_rate NUMERIC(16,4) NOT NULL DEFAULT 0.0000,
  packets_per_carton INTEGER NOT NULL DEFAULT 20
);

CREATE TABLE IF NOT EXISTS products (
  id SERIAL PRIMARY KEY,
  sku VARCHAR(40) UNIQUE,
  name VARCHAR(160) NOT NULL,
  pack_size VARCHAR(40) NOT NULL DEFAULT '200g',
  packets_per_carton INTEGER NOT NULL DEFAULT 20,
  price NUMERIC(12,2) NOT NULL,
  gst NUMERIC(5,2) NOT NULL DEFAULT 5.00,
  hsn VARCHAR(20) DEFAULT '1905',
  finished_item_id INTEGER UNIQUE NOT NULL REFERENCES items(id)
);

CREATE TABLE IF NOT EXISTS movements (
  id SERIAL PRIMARY KEY,
  item_id INTEGER NOT NULL REFERENCES items(id),
  delta NUMERIC(14,3) NOT NULL,
  source VARCHAR(100) NOT NULL,
  created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
  reference_type VARCHAR(50),
  reference_id INTEGER,
  notes VARCHAR(255),
  created_by INTEGER REFERENCES users(id)
);

CREATE TABLE IF NOT EXISTS suppliers (
  supplier_id SERIAL PRIMARY KEY,
  supplier_name VARCHAR(160) NOT NULL,
  state VARCHAR(80) NOT NULL,
  gstin VARCHAR(20),
  phone VARCHAR(30)
);

CREATE TABLE IF NOT EXISTS gst_rates (
  gst_rate_id SERIAL PRIMARY KEY,
  description VARCHAR(160) NOT NULL,
  rate_percent NUMERIC(5,2) NOT NULL,
  effective_from DATE NOT NULL
);

CREATE TABLE IF NOT EXISTS bom_headers (
  bom_id SERIAL PRIMARY KEY,
  product_id INTEGER NOT NULL REFERENCES products(id),
  product_name VARCHAR(160) NOT NULL,
  batch_size_packets INTEGER NOT NULL DEFAULT 1,
  expected_output_packets INTEGER NOT NULL,
  created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS bom_lines (
  bom_line_id SERIAL PRIMARY KEY,
  bom_id INTEGER NOT NULL REFERENCES bom_headers(bom_id),
  item_id INTEGER NOT NULL REFERENCES items(id),
  item_name VARCHAR(160) NOT NULL,
  quantity_per_batch NUMERIC(14,3) NOT NULL,
  unit VARCHAR(20) NOT NULL,
  CONSTRAINT uq_bom_line_item UNIQUE (bom_id, item_id)
);

CREATE TABLE IF NOT EXISTS purchases (
  purchase_id SERIAL PRIMARY KEY,
  supplier_id INTEGER NOT NULL REFERENCES suppliers(supplier_id),
  purchase_date DATE NOT NULL,
  reference_no VARCHAR(80) UNIQUE NOT NULL,
  item_id INTEGER NOT NULL REFERENCES items(id),
  quantity NUMERIC(14,3) NOT NULL,
  unit VARCHAR(20) NOT NULL,
  unit_rate NUMERIC(14,4) NOT NULL,
  line_total NUMERIC(14,2) NOT NULL,
  created_by INTEGER REFERENCES users(id),
  created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS runs (
  id SERIAL PRIMARY KEY,
  bom_id INTEGER REFERENCES bom_headers(bom_id),
  product_id INTEGER NOT NULL REFERENCES products(id),
  expected INTEGER NOT NULL,
  actual INTEGER NOT NULL,
  damaged_pouches INTEGER NOT NULL DEFAULT 0,
  cartons_used INTEGER NOT NULL DEFAULT 0,
  yield_variance NUMERIC(8,3) NOT NULL DEFAULT 0.000,
  oil_variance NUMERIC(8,3) NOT NULL DEFAULT 0.000,
  material_cost NUMERIC(14,2) NOT NULL DEFAULT 0.00,
  labour NUMERIC(12,2) NOT NULL DEFAULT 0.00,
  utilities NUMERIC(12,2) NOT NULL DEFAULT 0.00,
  total_cost NUMERIC(14,2) NOT NULL DEFAULT 0.00,
  cost_per_packet NUMERIC(12,2) NOT NULL DEFAULT 0.00,
  run_date DATE NOT NULL,
  created_by INTEGER REFERENCES users(id),
  created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS production_consumption (
  consumption_id SERIAL PRIMARY KEY,
  run_id INTEGER NOT NULL REFERENCES runs(id),
  item_id INTEGER NOT NULL REFERENCES items(id),
  planned_qty NUMERIC(14,3) NOT NULL,
  actual_qty NUMERIC(14,3) NOT NULL,
  unit VARCHAR(20) NOT NULL,
  unit_rate NUMERIC(16,4) NOT NULL DEFAULT 0.0000,
  material_cost NUMERIC(14,2) NOT NULL DEFAULT 0.00,
  variance_qty NUMERIC(14,3) NOT NULL,
  variance_percent NUMERIC(8,3) NOT NULL
);

CREATE TABLE IF NOT EXISTS costs (
  id SERIAL PRIMARY KEY,
  run_id INTEGER NOT NULL REFERENCES runs(id),
  labour NUMERIC(12,2) NOT NULL DEFAULT 0.00,
  utilities NUMERIC(12,2) NOT NULL DEFAULT 0.00
);

CREATE TABLE IF NOT EXISTS orders (
  id SERIAL PRIMARY KEY,
  customer_id INTEGER NOT NULL REFERENCES customers(id),
  salesman_id INTEGER NOT NULL REFERENCES users(id),
  product_id INTEGER NOT NULL REFERENCES products(id),
  qty INTEGER NOT NULL,
  status VARCHAR(30) NOT NULL DEFAULT 'submitted',
  shortage INTEGER NOT NULL DEFAULT 0,
  notes TEXT,
  created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
  updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS invoices (
  id SERIAL PRIMARY KEY,
  order_id INTEGER UNIQUE NOT NULL REFERENCES orders(id),
  invoice_no VARCHAR(40) UNIQUE NOT NULL,
  invoice_date DATE NOT NULL,
  taxable NUMERIC(12,2) NOT NULL,
  cgst NUMERIC(12,2) NOT NULL DEFAULT 0.00,
  sgst NUMERIC(12,2) NOT NULL DEFAULT 0.00,
  igst NUMERIC(12,2) NOT NULL DEFAULT 0.00,
  total NUMERIC(12,2) NOT NULL,
  paid NUMERIC(12,2) NOT NULL DEFAULT 0.00,
  dispatched BOOLEAN NOT NULL DEFAULT FALSE,
  status VARCHAR(20) NOT NULL DEFAULT 'posted',
  seller_gstin VARCHAR(20) NOT NULL DEFAULT '',
  created_by INTEGER REFERENCES users(id),
  created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS credit_notes (
  id SERIAL PRIMARY KEY,
  invoice_id INTEGER NOT NULL REFERENCES invoices(id),
  credit_no VARCHAR(40) UNIQUE NOT NULL,
  credit_date DATE NOT NULL,
  amount NUMERIC(12,2) NOT NULL,
  reason VARCHAR(255) NOT NULL,
  created_by INTEGER REFERENCES users(id),
  created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS dispatches (
  dispatch_id SERIAL PRIMARY KEY,
  invoice_id INTEGER UNIQUE NOT NULL REFERENCES invoices(id),
  dispatch_date DATE NOT NULL,
  product_id INTEGER NOT NULL REFERENCES products(id),
  quantity_dispatched INTEGER NOT NULL,
  status VARCHAR(30) NOT NULL DEFAULT 'dispatched',
  created_by INTEGER REFERENCES users(id),
  created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS payments (
  id SERIAL PRIMARY KEY,
  customer_id INTEGER NOT NULL REFERENCES customers(id),
  invoice_id INTEGER NOT NULL REFERENCES invoices(id),
  amount NUMERIC(12,2) NOT NULL,
  method VARCHAR(30) NOT NULL DEFAULT 'Bank',
  payment_date DATE NOT NULL,
  received_by INTEGER REFERENCES users(id),
  notes VARCHAR(255)
);

CREATE TABLE IF NOT EXISTS audit_log (
  audit_id SERIAL PRIMARY KEY,
  entity_type VARCHAR(80) NOT NULL,
  entity_id INTEGER NOT NULL,
  action VARCHAR(80) NOT NULL,
  performed_by_user_id INTEGER REFERENCES users(id),
  event_time TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
  details TEXT
);

-- Helpful indexes for ledger, orders, invoices, and audit queries
CREATE INDEX IF NOT EXISTS idx_movements_item_id ON movements(item_id);
CREATE INDEX IF NOT EXISTS idx_orders_salesman_id ON orders(salesman_id);
CREATE INDEX IF NOT EXISTS idx_orders_status ON orders(status);
CREATE INDEX IF NOT EXISTS idx_invoices_date ON invoices(invoice_date);
CREATE INDEX IF NOT EXISTS idx_payments_invoice_id ON payments(invoice_id);
CREATE INDEX IF NOT EXISTS idx_audit_log_entity ON audit_log(entity_type, entity_id);
