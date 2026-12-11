"""Persist one scoped Workbench argument and its observed tool evidence."""

import json
import os
import re

from ._files import read_regular
from .api_runtime import safe_text
from .api_workbench import digest
from .errors import require


SECTIONS = ("Procedure", "Evidence", "Judgment", "Next verification")


def save_report(session, task, marker, answer):
    answer = safe_text(answer.strip(), 8192)
    headings = list(re.finditer(r"^\* ([^\n]+)\n", answer, re.MULTILINE))
    require(re.fullmatch(r"DIAG-[0-9]{2}", marker) is not None
            and tuple(m.group(1) for m in headings) == SECTIONS and headings[0].start() == 0,
            "report_format_invalid", "Keep the four named Org report sections and inspect the saved turn.")
    bodies = [answer[m.end(): headings[i + 1].start() if i + 1 < len(headings) else None].strip()
              for i, m in enumerate(headings)]
    require(all(bodies), "report_format_invalid", "Supply the substantive evidence and judgment sections.")

    observed = []
    started = False
    for raw in read_regular(session.log, 8 * 1024 * 1024).splitlines():
        row = json.loads(raw)
        if row["kind"] == "case_wake_started" and row.get("message") == marker and row.get("task") == task:
            require(not started, "report_evidence_ambiguous", "Reconcile duplicate wake boundaries.")
            started = True
        elif started and row["kind"] == "case_wake_replied" and row.get("message") == marker:
            break
        elif started and row["kind"] == "tool_result":
            evidence = {key: row[key] for key in ("name", "id", "error", "source_sha256", "document")
                        if key in row and row[key] is not None}
            evidence.update({key: value for key, value in row.get("evidence", {}).items()
                             if key in {"status", "verification", "syntax", "source_tree_sha256", "revision",
                                        "check", "checks", "python", "numpy", "source_pins", "context"}})
            observed.append(evidence)
    procedure_reads = [row["document"]["id"] for row in observed
                       if row["name"] == "wb_read" and "document" in row]
    require(any(re.search(r"\b" + re.escape(identifier) + r"\b", bodies[0])
                for identifier in procedure_reads),
            "report_evidence_missing", "Read and cite the applicable admitted Workbench procedure by ID.")
    require(any(row["name"] in bodies[1] for row in observed),
            "report_evidence_missing", "Cite a tool actually observed in this task's Evidence section.")
    contents = (f"#+title: Workbench verification report {marker}\n"
                f"Session: ={session.id}=\nCase task: ={task}=\n\n{answer}\n\n"
                "* Observed tool records\n#+begin_src json :eval never\n"
                + json.dumps(observed, ensure_ascii=False, indent=2) + "\n#+end_src\n").encode()
    require(len(contents) <= 32768, "report_evidence_bound", "Select a narrower report task.")
    target = session.conversation.tools._work_area() / f"REPORT-{marker}.org"
    try:
        fd = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
        with os.fdopen(fd, "wb") as stream:
            stream.write(contents)
            stream.flush()
            os.fsync(stream.fileno())
    except FileExistsError:
        pass
    require(read_regular(target, 32768) == contents, "report_unverified",
            "Reconcile the existing report before sending a Case pointer.")
    ref = target.relative_to(session.wb.workspace).as_posix()
    pin = digest(contents)
    summary = " ".join(bodies[2].split()).encode()[:250].decode("utf-8", errors="ignore")
    return f"{summary} | report={ref} sha256={pin}"
