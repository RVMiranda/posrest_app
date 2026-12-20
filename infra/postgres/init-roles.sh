#!/bin/sh

# Keep shell options and exit status local when the entrypoint sources this file.
(
set -eu

: "${POSTGRES_MIGRATOR_USER:?Define POSTGRES_MIGRATOR_USER}"
: "${POSTGRES_MIGRATOR_PASSWORD:?Define POSTGRES_MIGRATOR_PASSWORD}"
: "${POSTGRES_APP_USER:?Define POSTGRES_APP_USER}"
: "${POSTGRES_APP_PASSWORD:?Define POSTGRES_APP_PASSWORD}"

psql -v ON_ERROR_STOP=1 \
  --username "$POSTGRES_USER" \
  --dbname "$POSTGRES_DB" \
  -v db_name="$POSTGRES_DB" \
  -v bootstrap_user="$POSTGRES_USER" \
  -v migrator_user="$POSTGRES_MIGRATOR_USER" \
  -v migrator_pass="$POSTGRES_MIGRATOR_PASSWORD" \
  -v app_user="$POSTGRES_APP_USER" \
  -v app_pass="$POSTGRES_APP_PASSWORD" <<'EOSQL'
BEGIN;

SELECT format('CREATE ROLE %I LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE PASSWORD %L', :'migrator_user', :'migrator_pass')
WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = :'migrator_user')\gexec

SELECT format('ALTER ROLE %I LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE PASSWORD %L', :'migrator_user', :'migrator_pass')\gexec

SELECT format('CREATE ROLE %I LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE PASSWORD %L', :'app_user', :'app_pass')
WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = :'app_user')\gexec

SELECT format('ALTER ROLE %I LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE PASSWORD %L', :'app_user', :'app_pass')\gexec

SELECT 'CREATE ROLE posrest_inventory_writer NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS'
WHERE NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'posrest_inventory_writer')\gexec
GRANT posrest_inventory_writer TO :"migrator_user";
GRANT USAGE, CREATE ON SCHEMA public TO posrest_inventory_writer;

REVOKE CREATE ON SCHEMA public FROM PUBLIC;

GRANT CONNECT ON DATABASE :"db_name" TO :"migrator_user";
GRANT USAGE, CREATE ON SCHEMA public TO :"migrator_user";
GRANT ALL PRIVILEGES ON ALL TABLES IN SCHEMA public TO :"migrator_user";
GRANT ALL PRIVILEGES ON ALL SEQUENCES IN SCHEMA public TO :"migrator_user";

GRANT CONNECT ON DATABASE :"db_name" TO :"app_user";
REVOKE CREATE ON SCHEMA public FROM :"app_user";
GRANT USAGE ON SCHEMA public TO :"app_user";
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO :"app_user";
SELECT format('REVOKE UPDATE, DELETE, TRUNCATE ON TABLE public.audit_auditevent FROM %I', :'app_user')
WHERE to_regclass('public.audit_auditevent') IS NOT NULL\gexec
SELECT format('REVOKE INSERT, UPDATE, DELETE, TRUNCATE ON TABLE public.%I FROM %I', protected.name, :'app_user')
FROM (VALUES ('inventory_inventorybalance'), ('inventory_inventorymovement'), ('inventory_inventorywastereview')) AS protected(name)
WHERE to_regclass('public.' || protected.name) IS NOT NULL\gexec
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO :"app_user";

ALTER DEFAULT PRIVILEGES FOR ROLE :"migrator_user" IN SCHEMA public
  GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO :"app_user";
ALTER DEFAULT PRIVILEGES FOR ROLE :"migrator_user" IN SCHEMA public
  GRANT USAGE, SELECT ON SEQUENCES TO :"app_user";

ALTER DEFAULT PRIVILEGES FOR ROLE :"bootstrap_user" IN SCHEMA public
  GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO :"app_user";
ALTER DEFAULT PRIVILEGES FOR ROLE :"bootstrap_user" IN SCHEMA public
  GRANT USAGE, SELECT ON SEQUENCES TO :"app_user";

COMMIT;
EOSQL

echo "Least-privilege PostgreSQL roles synchronized."
)
