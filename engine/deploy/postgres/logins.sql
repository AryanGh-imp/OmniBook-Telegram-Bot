-- Runs once in the new database as the database administrator.
-- Runtime and migration passwords are supplied as external secret files.
DO $$
DECLARE
 runtime_password text := btrim(pg_read_file('/run/secrets/runtime_password'));
 migration_password text := btrim(pg_read_file('/run/secrets/migration_password'));
BEGIN
 IF length(runtime_password) < 24 OR length(migration_password) < 24 THEN
  RAISE EXCEPTION 'Database passwords must contain at least 24 characters';
 END IF;
 EXECUTE format('CREATE ROLE omnibook_runtime_login LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS PASSWORD %L', runtime_password);
 EXECUTE format('CREATE ROLE omnibook_migration_login LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS PASSWORD %L', migration_password);
 GRANT omnibook_app TO omnibook_runtime_login;
 GRANT omnibook_owner TO omnibook_migration_login;
END $$;
REVOKE CONNECT ON DATABASE omnibook FROM PUBLIC;
GRANT CONNECT ON DATABASE omnibook TO omnibook_app, omnibook_owner;
