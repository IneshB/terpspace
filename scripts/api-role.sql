-- Optional: a database login for the live API that can read the schedule, change check-ins and
-- notification sign-ups, add to the usage totals, and nothing else. Run it as the database owner,
-- after the migrations. Replace the password first, and never commit the real one.
CREATE ROLE terpspace_api LOGIN PASSWORD 'REPLACE_WITH_A_LONG_RANDOM_PASSWORD';
GRANT USAGE ON SCHEMA public TO terpspace_api;
GRANT SELECT ON ALL TABLES IN SCHEMA public TO terpspace_api;
GRANT INSERT, UPDATE, DELETE ON check_ins, check_in_limits, push_subscriptions TO terpspace_api;
GRANT INSERT, UPDATE ON usage_counts TO terpspace_api;
-- Lets the API read tables that later migrations add.
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT SELECT ON TABLES TO terpspace_api;
