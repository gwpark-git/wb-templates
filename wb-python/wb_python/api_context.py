"""Deterministic packing of a local Responses timeline without replaying tools."""

import json


DOCUMENT_READS = frozenset({"wb_open", "wb_open_many", "wb_read"})
RETRIEVAL = DOCUMENT_READS | {"wb_catalog", "wb_catalog_page", "wb_discover", "wb_admit", "wb_follow",
                              "wb_diagnostics", "wb_capabilities", "wb_exec_output", "wb_case_history"}
RECEIPT_FIELDS = ("id", "path", "heading", "line", "lines", "page_lines", "next_line", "next_lines", "cursor", "next_after", "next_index", "links", "sha256", "status", "error", "code", "reason",
                  "check", "checks", "verification", "syntax", "proposal", "workfile", "task", "draft",
                  "revision", "source_tree_sha256", "base_sha256", "candidate_sha256", "verified_by",
                  "operating_mode", "environment_role", "profiles", "coordination", "available_tools", "workdir", "exit_code",
                  "output_id", "next_offset")


def encoded(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode("utf-8")


def receipt(name, result):
    def fields(value):
        return {key: value[key] for key in RECEIPT_FIELDS if key in value and len(encoded(value[key])) <= 2048}

    summary = {"tool": name, **fields(result), "original_bytes": len(encoded(result))}
    for key in ("documents", "entries"):
        if key in result and isinstance(result[key], list):
            summary[key] = [fields(row) for row in result[key][:8] if isinstance(row, dict)]
            if len(result[key]) > 8:
                summary[key + "_omitted"] = len(result[key]) - 8
    if name == "wb_capabilities":
        summary["bindings"] = [{"plugin": item["plugin"], "tools": {binding["tool"]: binding["state"]
                                                                for binding in item["bindings"]}}
                               for item in result.get("plugins", ())]
    return summary


def note(records, limit):
    if not records:
        return []
    # Keep operational receipts before document lookups within the bounded recap.
    priority = [row for row in records if row["tool"] not in RETRIEVAL]
    priority.extend(row for row in records if row["tool"] in RETRIEVAL)
    saved, size = [], 0
    for row in priority:
        cost = len(encoded(row)) + 1
        if size + cost <= limit:
            saved.append(row)
            size += cost
    value = {"completed_tool_receipts": saved, "omitted_receipts": len(records) - len(saved)}
    return [{"role": "assistant", "content": "Runtime record of completed tool calls. Use the stated results; "
             "read a named document section again if its original wording matters.\n" + encoded(value).decode()}]


def compact_outputs(items, receipts, latest_start, *, aggressive):
    """Keep the latest exchange exact and shorten earlier large lookups in place in a copy."""
    result = list(items)
    seen = set()
    recent = 0
    for index in range(len(items) - 1, 0, -1):
        item = items[index]
        row = receipts.get(item.get("call_id")) if item.get("type") == "function_call_output" else None
        if row is None or row["tool"] not in RETRIEVAL:
            continue
        output = item["output"]
        # String equality covers repeated reads with identical content and selectors.
        if index < latest_start and (output in seen or aggressive or recent >= 2) and row["original_bytes"] > 1024:
            compacted = encoded({"context_compacted": True, **row}).decode()
            if len(compacted.encode()) < len(output.encode()):
                result[index] = {**item, "output": compacted}
        seen.add(output)
        recent += 1
    return result


def compact_exchanges(items, starts, receipts, limit):
    """Replace processed retrieval-only exchanges as complete protocol groups."""
    if len(starts) < 2:
        return None
    retained = items[:starts[0]]
    removed = []
    changed = False
    for start, end in zip(starts, starts[1:]):
        group = items[start:end]
        calls = [item for item in group if item.get("type") == "function_call"]
        if calls and all(item["name"] in RETRIEVAL and item["call_id"] in receipts for item in calls):
            removed.extend(receipts[item["call_id"]] for item in calls)
            changed = True
        else:
            retained.extend(note(removed, limit))
            removed.clear()
            retained.extend(group)
    if not changed:
        return None
    return retained + note(removed, limit) + items[starts[-1]:]


def measure(params, history, active, pending, receipts, limit):
    """Measure compact UTF-8 JSON before SDK transport. Subcategories may overlap."""
    total = len(encoded(params))
    active_sizes = [(item, len(encoded(item))) for item in active]
    output_sizes = [(item, size) for item, size in active_sizes if item.get("type") == "function_call_output"]
    return {
        "serialized_request_bytes": total, "request_limit_bytes": limit,
        "remaining_bytes": max(0, limit - total) if limit is not None else None,
        "utilization_percent": round(100 * total / limit, 2) if limit is not None else None,
        "instructions_bytes": len(params["instructions"].encode()),
        "tool_definition_bytes": len(encoded(params["tools"])) if "tools" in params else 0,
        "retained_conversation_bytes": len(encoded(history)) if history else 0,
        "active_input_bytes": len(encoded(active)) if active else 0,
        "active_tool_result_item_bytes": sum(size for _, size in output_sizes),
        "active_document_result_item_bytes": sum(size for item, size in output_sizes
                                                if receipts.get(item["call_id"], {}).get("tool") in DOCUMENT_READS),
        "active_reasoning_item_bytes": sum(size for item, size in active_sizes if item.get("type") == "reasoning"),
        "checkpoint_input_bytes": len(encoded(pending.items)),
        "checkpoint_queued_call_bytes": len(encoded(pending.calls)) if pending.calls else 0,
        "checkpoint_tool_result_payload_bytes": sum(row["original_bytes"] for row in receipts.values()),
        "checkpoint_document_payload_bytes": sum(row["original_bytes"] for row in receipts.values()
                                                  if row["tool"] in DOCUMENT_READS),
        "output_token_reservation": params["max_output_tokens"],
    }
