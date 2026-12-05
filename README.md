# BizSuite — SaaS for any small business

BizSuite is a **multi-tenant software-as-a-service platform** that any kind of business can sign up to: a shop, clinic, salon, consultancy, training institute or contractor. Each business gets its own private **workspace** for customers, products and services, invoices and payments, appointments, and its team. Subscription plans control how much each workspace can use.

![Dashboard](docs/dashboard.png)

## Features

| Area | What it does |
|---|---|
| 🏢 **Multi-tenant workspaces** | Every business's data is fully isolated. One user can belong to several workspaces (e.g. branches) and switch between them. |
| 🔐 **Accounts & roles** | Sign-up, sign-in with JWT, and PBKDF2 password hashing. Roles are **owner**, **admin** and **member**, and the last owner can never be removed. |
| 👥 **Customers (CRM)** | Contacts with company, phone, address and notes, plus search. |
| 📦 **Catalog** | Products and services with prices and SKUs. Optional stock tracking is deducted by invoices and restored when an invoice is voided. |
| 🧾 **Invoices** | Numbered per business (e.g. `INV-00042`), with line items, tax, draft → sent → overdue → paid status, partial payments, voiding, and a printable invoice page you can save as PDF. |
| 📅 **Appointments** | Bookings per customer and staff member. Clashes for the same staff member are blocked. Mark appointments done, cancelled or no-show. |
| 📊 **Dashboard** | Revenue this month, outstanding and overdue amounts, customer growth, a revenue chart, and upcoming appointments. |
| 💳 **Plans & limits** | Free, Pro and Business plans with limits on members, customers and invoices per month. Going over a limit returns `402` with an upgrade message. |
| 📝 **Activity log** | Who did what in each workspace. |
| 🌐 **Web app + REST API** | A responsive dashboard (no build step), plus a documented API at `/docs`. |

Any currency works (PKR, USD, AED, GBP…), and each business sets its own tax rate and invoice prefix.

## Quick start

```bash
git clone https://github.com/Sullah11011/bizsuite.git
cd bizsuite
python -m venv .venv && source .venv/bin/activate     # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env                                   # set BIZSUITE_SECRET_KEY
python -m bizsuite
```

Open **http://127.0.0.1:8000**, click **Create account**, and your first business workspace is created.
- Interactive API docs: **http://127.0.0.1:8000/docs**
- With Docker: `docker compose up -d --build`

## Configuration

| Variable | Default | Meaning |
|---|---|---|
| `BIZSUITE_SECRET_KEY` | random per start | Signs login tokens. **Set a long random value in production.** |
| `BIZSUITE_DATABASE_URL` | `sqlite:///./data/bizsuite.db` | Any SQLAlchemy URL, e.g. `postgresql+psycopg://user:pass@host/db` (install the driver). |
| `BIZSUITE_TOKEN_TTL_MINUTES` | `1440` | How long a sign-in lasts. |
| `BIZSUITE_ALLOW_SIGNUP` | `true` | Set to `false` to close public sign-ups. |

## API overview

Every business endpoint lives under `/api/orgs/{org_id}/…` and requires `Authorization: Bearer <token>`. Requests for a workspace you don't belong to return `404`. This is the tenant boundary, and it's covered by tests.

```
POST /api/auth/signup                    create account + first workspace
POST /api/auth/login                     → access_token
GET  /api/orgs                           my workspaces
POST /api/orgs                           new workspace
GET|PATCH /api/orgs/{id}                 settings (currency, tax, invoice prefix…)
GET|POST|PATCH|DELETE /api/orgs/{id}/members[/{user_id}]
GET|POST /api/orgs/{id}/plan             plan, limits, usage / change plan
GET  /api/orgs/{id}/activity
GET|POST|PUT|DELETE /api/orgs/{id}/customers[/{cid}]?q=
GET|POST|PUT|DELETE /api/orgs/{id}/items[/{iid}]
GET|POST /api/orgs/{id}/invoices[?status=overdue]
POST /api/orgs/{id}/invoices/{inv}/send | /payments | /void
GET  /api/orgs/{id}/invoices/{inv}/print
GET|POST|PUT /api/orgs/{id}/appointments  ·  POST …/{aid}/status
GET  /api/orgs/{id}/dashboard
```

## Project layout

```
bizsuite/
├── main.py          app factory: routers, static files, DB setup
├── config.py        settings from environment / .env
├── db.py, models.py SQLAlchemy 2.0 models (organization_id on every business record)
├── security.py      PBKDF2 password hashing, JWT tokens
├── deps.py          auth + tenant resolution + role checks
├── plans.py         subscription plans and limit enforcement
├── schemas.py       request/response validation (Pydantic v2)
├── routers/         auth, orgs, customers, items, invoices, appointments, dashboard
└── static/          the web dashboard (HTML/CSS/vanilla JS)
tests/               API tests: auth, tenant isolation, roles, invoices, stock, plans, appointments
```

## Before running it as a paid service

The core platform is complete. These integrations are left as clearly marked hooks:
- **Payments:** connect Stripe or another provider (or a local gateway such as JazzCash or Easypaisa) in `POST /plan` (`routers/orgs.py`), so plan changes go through checkout.
- **Email:** send invoices and invites from `POST /invoices/{id}/send`.
- **Database:** use PostgreSQL and run migrations (e.g. Alembic) instead of `create_all`.
- **Deployment:** put it behind HTTPS with a reverse proxy, and set `BIZSUITE_SECRET_KEY`.

## Tests

```bash
pip install -r requirements-dev.txt
pytest
```

![Invoices](docs/invoices.png)

## License

MIT © Saad Ullah
