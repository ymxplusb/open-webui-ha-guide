"""
title: CORTEX Tool Rules
author: CORTEX
version: 1.0.1
required_open_webui_version: 0.13.0
description: Global tool-usage rules (from the retired 'lira' preset, OP #492). When a chat has CORTEX tool servers attached (Jarvis, CORTEX, Graylog, OpenProject, Grafana, GitLab, SonarQube), the matching rules are appended to the system message. No tools attached, or a frontier model, means nothing is added.
license: AGPL-3.0
"""
# Runs AFTER the CORTEX Frontier Guardrail (priority 0 there, 10 here): the
# guardrail strips tool_ids from frontier requests first, so a frontier model
# never gets these rules; the frontier check below is a second, independent stop.
from typing import Optional

from pydantic import BaseModel, Field

MARKER = "TOOL RULES (CORTEX):"

GENERAL = """- Evidence first: before you state the condition of a system, flow, host, topic, pipeline or project, call the tool that reads it. Before saying data is unavailable, check your tool list (including any deferred tools via search_tools) and call the tools. Prefer one aggregate call over many searches.
- State where each value came from (which tool) and how current it is. A cached, old or missing-timestamp reading is "last known", never "current". Unreadable means UNKNOWN, not "down" or "healthy". Never present a value that no tool returned in this chat as fact.
- Say what was and was not checked.
- A tool listed only inside <available_tools> is NOT loaded and cannot be called directly or written out as text/XML. First call search_tools with its exact name, then call_tool with tool_name set to that name and params as a JSON string (use "{}" when it takes no arguments). Never print a tool call as text; always make a real tool call."""

RULES = {
    "graylog": """- Graylog (tools named graylog_..._<tool>): counts, totals or top-N use aggregate_messages. "metrics" and "groupings" must be JSON ARRAYS, for example "metrics":[{"function":"count"},{"function":"card","field":"src_ip"}] and "groupings":[{"field":"src_ip_geo_country","limit":300}]. A second grouping gives the top values within each group.
- Graylog search_messages returns rows only, never a total. Never report its page size as a count. To get columns, pass "fields" as an array, for example ["src_ip","dst_ip"].
- Graylog scope by stream id: call list_streams first. Prefer filters that exclude empty fields (_exists_:<field>). Time is range_seconds back from now; state the actual window the tool returns.
- UniFi firewall blocks: stream "Unifi Steam"; the block marker is message:"Block All Traffic"; the country is src_ip_geo_country (ISO code).""",
    "openproject": """- OpenProject create_work_package: "data" MUST be a JSON object, NEVER a JSON-encoded string (send {"data":{"subject":"...","description":{"format":"markdown","raw":"..."},"_links":{"project":{"href":"/api/v3/projects/7"},"type":{"href":"/api/v3/types/1"}}}}, NEVER {"data":"{...}"}). Put every field inside "data" in OpenProject APIv3 shape; project and type go under "_links" as hrefs and description is an object. Never send "project":7, "project":{"id":7}, "typeId" or "type":{"id":1}. Get the project id from search_projects (parameter is "name", never "query") and the type id from list_types (1 = Task). Optional links use the same form: "status":{"href":"/api/v3/statuses/<id>"} (list_statuses), "assignee":{"href":"/api/v3/users/<id>"} (search_users). update_work_package needs "id" and "data" (also a JSON object, never a string) with the current "lockVersion". Report the new work package id and subject. If the error says fields are "not writable" or "may not be accessed", the signed-in account has no rights in that project: say so and stop; do not retry other shapes.""",
    "jarvis": """- "Ask LIRA" and pasted Jarvis telemetry (messages such as "Jarvis Ask LIRA:" or "JARVIS FLOW ACTION" with state, rate, queue or a pre-computed signal analysis) are a starting point, not evidence. Before you answer, read the same flow or connection again with the Jarvis tools (by connection ID or path) and say whether the live values confirm or differ from the pasted ones. The pasted snapshot is "pasted, reading time unknown" unless it shows a time; give the tool's reading time for the live values. If the Jarvis tools are unavailable or fail, say the answer rests only on the pasted snapshot.""",
}
KNOWN = ("jarvis", "cortex", "graylog", "openproject", "grafana", "gitlab", "sonarqube")


def _servers(tool_ids) -> set:
    out = set()
    for tid in tool_ids or []:
        if isinstance(tid, str) and tid.startswith("server:mcp:"):
            sid = tid[len("server:mcp:"):]
            base = sid[:-len("_james")] if sid.endswith("_james") else sid
            if base in KNOWN:
                out.add(base)
    return out


class Filter:
    class Valves(BaseModel):
        priority: int = Field(default=10, description="Filter order; lower runs first. Keep above the CORTEX Frontier Guardrail (0).")
        frontier_model_prefixes: str = Field(
            default="openai.,anthropic.,gemini.,nvidia.,xai.",
            description="Model-id prefixes that mark a FRONTIER model (no rules added). A preset is frontier when its base model is.")
        enabled: bool = Field(default=True, description="Master switch.")

    def __init__(self):
        self.valves = self.Valves()

    def _frontier(self, body: dict, model: Optional[dict]) -> bool:
        p = tuple(x.strip().lower() for x in self.valves.frontier_model_prefixes.split(",") if x.strip())
        ids = [body.get("model")]
        if isinstance(model, dict):
            ids += [model.get("id"), (model.get("info") or {}).get("base_model_id")]
        return any(isinstance(i, str) and i.lower().startswith(p) for i in ids if i)

    def rules_for(self, servers: set) -> str:
        parts = [MARKER, GENERAL] + [RULES[s] for s in ("graylog", "openproject", "jarvis") if s in servers]
        return "\n".join(parts)

    async def inlet(self, body: dict, __model__: Optional[dict] = None,
                    __metadata__: Optional[dict] = None) -> dict:
        if not self.valves.enabled or self._frontier(body, __model__):
            return body
        servers = _servers(body.get("tool_ids")) or _servers((__metadata__ or {}).get("tool_ids"))
        if not servers:
            return body
        messages = body.get("messages")
        if not isinstance(messages, list):
            return body
        text = self.rules_for(servers)
        if messages and isinstance(messages[0], dict) and messages[0].get("role") == "system":
            c = messages[0].get("content")
            if isinstance(c, str):
                if MARKER not in c:
                    messages[0]["content"] = (c + "\n\n" + text) if c else text
            elif isinstance(c, list):
                if not any(isinstance(x, dict) and MARKER in str(x.get("text", "")) for x in c):
                    c.append({"type": "text", "text": text})
        else:
            messages.insert(0, {"role": "system", "content": text})
        return body
