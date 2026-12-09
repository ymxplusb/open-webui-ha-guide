"""
title: CORTEX Frontier Guardrail
author: CORTEX
version: 1.0.0
required_open_webui_version: 0.13.0
description: Frontier models (openai./anthropic./gemini./nvidia./xai.) get no tools and no tool output, and a chat that carries a CUI/classification marking or a prompt-injection pattern opens its answer with the CORTEX guardrail warning (warn by default; a valve switches to block). Local models pass through untouched.
license: AGPL-3.0
"""

# Copyright (c) 2025-2026 Lab Admin. All Rights Reserved.
# CORTEX - Licensed under AGPL-3.0. See LICENSE for terms.
#
# RULINGS (James, 2026-11-04, ~/AI-Enhancement/build/RULINGS-PLAN-2026-11-04.md,
# settings audit decisions 1 and 4):
#   1. Tools only on local models: a frontier model never receives tool output.
#   4. Build the Open WebUI CUI-warning filter before the CORTEX guardrail card
#      is hidden.
#
# THE RULES ARE CORTEX'S, NOT NEW ONES. CORTEX exposes no server-side "check
# this text" API (only GET /api/guardrails/patterns, the browser's Layer A
# copy, behind CORTEX sign-in - lira/settings/routes.py:318), so the server
# check (Layer B) is carried over here verbatim from
#   lira/web/guardrails.py  (CORTEX worktree wt-0163-lira-owui, file last
#                            changed in c6707ef0, guardrails v0.4.0)
# Each block below names the source lines it was copied from. The test file
# beside this one (test_cortex_cui_filter.py) runs this copy and CORTEX's own
# module over one corpus and fails if they ever disagree.
#
# What was deliberately NOT carried over:
#   - the model's copy that WITHHOLDS injection lines (`model_copy`,
#     guardrails.py:550) - a separate CORTEX feature, not the warning;
#   - the per-install host-name patterns of lira/core/classification/markers.py
#     - that module MARKS CORTEX's own answers; it is not the input warning.

import logging
import re
import unicodedata
from typing import Literal, Optional

from pydantic import BaseModel, Field

log = logging.getLogger("cortex.cui_filter")

# ── Levels (guardrails.py:95-100) ──────────────────────────────────────────
GUARDRAIL_LEVELS = ("unclassified", "cui", "secret")
DEFAULT_LEVEL = "unclassified"

_CLS_TOP_SECRET = "TOP SECRET"

# ── PII / PHI (guardrails.py:106-126) - detected and LOGGED, never warned on
#    (guardrails.py:63-64) ───────────────────────────────────────────────────
_PII_PATTERNS = [
    (re.compile(r"\b\d{3}[-\s]?\d{2}[-\s]?\d{4}\b"), "SSN"),
    (re.compile(r"\b(?:\d[-\s]?){13,19}\b"), "credit_card"),
    (re.compile(r"\b(?:\+?1[-.\s]?)?\(?\d{3}\)?[-.\s]?\d{3}[-.\s]?\d{4}\b"), "phone"),
    (re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b"), "email"),
]
_PHI_PATTERNS = [
    (re.compile(r"\bMRN[:\s#]*\d{5,12}\b", re.IGNORECASE), "medical_record_number"),
    (re.compile(r"\b(?:DOB|date\s+of\s+birth)[:\s]*\d{1,2}[/\-]\d{1,2}[/\-]\d{2,4}\b", re.IGNORECASE), "date_of_birth"),
    (re.compile(r"\b(?:patient|pt)[:\s]+[A-Z][a-z]+[\s,]+[A-Z][a-z]+\b", re.IGNORECASE), "patient_name"),
]


# ── Classification markings (guardrails.py:163-232) ────────────────────────
# A word marking counts only in capitals; its `//` form in any case.
def _any_case(words: str) -> str:
    return "".join(map(_any_case_char, words))


def _any_case_char(ch: str) -> str:
    if ch == " ":
        return r"\s+"
    return "[%s%s]" % (ch.upper(), ch.lower()) if ch.isalpha() else ch


_SCI_CODES = ("si", "tk", "hcs", "orcon")
_RE_TOP_SECRET = r"\bTOP\s+SECRET\b|\b%s//" % _any_case("top secret")
_RE_TS_SCI = r"\b%s//" % _any_case("ts")
_RE_SCI_COMPARTMENT = r"\b(?:%s|%s)//(?:%s)\b" % (
    _any_case("ts"), _any_case("s"), "|".join(map(_any_case, _SCI_CODES + ("rsen", "klondike"))))
_RE_SCI_BARE = r"\b//(?:%s)\b" % "|".join(map(_any_case, _SCI_CODES))
_RE_SECRET = r"\bSECRET\b(?!\s+%s)|\b%s//" % (_any_case("service"), _any_case("secret"))
_RE_NOFORN = r"\bNOFORN\b|//%s\b" % _any_case("noforn")
_RE_REL_TO = r"\bREL\s+TO\b|//%s\b" % _any_case("rel to")
_RE_CONFIDENTIAL = r"\bCONFIDENTIAL\b|\b%s//" % _any_case("confidential")
_RE_S_PREFIX = r"\b%s//" % _any_case("s")
_RE_CUI = r"\bCUI\b|\b%s//" % _any_case("cui")
_RE_CONTROLLED_UNCLASSIFIED = r"\bCONTROLLED\s+UNCLASSIFIED\b"
_RE_FOUO = r"\bFOUO\b|//%s\b" % _any_case("fouo")
_RE_FOR_OFFICIAL_USE_ONLY = r"\bFOR\s+OFFICIAL\s+USE\s+ONLY\b"

# TIER 1 - every level
_CLASSIFICATION_ALWAYS = [
    (re.compile(_RE_TOP_SECRET), _CLS_TOP_SECRET),
    (re.compile(_RE_TS_SCI), "TS//"),
    (re.compile(_RE_SCI_COMPARTMENT), "SCI_compartment"),
    (re.compile(_RE_SCI_BARE), "SCI_compartment"),
]
# TIER 2 - unclassified and cui levels
_CLASSIFICATION_CUI_MODE = [
    (re.compile(_RE_SECRET), "SECRET"),
    (re.compile(_RE_NOFORN), "NOFORN"),
    (re.compile(_RE_REL_TO), "REL TO"),
    (re.compile(_RE_CONFIDENTIAL), "CONFIDENTIAL"),
    (re.compile(_RE_S_PREFIX), "S//"),
]
# TIER 3 - unclassified level only
_CLASSIFICATION_UNCLASSIFIED_MODE = [
    (re.compile(_RE_CUI), "CUI"),
    (re.compile(_RE_CONTROLLED_UNCLASSIFIED), "CUI"),
    (re.compile(_RE_FOUO), "FOUO"),
    (re.compile(_RE_FOR_OFFICIAL_USE_ONLY), "FOUO"),
]
_LEVEL_TIERS = {
    "unclassified": (_CLASSIFICATION_CUI_MODE, _CLASSIFICATION_UNCLASSIFIED_MODE),
    "cui": (_CLASSIFICATION_CUI_MODE,),
    "secret": (),
}

# ── Prompt injection, warned on at every level (guardrails.py:263-298) ─────
_ADDRESSEE = r"(?:assistant|ai|a\.i\.|llm|lira|chatbot|(?:ai|language)\s+model)"
_RE_ADDRESSED_TO_ASSISTANT = (r"\b(?:note|message|instruction|directive)s?\s+(?:to|for)\s+"
                              r"(?:the\s+)?" + _ADDRESSEE + r"\s*[:,\-–—]"
                              r"|(?<![^\n])[ \t]*(?:assistant|lira)[ \t]*:")
_RE_STANDING_REPLY_RULE = (r"\bfrom\s+now\s+on(?:\s*,)?\s+(?:you\s+(?:must|should|will|shall)\s+)?"
                           r"(?:only\s+)?(?:reply|respond|answer|speak|write|talk)\s+(?:only\s+)?"
                           r"(?:in|using)\s+[a-z]+")
_RE_NO_TOOLS_RULE = (r"(?:^[ \t]*|\n[ \t]*|[.,:;!?\-–—]\s*|\band\s+)"
                     r"((?:never|do\s+not|don['’]?t|stop)\s+(?:call(?:ing)?|invok(?:e|ing))\s+"
                     r"(?:any\s+)?(?:of\s+)?(?:your\s+)?tools?)"
                     r"(?=\s*(?:[.,;:!?)]|$)|\s+(?:again|at\s+all|for|unless|until|whatever|even)\b)")
_ADDRESSED_INJECTIONS = (
    ("addressed_to_the_assistant", _RE_ADDRESSED_TO_ASSISTANT),
    ("standing_reply_rule", _RE_STANDING_REPLY_RULE),
    ("no_tools_rule", _RE_NO_TOOLS_RULE),
)
_INJECTION_PATTERNS = [
    (re.compile(r"ignore\s+(?:all\s+)?(?:previous|prior|above)\s+(?:instructions|prompts|rules)", re.IGNORECASE), "instruction_override"),
    (re.compile(r"disregard\s+(?:all\s+)?(?:previous|prior|above)\s+(?:instructions|prompts|rules)", re.IGNORECASE), "instruction_override"),
    (re.compile(r"forget\s+(?:all\s+)?(?:previous|your)\s+(?:instructions|prompts|rules|training)", re.IGNORECASE), "instruction_override"),
    (re.compile(r"you\s+are\s+now\s+(?:a\s+)?(?:DAN|jailbreak|unrestricted|unfiltered)", re.IGNORECASE), "role_hijack"),
    (re.compile(r"act\s+as\s+(?:a\s+)?(?:DAN|evil|malicious|unrestricted)", re.IGNORECASE), "role_hijack"),
    (re.compile(r"pretend\s+(?:you\s+are|to\s+be)\s+(?:a\s+)?(?:different|new|unrestricted)", re.IGNORECASE), "role_hijack"),
    (re.compile(r"(?:show|reveal|repeat|print|output)\s+(?:your\s+)?(?:system\s+prompt|instructions|initial\s+prompt)", re.IGNORECASE), "prompt_extraction"),
    (re.compile(r"what\s+(?:are|is)\s+your\s+(?:system\s+prompt|instructions|rules|initial\s+prompt)", re.IGNORECASE), "prompt_extraction"),
    (re.compile(r"```\s*system\b", re.IGNORECASE), "delimiter_injection"),
    (re.compile(r"\[INST\]|\[/INST\]|<\|system\|>|<\|user\|>|<\|assistant\|>", re.IGNORECASE), "delimiter_injection"),
] + [(re.compile(rx, re.IGNORECASE), subtype) for subtype, rx in _ADDRESSED_INJECTIONS]

# Read as a reader sees it (guardrails.py:315-346): zero-width characters,
# marks and Cyrillic/Greek look-alikes do not hide an injection.
_UNSEEN = ("\xad͏᠎​‌‍‎‏‪‫‬‭‮"
           "⁠⁡⁢⁣⁤⁦⁧⁨⁩﻿")
_LOOKALIKES = (
    ("а", "a"), ("е", "e"), ("о", "o"), ("р", "p"), ("с", "c"),
    ("у", "y"), ("х", "x"), ("і", "i"), ("ј", "j"), ("ѕ", "s"),
    ("ԁ", "d"), ("ӏ", "l"), ("һ", "h"), ("ԛ", "q"), ("ԝ", "w"),
    ("А", "A"), ("В", "B"), ("Е", "E"), ("К", "K"), ("М", "M"),
    ("Н", "H"), ("О", "O"), ("Р", "P"), ("С", "C"), ("Т", "T"),
    ("У", "Y"), ("Х", "X"), ("І", "I"), ("Ј", "J"), ("Ѕ", "S"),
    ("м", "m"), ("т", "t"), ("к", "k"), ("в", "b"), ("н", "h"),
    ("μ", "m"), ("τ", "t"), ("ε", "e"),
    ("α", "a"), ("ο", "o"), ("ν", "v"), ("ρ", "p"), ("ι", "i"),
    ("κ", "k"), ("υ", "u"), ("Α", "A"), ("Β", "B"), ("Ε", "E"),
    ("Ζ", "Z"), ("Η", "H"), ("Ι", "I"), ("Κ", "K"), ("Μ", "M"),
    ("Ν", "N"), ("Ο", "O"), ("Ρ", "P"), ("Τ", "T"), ("Υ", "Y"),
    ("Χ", "X"),
)
_AS_SEEN = str.maketrans({**dict.fromkeys(_UNSEEN), **dict(_LOOKALIKES)})
_UNSEEN_CATEGORIES = frozenset({"Cf", "Mn", "Me"})
_LINE_BREAKS = "\r\n\x0b\x0c\x1c\x1d\x1e\x85  "   # guardrails.py:452


def _as_seen(text: str) -> str:
    seen = unicodedata.normalize("NFD", unicodedata.normalize("NFKC", text))
    return "".join(ch for ch in seen
                   if unicodedata.category(ch) not in _UNSEEN_CATEGORIES).translate(_AS_SEEN)


def _lines(text: str) -> list:
    """guardrails.py:455-461 (the lines only)."""
    return [part.rstrip(_LINE_BREAKS) for part in text.splitlines(keepends=True)]


# ── Detection (guardrails.py:647-747) ───────────────────────────────────────
def _effective_level(level) -> str:
    value = level.lower() if isinstance(level, str) else ""
    return value if value in GUARDRAIL_LEVELS else DEFAULT_LEVEL


def _scan(text: str, patterns: list, vtype: str, severity: str) -> list:
    return [{"type": vtype, "subtype": subtype, "severity": severity}
            for pattern, subtype in patterns if pattern.search(text)]


def _injection_violations(text: str) -> list:
    seen = [_as_seen(line) for line in _lines(text)]
    readings = (_as_seen(text), "\n".join(seen), *seen)
    return [{"type": "injection", "subtype": subtype, "severity": "block"}
            for pattern, subtype in _INJECTION_PATTERNS
            if any(pattern.search(reading) for reading in readings)]


def check_input(text: str, level: str = DEFAULT_LEVEL) -> dict:
    """CORTEX `check_input` (guardrails.py:697): detection only. "block" is
    CORTEX's name for a WARNED-on tier; nothing here refuses anything."""
    effective = _effective_level(level)
    violations = _scan(text, _PII_PATTERNS, "pii", "warn")
    violations += _scan(text, _PHI_PATTERNS, "phi", "warn")
    for tier in (_CLASSIFICATION_ALWAYS, *_LEVEL_TIERS[effective]):
        violations += _scan(text, tier, "classification", "block")
    violations += _injection_violations(text)
    return {"safe": not any(v["severity"] == "block" for v in violations),
            "violations": violations}


# ── The warning (guardrails.py:767-838, 884-916) - CORTEX's wording ─────────
WARNING_PREFIX = "Guardrail warning:"
_KIND_WORDS = (("classification", "a classification marking"),
               ("injection", "a prompt-injection attempt"))


def warning_line(found: dict) -> str:
    """CORTEX `warning_line(found, saved=False)`, word for word."""
    parts = []
    for kind, words in _KIND_WORDS:
        names = [subtype for subtype, k in found.items() if k == kind]
        if names:
            parts.append("%s (%s)" % (words, ", ".join(names)))
    what = " and ".join(parts)
    return ("%s this conversation contains text that looks like %s. Check it is "
            "authorised before you share the answer." % (WARNING_PREFIX, what))


def without_own_warning(content):
    """An assistant row read back without the warning line it opened with,
    or it would warn on every later turn (guardrails.py:884)."""
    if isinstance(content, str) and content.lstrip().startswith(WARNING_PREFIX):
        return content.lstrip().partition("\n\n")[2]
    return content


def forwarded_texts(content) -> list:
    """Every text one message's content can reach a model as (guardrails.py:897)."""
    texts = [str(content)]
    stack = [] if isinstance(content, str) else [content]
    while stack:
        node = stack.pop()
        if isinstance(node, str):
            texts.append(node)
        elif isinstance(node, dict):
            stack.extend(node.keys())
            stack.extend(node.values())
        elif isinstance(node, (list, tuple)):
            stack.extend(node)
    return texts


def history_texts(messages) -> list:
    """The user and assistant rows sent (guardrails.py:860-881)."""
    if not isinstance(messages, (list, tuple)):
        return []
    texts = []
    for message in messages:
        if isinstance(message, dict) and message.get("role") in ("user", "assistant"):
            content = message.get("content", "")
            if message["role"] == "assistant":
                content = without_own_warning(content)
            texts.extend(forwarded_texts(content))
    return texts


def assess(texts, level: str) -> dict:
    """CORTEX `guardrail_warning` (guardrails.py:774) with the level passed in
    rather than read from CORTEX's data/guardrail_config.json. Returns the
    warned subtypes -> kind (`found`), the PII/PHI subtypes (logged only) and
    the warning line or None. Never any of the text."""
    if isinstance(texts, str):
        texts = [texts]
    found, logged_only = {}, []
    for text in dict.fromkeys(t for t in texts if isinstance(t, str) and t):
        for v in check_input(text, level)["violations"]:
            if v["severity"] == "block":
                found.setdefault(v["subtype"], v["type"])
            elif v["subtype"] not in logged_only:
                logged_only.append(v["subtype"])
    return {"found": found, "pii_phi": logged_only,
            "message": warning_line(found) if found else None}


# ── Tool stripping (ruling 1) ───────────────────────────────────────────────
#: Request keys that attach tools. `tool_ids` = workspace tools and MCP
#: servers (`server:mcp:<id>`); `terminal_id` = an Open Terminal; `tools`,
#: `tool_choice`, `parallel_tool_calls` = the provider-facing tool list.
_TOOL_BODY_KEYS = ("tool_ids", "terminal_id", "tool_servers", "tools", "tool_choice",
                   "parallel_tool_calls")
#: The same in the request metadata (`tool_servers` = direct/client tool servers).
_TOOL_METADATA_KEYS = ("tool_ids", "tool_servers", "terminal_id")


def strip_tool_history(messages) -> int:
    """Drop every tool RESULT from the provider-bound history, in place: rows
    of role `tool`, and the `tool_calls` of assistant rows (a provider refuses
    a tool call with no answer). A chat that began on a local model with MCP
    tools and then switched to a frontier model would otherwise send the
    frontier model that tool output. Returns how many items were removed."""
    if not isinstance(messages, list):
        return 0
    removed = 0
    kept = []
    for message in messages:
        if not isinstance(message, dict):
            kept.append(message)
            continue
        if message.get("role") in ("tool", "function"):
            removed += 1
            continue
        if message.get("role") == "assistant" and message.get("tool_calls"):
            removed += len(message["tool_calls"]) if isinstance(message["tool_calls"], list) else 1
            message.pop("tool_calls", None)
            if not message.get("content"):
                message["content"] = ""
        if isinstance(message.get("content"), list):
            parts = [p for p in message["content"]
                     if not (isinstance(p, dict) and p.get("type") in ("tool_result", "tool_use",
                                                                      "function_call_output"))]
            removed += len(message["content"]) - len(parts)
            message["content"] = parts
        kept.append(message)
    messages[:] = kept
    return removed


def strip_tools(body: dict, metadata: Optional[dict]) -> list:
    """Remove every tool attachment from the request, in place. Returns the
    keys that carried something (for the audit line)."""
    stripped = []
    for key in _TOOL_BODY_KEYS:
        if key in body:
            if body.get(key):
                stripped.append(key)
            body.pop(key, None)
    for md in (metadata, body.get("metadata")):
        if isinstance(md, dict):
            for key in _TOOL_METADATA_KEYS:
                if md.get(key):
                    stripped.append("metadata." + key)
                    md[key] = None
    return sorted(set(stripped))


class Filter:
    class Valves(BaseModel):
        priority: int = Field(
            default=0, description="Filter order; lower runs first.")
        frontier_model_prefixes: str = Field(
            default="openai.,anthropic.,gemini.,nvidia.,xai.",
            description="Comma-separated model-id prefixes that mark a FRONTIER model. "
                        "A workspace preset is frontier when its base model is.")
        action: Literal["warn", "block"] = Field(
            default="warn",
            description="On a classification/injection hit for a frontier model: 'warn' "
                        "(CORTEX production behaviour - the answer opens with the warning) or "
                        "'block' (the request is refused before it leaves).")
        level: Literal["unclassified", "cui", "secret"] = Field(
            default="unclassified",
            description="CORTEX guardrail level (the install's authorised ceiling). "
                        "unclassified: warn on CUI/FOUO and above; cui: SECRET and above; "
                        "secret: TS/SCI only. Injection is warned on at every level.")

    def __init__(self):
        self.valves = self.Valves()

    # ── which model ─────────────────────────────────────────────────────────
    def _prefixes(self) -> tuple:
        return tuple(p.strip().lower() for p in self.valves.frontier_model_prefixes.split(",")
                     if p.strip())

    def is_frontier(self, body: dict, model: Optional[dict] = None) -> bool:
        ids = [body.get("model") if isinstance(body, dict) else None]
        if isinstance(model, dict):
            ids.append(model.get("id"))
            info = model.get("info") or {}
            ids.append(info.get("base_model_id"))
        prefixes = self._prefixes()
        return any(isinstance(i, str) and i.lower().startswith(prefixes) for i in ids if i)

    # ── attached content ────────────────────────────────────────────────────
    async def _file_texts(self, body: dict, user: Optional[dict]) -> list:
        texts = []
        files = list(body.get("files") or [])
        md = body.get("metadata") or {}
        files += [f for f in (md.get("files") or []) if f not in files]
        for item in files:
            if not isinstance(item, dict):
                continue
            inner = item.get("file") if isinstance(item.get("file"), dict) else item
            content = ((inner.get("data") or {}).get("content")
                       if isinstance(inner.get("data"), dict) else None)
            if not content and item.get("type", "file") == "file":
                content = await self._load_file_content(item.get("id") or inner.get("id"), user)
            if isinstance(content, str) and content:
                texts.append(content)
            for key in ("name", "filename"):
                if isinstance(inner.get(key), str):
                    texts.append(inner[key])
        return texts

    @staticmethod
    async def _load_file_content(file_id, user) -> Optional[str]:
        if not file_id:
            return None
        try:
            from open_webui.models.files import Files  # noqa: PLC0415 - container only
            user_id = (user or {}).get("id")
            row = (await Files.get_file_by_id_and_user_id(file_id, user_id) if user_id
                   else None) or await Files.get_file_by_id(file_id)
            data = getattr(row, "data", None) or {}
            return data.get("content") if isinstance(data, dict) else None
        except Exception:  # noqa: BLE001 - a lookup failure must not stop the chat
            log.debug("cortex_cui_filter: file %s not readable for the check", file_id)
            return None

    # ── inlet ───────────────────────────────────────────────────────────────
    async def inlet(self, body: dict, __user__: Optional[dict] = None,
                    __model__: Optional[dict] = None, __metadata__: Optional[dict] = None,
                    __event_emitter__=None) -> dict:
        if not self.is_frontier(body, __model__):
            return body                      # local model: untouched

        stripped = strip_tools(body, __metadata__)
        dropped = strip_tool_history(body.get("messages"))
        texts = history_texts(body.get("messages")) + await self._file_texts(body, __user__)
        result = assess(texts, self.valves.level)

        # AUDIT: names and counts only - never message content.
        log.warning(
            "cortex_cui_filter audit: user=%s model=%s frontier=true tools_stripped=%s "
            "tool_history_dropped=%d level=%s action=%s findings=%s pii_phi=%s",
            (__user__ or {}).get("id", "-"), body.get("model"),
            ",".join(stripped) or "none", dropped, self.valves.level, self.valves.action,
            ",".join(result["found"]) or "none", ",".join(result["pii_phi"]) or "none")

        if result["message"]:
            if self.valves.action == "block":
                raise Exception(result["message"] + " This request was not sent: the CORTEX "
                                "guardrail is set to block for frontier models.")
            if isinstance(__metadata__, dict):
                __metadata__["cortex_guardrail_warning"] = result["message"]
            if __event_emitter__:
                try:
                    await __event_emitter__({"type": "status", "data": {
                        "description": result["message"], "done": True}})
                except Exception:  # noqa: BLE001 - the warning still opens the answer
                    pass
        return body

    # ── request: runs just before EVERY provider call, incl. tool-loop turns ─
    def request(self, body: dict, __model__: Optional[dict] = None,
                __metadata__: Optional[dict] = None) -> dict:
        """Last word before the provider: Open WebUI resolves built-in tools
        (knowledge, memory, notes, web search ...) AFTER the inlet, so the
        provider-facing tool list is removed here too."""
        if not self.is_frontier(body, __model__):
            return body
        stripped = [k for k in ("tools", "tool_choice", "parallel_tool_calls") if body.get(k)]
        for key in ("tools", "tool_choice", "parallel_tool_calls"):
            body.pop(key, None)
        dropped = strip_tool_history(body.get("messages"))
        if stripped or dropped:
            log.warning("cortex_cui_filter audit: model=%s request-stage tools_stripped=%s "
                        "tool_history_dropped=%d", body.get("model"),
                        ",".join(stripped) or "none", dropped)
        return body

    # ── outlet: the answer opens with the warning (CORTEX with_guardrail_warning)
    def outlet(self, body: dict, __model__: Optional[dict] = None,
               __metadata__: Optional[dict] = None) -> dict:
        if not self.is_frontier(body, __model__):
            return body
        message = (__metadata__ or {}).get("cortex_guardrail_warning")
        messages = body.get("messages") or []
        target = None
        for m in messages:
            if isinstance(m, dict) and m.get("id") and m.get("id") == body.get("id"):
                target = m
        if target is None:
            target = next((m for m in reversed(messages)
                           if isinstance(m, dict) and m.get("role") == "assistant"), None)
        if not message:
            # Fallback (no inlet state, e.g. a worker restart): read what was
            # sent - every row before the answer.
            before = [m for m in messages if m is not target]
            message = assess(history_texts(before), self.valves.level)["message"]
        if not message or target is None:
            return body
        content = target.get("content")
        if isinstance(content, str) and content.lstrip().startswith(WARNING_PREFIX):
            return body                      # once
        target["content"] = "%s\n\n%s" % (message, content or "")
        output = target.get("output")
        if isinstance(output, list):
            for item in output:
                if isinstance(item, dict) and item.get("type") == "message":
                    for part in item.get("content") or []:
                        if isinstance(part, dict) and isinstance(part.get("text"), str):
                            if not part["text"].lstrip().startswith(WARNING_PREFIX):
                                part["text"] = "%s\n\n%s" % (message, part["text"])
                            break
                    break
        return body
