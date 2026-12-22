-- Run once as a PostgreSQL administrator. No password is embedded here.
DO $$ BEGIN
 IF NOT EXISTS(SELECT 1 FROM pg_roles WHERE rolname='omnibook_owner') THEN CREATE ROLE omnibook_owner NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS; END IF;
 IF NOT EXISTS(SELECT 1 FROM pg_roles WHERE rolname='omnibook_app') THEN CREATE ROLE omnibook_app NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS; END IF;
 IF EXISTS(SELECT 1 FROM pg_roles WHERE rolname IN ('omnibook_owner','omnibook_app') AND (rolsuper OR rolbypassrls OR rolcreaterole OR rolcreatedb OR rolreplication OR rolcanlogin)) THEN RAISE EXCEPTION 'Unsafe pre-existing application role'; END IF;
 IF pg_has_role('omnibook_app','omnibook_owner','MEMBER') THEN RAISE EXCEPTION 'Runtime group must not be a member of the schema-owner group'; END IF;
 EXECUTE format('GRANT CREATE ON DATABASE %I TO omnibook_owner',current_database());
END $$;
REVOKE CREATE ON SCHEMA public FROM PUBLIC;
-- DBA creates separate LOGIN roles with SCRAM passwords outside source control,
-- grants omnibook_owner only to migration login and omnibook_app to runtime login.
