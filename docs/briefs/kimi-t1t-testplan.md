# Brief: acceptance and failover test plan (Kimi t1t)

Read 00-COMMON.md in this folder first and obey it.

Write the test plan we run BEFORE and AFTER cutover of chat.int.example.internal from ollama-1 to the new HA pair (owui-a, owui-b behind a keepalived VIP, data on owui-db).

Include, each with exact command/steps and pass criteria:
1. Baseline capture on today's system (read-only, run before cutover): Open WebUI version, counts of users/chats/models/tool servers/functions/knowledge/files, list of model IDs visible to admin and to a non-admin, list of tool server names + reachable status. Use the admin API where possible (GET /api/v1/... endpoints) — find the right v0.13.4 endpoints.
2. Same capture after migration; diff must be empty except documented items.
3. Sign-in: Keycloak OIDC on chat.int and chat.example.com, LDAP fallback, break-glass local admin.
4. Chat: real generation on a model from each Ollama backend (ollama-1, .220, .221, Luna) with streaming; a tool call through each MCP tool server on ollama-1; RAG question against an existing knowledge base after reindex; file upload then retrieval from the OTHER instance.
5. Failover: during a streaming answer stop open-webui on the active node; then stop keepalived/nginx on the VIP holder; then power-off one VM. Record what the user sees and how long. Users must stay signed in.
6. Cross-instance: start a chat on owui-a, continue on owui-b (force via /etc/hosts), websocket events arrive.
7. Rollback drill: steps to point DNS + tunnel back to .202.44 and confirm.
Put it in a form a person can tick through.

Deliverable: C:\Users\labadmin\Scripts\owui-ha\out\kimi-testplan.md
