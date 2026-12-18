# dangon.com

Personal tech blog and portfolio built with **FastAPI**, **SQLAlchemy (async)**, **PostgreSQL**, **Jinja2**, **AWS S3**, and **Resend**.

Live site: **[dangon.com](https://dangon.com)**

---

## Features

- **Editorial Publishing (`/posts/new`)**
  - Dedicated admin article editor with rich-text formatting (bold, italic, underline, H2/H3 headings, blockquotes, code blocks, and links)
  - Live article preview, automatic reading-time estimation, tag management, and `localStorage` draft autosave
  - Drag-and-drop cover image upload with Pillow resizing/optimization and AWS S3 storage
  - Strict server-side HTML sanitization (`src/html_sanitizer.py`) to prevent XSS while preserving safe editorial markup
- **Authentication & Account Security**
  - Password hashing with **Argon2** (`pwdlib`) and **JWT** authentication (`PyJWT`)
  - Pending account registration verified via **6-digit code** or **confirmation link** (both hashed at rest with expiration and attempt limits)
  - Password recovery flow with single-use hashed reset tokens (`Referrer-Policy: no-referrer`)
  - Account management for updating profile info, changing password, and uploading/removing profile avatars
  - Sliding-window rate limiting (`src/rate_limit.py`) on verification/reset emails, profile picture uploads, and comments
- **Posts & Community Comments**
  - Paginated article feed with dynamic "Load more" fetching
  - Comment system on article pages for verified signed-in users, with admin moderation controls
- **Cloud Media & Transactional Email**
  - Profile and post images processed via **Pillow** (EXIF transpose, cropping, JPEG optimization) and stored in **AWS S3** (`boto3`)
  - Email delivery powered by **Resend** in production, with automatic **SMTP** fallback (`aiosmtplib`) for local development
- **Automated Testing & CI/CD**
  - Full async test suite (`pytest` + `httpx` + `moto` for S3 mocking + PostgreSQL savepoint isolation)
  - GitHub Actions workflow that runs tests on every push/PR and deploys `main` to an **AWS EC2** instance with Alembic migrations, `systemd` restart, and `/health` verification
  - OpenAPI/Swagger docs (`/docs`, `/redoc`, `/openapi.json`) automatically disabled in production

---

## Tech Stack

| Layer | Technologies |
| --- | --- |
| **Backend** | Python 3.12+, FastAPI, Uvicorn, Pydantic v2, pydantic-settings |
| **Database** | PostgreSQL 16, SQLAlchemy 2.0 (async / `asyncpg`), Alembic |
| **Auth & Security** | PyJWT (HS256), pwdlib (Argon2), custom HTML sanitizer, sliding-window rate limiter |
| **Frontend** | Jinja2 templates, Bootstrap 5, Vanilla ES Modules JavaScript, custom CSS |
| **Storage & Media** | AWS S3 (`boto3`), Pillow |
| **Email** | Resend API (production), `aiosmtplib` (development SMTP fallback) |
| **Testing & CI/CD** | pytest, anyio, httpx, moto, GitHub Actions, AWS EC2 (`systemd`) |
| **Package Manager** | `uv` |

---

## Project Structure

```text
dangon.com/
├── .github/workflows/
│   └── deploy.yml              # CI (pytest) and EC2 SSH deployment pipeline
├── alembic/                    # Database migrations
├── src/
│   ├── main.py                 # FastAPI app, routers, static/templates, error handlers, /health
│   ├── config.py               # Environment settings via pydantic-settings
│   ├── database.py             # Async SQLAlchemy engine and session factory
│   ├── auth.py                 # Password hashing, JWT tokens, auth dependencies
│   ├── html_sanitizer.py       # Allowlist HTML sanitizer for rich-text post content
│   ├── rate_limit.py           # In-memory sliding-window rate limiter
│   ├── models/                 # SQLAlchemy ORM models (User, Post, Comment, tokens)
│   ├── schemas/                # Pydantic request/response schemas
│   ├── routers/                # API routers (users, posts, comments) and HTML page routes
│   ├── templates/              # Jinja2 HTML pages and email templates
│   └── static/                 # CSS stylesheets, ES module JS, and static assets
├── test/                       # Async automated test suite (53 tests)
├── email_utils.py              # Resend & SMTP transactional email helpers
├── image_utils.py              # Pillow image processing & AWS S3 upload/delete helpers
└── pyproject.toml              # Project metadata and dependencies
```

---

## Getting Started

### Prerequisites

- **Python 3.12+**
- **[uv](https://docs.astral.sh/uv/)**
- **PostgreSQL 16** (local or Docker)
- **AWS S3** bucket (or S3-compatible service such as MinIO / LocalStack)

### 1. Clone and install dependencies

```bash
git clone git@github.com:danfgomes/dangon.com.git
cd dangon.com
uv sync
```

### 2. Configure environment variables

Create a `.env` file in the project root based on the settings in `src/config.py`:

```env
# App & Security
ENVIRONMENT=development
SECRET_KEY=replace-with-a-strong-random-secret
FRONTEND_URL=http://localhost:8000

# Database (PostgreSQL async)
DATABASE_URL=postgresql+asyncpg://app_user:app_password@localhost:5432/dangon_db

# AWS S3 (required for image uploads)
S3_BUCKET_NAME=your-s3-bucket
S3_REGION=us-east-2
S3_ACCESS_KEY_ID=your-access-key
S3_SECRET_ACCESS_KEY=your-secret-key
# Optional custom endpoint (e.g. MinIO/LocalStack)
# S3_ENDPOINT_URL=http://localhost:9000

# Email (set RESEND_API_KEY in production, or use SMTP in development)
# RESEND_API_KEY=re_xxxxxxxxx
MAIL_SERVER=sandbox.smtp.mailtrap.io
MAIL_PORT=587
MAIL_USERNAME=your-smtp-user
MAIL_PASSWORD=your-smtp-password
MAIL_USE_TLS=true
MAIL_FROM=noreply@dangon.com
MAIL_FROM_NAME=Dangon.com
```

### 3. Run database migrations

```bash
uv run alembic upgrade head
```

### 4. Start the development server

```bash
uv run fastapi dev src/main.py
```

The app will be available at `http://localhost:8000` (with interactive API docs at `http://localhost:8000/docs` when `ENVIRONMENT=development`).

---

## Running Tests

The test suite uses PostgreSQL on port `5433` (matching CI), mocks AWS S3 with `moto`, and mocks outgoing emails.

Start a temporary PostgreSQL container for tests:

```bash
docker run --name dangon-test-db -d \
  -e POSTGRES_USER=app_user \
  -e POSTGRES_PASSWORD=app_password \
  -e POSTGRES_DB=app_db_testing \
  -p 5433:5432 \
  postgres:16
```

Run the test suite:

```bash
uv run pytest
```

---

## Main Routes

### Web Pages
- `GET /` — Home page (bio, latest articles, projects)
- `GET /posts` — Full paginated article archive
- `GET /posts/new` — Dedicated editorial post creation page (admin)
- `GET /posts/{post_id}` — Article detail page & comments
- `GET /create-account`, `/verify-email`, `/forgot-password`, `/reset-password` — Auth flows
- `GET /account`, `/account/password` — Profile & security settings

### API Endpoints
- `POST /api/users/create`, `/verify-email`, `/resend-verification`, `/token`, `/login`
- `POST /api/users/forgot-password`, `/reset-password`
- `GET /api/users/me`, `PATCH /api/users/me/password`, `DELETE /api/users/me`
- `PATCH /api/users/{user_id}`, `PATCH/DELETE /api/users/{user_id}/picture`
- `GET/POST /api/posts/`, `GET/PATCH/DELETE /api/posts/{post_id}`
- `GET/POST /api/posts/{post_id}/comments`, `DELETE /api/posts/{post_id}/comments/{comment_id}`
- `GET /health` — Service & database health check

---

## Deployment

Pushing to `main` triggers `.github/workflows/deploy.yml`:
1. Runs `uv run pytest` against a PostgreSQL 16 service container.
2. Connects to the AWS EC2 server via SSH, pulls `origin/main`, syncs dependencies (`uv sync --frozen --no-dev`), runs `alembic upgrade head`, restarts the `dangon` `systemd` service, and checks `GET /health`.

Required GitHub Actions secrets: `EC2_HOST`, `EC2_USER`, `EC2_SSH_KEY`.

---

## Author

**Daniel Gomes**
- GitHub: [@danfgomes](https://github.com/danfgomes)
- LinkedIn: [danielfergo](https://www.linkedin.com/in/danielfergo/)
