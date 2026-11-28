-- Security Control (C9): Dedicated least-privileged application user role
-- Explicitly NOSUPERUSER, NOBYPASSRLS so that Row Level Security (RLS) is strictly enforced.
-- Reads APP_USER_PASSWORD from the container environment (no hardcoded password).
\getenv app_user_pw APP_USER_PASSWORD
SELECT set_config('app.init_app_user_pw', :'app_user_pw', false);

DO
$do$
DECLARE
   v_pw text := current_setting('app.init_app_user_pw', true);
BEGIN
   IF v_pw IS NULL OR length(trim(v_pw)) = 0 THEN
      RAISE EXCEPTION 'APP_USER_PASSWORD environment variable must be set';
   END IF;
   IF NOT EXISTS (
      SELECT FROM pg_catalog.pg_roles WHERE rolname = 'app_user'
   ) THEN
      EXECUTE format(
         'CREATE ROLE app_user WITH LOGIN PASSWORD %L NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS',
         v_pw
      );
   END IF;
END
$do$;

GRANT CONNECT ON DATABASE hospitality_agent_cloud TO app_user;
GRANT USAGE ON SCHEMA public TO app_user;
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO app_user;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO app_user;
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO app_user;
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT USAGE, SELECT ON SEQUENCES TO app_user;
