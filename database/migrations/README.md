# Migrations

This project keeps the schema in `database/schema.sql` (Postgres/Supabase) and lets SQLAlchemy
create tables for the SQLite demo. That is deliberate for teaching: one readable file.

## How to evolve the schema safely

1. Add the column/table to `backend/app/models/entities.py` **and** to `database/schema.sql`.
2. Write a forward-only migration file here, e.g. `0002_add_ticket_priority.sql`:
   ```sql
   alter table tickets add column if not exists priority text not null default 'normal';
   ```
3. Apply it in Supabase (SQL editor) or with `psql "$DATABASE_URL" -f database/migrations/0002_*.sql`.
4. Deploy the backend **after** the migration (expand/contract pattern: add first, remove later).

## PRODUCTION EXTENSION

* Use **Alembic** (`alembic init migrations`, `alembic revision --autogenerate`) or the Supabase CLI
  (`supabase db diff`, `supabase db push`) so migrations are versioned and repeatable in CI/CD.
* Never run destructive migrations automatically from a deployment pipeline; see
  `docs/15-cloud-deployment.md` (database migration safety) and the rollback notes.
