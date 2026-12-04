# Unified Order-to-Audit System (`order-to-audit-unified`)

Combined from **Repository 1 (Jay)** and **Repository 2 (Pranav)** into one unified Python/FastAPI + React/Vite application backed by **Supabase PostgreSQL** (or local SQLite for quick offline testing).

## Architecture & Module Sources
- **Backend API & ORM (`backend/app/`)**: FastAPI + SQLAlchemy 2.0 + Pydantic + DB-backed RBAC & JWT Bearer auth, organized into modular routers (`auth_routes.py`, `masters.py`, `purchases.py`, `production.py`, `orders.py`, `payments.py`, `reports.py`).
- **Financial, GST & Costing Engine (`backend/app/finance.py`)**: Integer-paise / exact `Decimal` GST split (CGST+SGST vs IGST), weighted-average raw-material costing, Financial-Year invoice/credit-note numbering (`INV-2026-27-0001`), and exact unit conversions (`kg`/`g`, `litre`/`ml`, `piece`/`packet`/`carton`).
- **GST Invoice PDF (`backend/app/pdf_generator.py`)**: ReportLab A4 Tax Invoice PDF using configurable seller GSTIN/address (`SELLER_NAME`, `SELLER_ADDRESS`, `SELLER_STATE`, `SELLER_GSTIN`).
- **Stock Ledger & Transactional Audit (`backend/app/ledger.py`)**: Single `movements` ledger deriving all balances, with atomic `AuditLog` entries committed inside the same transaction.
- **Frontend (`frontend/src/`)**: React + Vite FactoryFlow SPA covering all 5 roles, Owner Dashboard, Order Editing/Rejection, Separate Dispatch, Credit Note Cancellation, Dynamic BOM Production, Purchases, Customer-wise Ageing, Masters CRUD, Audit Trail, and Monthly CSV/Excel Reports.

---

## Local Setup with Supabase PostgreSQL

### 1. Create the Database Schema in Supabase
1. Open your Supabase project dashboard → **SQL Editor**.
2. Copy and run the contents of [`database/supabase_schema.sql`](database/supabase_schema.sql).
3. Go to **Project Settings → Database → Connection string → URI** and copy your PostgreSQL URI (for example, the Session Pooler or Direct URI):
   ```text
   postgresql://postgres.<project-ref>:<your-db-password>@aws-0-<region>.pooler.supabase.com:5432/postgres
   ```

### 2. Configure & Run the Backend (FastAPI)
```powershell
cd backend
copy .env.example .env
```
Edit `backend/.env` and set your Supabase `DATABASE_URL` (and a strong `JWT_SECRET` generated via `python -c "import secrets; print(secrets.token_urlsafe(48))"`):
```env
APP_ENV=development
DATABASE_URL=postgresql://postgres.<project-ref>:<your-db-password>@aws-0-<region>.pooler.supabase.com:5432/postgres?sslmode=require
JWT_SECRET=<your-strong-secret>
CORS_ORIGINS=http://localhost:5173,http://127.0.0.1:5173
```
Install dependencies and start the API server:
```powershell
pip install -r requirements.txt
uvicorn app.main:app --reload --port 8000
```
On first startup, the backend automatically verifies tables and seeds the benchmark users, products, BOMs, customers, suppliers, and opening stock if `users` is empty.

### 3. Configure & Run the Frontend (React + Vite)
In a second terminal:
```powershell
cd frontend
copy .env.example .env
npm install
npm run dev
```
Open `http://localhost:5173`.

---

## Demo Accounts (Password: `Demo@123`)
| Username | Role | Permissions |
|---|---|---|
| `sales_a`, `sales_b` | `salesman` | Create/edit own orders, view own orders & basic customer/product info |
| `admin` | `admin` | Masters CRUD, verify/edit/approve/reject orders, GST invoice, credit notes, separate dispatch, purchases, payments |
| `production` | `production` | BOM production runs, actual consumption & overheads, raw material purchases, operational stock/production CSVs |
| `auditor` | `auditor` | Accountant/Auditor read-only: audit trail, receivables ageing, monthly reports, CSV/Excel/PDF downloads |
| `owner` | `owner` | Executive Owner Dashboard (margins, variances, ageing, reports, audit trail); read-only on operational transactions |

## Automated Verification
```powershell
.\run_final_checks.ps1
```
