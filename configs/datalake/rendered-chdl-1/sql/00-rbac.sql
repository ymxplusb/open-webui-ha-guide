-- Apply as lake_bootstrap after rendering and validating XML. Service users are created
-- separately with Vault-sourced passwords and CIDR restrictions; never paste passwords here.
CREATE ROLE IF NOT EXISTS admin, analyst, readonly, mcp_ro, ingest_nifi, grafana_ro;
CREATE ROLE IF NOT EXISTS Admins, Analysts, ReadOnly;
GRANT admin TO Admins;
GRANT analyst TO Analysts;
GRANT readonly TO ReadOnly;
GRANT ALL ON siem.* TO admin;
GRANT ALL ON net.* TO admin;
GRANT ALL ON metrics.* TO admin;
GRANT SELECT ON siem.* TO analyst, readonly, mcp_ro, grafana_ro;
GRANT SELECT ON net.* TO analyst, readonly, mcp_ro, grafana_ro;
GRANT SELECT ON metrics.* TO analyst, readonly, mcp_ro, grafana_ro;
GRANT INSERT ON siem.* TO ingest_nifi;
GRANT INSERT ON net.* TO ingest_nifi;
GRANT INSERT ON metrics.* TO ingest_nifi;
-- Scope this example to a dedicated home-only role; do not accidentally grant an
-- unrestricted role alongside it. Verify row policy behavior using a test account.
CREATE ROLE IF NOT EXISTS home_analyst;
GRANT SELECT ON net.flows TO home_analyst;
CREATE ROW POLICY IF NOT EXISTS home_flows ON net.flows FOR SELECT USING site = 'home' TO home_analyst;
CREATE SETTINGS PROFILE IF NOT EXISTS mcp_limits SETTINGS max_execution_time = 15, max_memory_usage = 1073741824, max_result_rows = 10000, readonly = 1 TO mcp_ro;
CREATE SETTINGS PROFILE IF NOT EXISTS grafana_limits SETTINGS max_execution_time = 30, max_memory_usage = 2147483648, readonly = 1 TO grafana_ro;
CREATE QUOTA IF NOT EXISTS mcp_hour KEYED BY user_name FOR INTERVAL 1 HOUR MAX queries = 600, result_rows = 1000000 TO mcp_ro;
CREATE QUOTA IF NOT EXISTS grafana_hour KEYED BY user_name FOR INTERVAL 1 HOUR MAX queries = 3600 TO grafana_ro;

-- OP #1065 chdl-1 addition (seat t1y): admins may read system tables (query_log, parts) for operations.
GRANT SELECT ON system.* TO admin;
