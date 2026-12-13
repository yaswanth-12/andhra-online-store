# CLAUDE.md

Instructions for Claude Code in this repository.

## Project stack

- **Backend:** Python 3, Django 5.2 (server-rendered templates), Gunicorn on Linux, Waitress on Windows
- **Database:** PostgreSQL 16 via psycopg 3 (Django ORM; no raw SQL today)
- **Frontend:** Django templates, vanilla JavaScript (`static/js/`), plain CSS. No JS framework, no Node build
- **Payments:** Razorpay (orders, signature verification, webhooks) in `orders/payments.py`
- **Other libraries:** WhiteNoise, Pillow (image uploads), ReportLab (PDFs), requests (outbound HTTP), python-dotenv
- **Deployment:** Docker + Docker Compose with Caddy (automatic HTTPS) in `docker-compose.yml`, `Dockerfile`, `deploy/`

## Security rules (mandatory)

Follow the secure coding rules in `.claude/rules/` whenever you write, review, or modify code
in this repository. They are copied verbatim from
[TikiTribe/claude-secure-coding-rules](https://github.com/TikiTribe/claude-secure-coding-rules)
(MIT licence, see `.claude/rules/LICENSE` and `.claude/rules/NOTICE.txt`).

Claude Code loads these files automatically from `.claude/rules/`; they are not `@`-imported
here on purpose, so the path-scoped ones only enter context when relevant files are touched.

| Rule file | Loads | Covers |
| --- | --- | --- |
| `.claude/rules/_core/owasp-2025.md` | Every session | OWASP Top 10 2025: access control, misconfiguration, supply chain, crypto, injection, insecure design, authentication, integrity, logging, error handling |
| `.claude/rules/languages/python/CLAUDE.md` | `**/*.py` | Deserialization, subprocess/command injection, path traversal, crypto, secrets, Python SQL |
| `.claude/rules/backend/django/CLAUDE.md` | `**/*.py`, templates | Production settings, CSRF, ORM vs raw SQL, template auto-escaping, auth, object-level permissions, file uploads, sessions |
| `.claude/rules/languages/sql/CLAUDE.md` | `**/*.py`, `**/*.sql` | Parameterized queries, dynamic identifiers, least privilege, sensitive data, PostgreSQL configuration |
| `.claude/rules/languages/javascript/CLAUDE.md` | `**/*.js`, templates | eval, prototype pollution, DOM XSS / safe HTML insertion, URL validation, dependencies, headers, CORS |
| `.claude/rules/containers/_core/container-security.md` | Docker / Compose / `deploy/` files | Base images, non-root, secrets in images, read-only FS, capabilities, networks, limits, health checks, supply chain |
| `.claude/rules/containers/docker/CLAUDE.md` | Docker / Compose / `deploy/` files | Dockerfile and Compose specifics: multi-stage builds, pinning, BuildKit secrets, runtime hardening |

How to apply them:

- Rules marked `strict` are hard requirements: do not write code that violates them, and flag
  existing violations you touch. `warning` rules need a clear reason to deviate. `advisory`
  rules are best practice to mention when relevant.
- Some examples in the rules use other libraries (FastAPI, Express, Node.js). Apply the principle
  with this project's stack (Django, the ORM, Django forms, Django's auth and CSRF), not the
  example library.
- When reviewing code, check it against these rules as well as for correctness.
- Do not weaken or delete the rule files to make code pass. If a rule truly does not fit, say so
  and explain why instead.

Project-specific reminders that build on the rules:

- Never commit secrets. Settings come from environment variables (`.env`, see `.env.example`).
- Payment code must verify Razorpay signatures server-side and must never trust amounts or
  payment status sent by the browser.
- Every staff/back-office view must enforce permissions on the server (see `backoffice/access.py`
  and `core/roles.py`), including object-level checks.
