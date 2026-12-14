"""Editorial markers. No sender, role or authority is inferred from a name."""
import io
import re
import tokenize

ALIAS = re.compile(r"[^\W\d_][\w.-]{0,23}\Z", re.UNICODE)
QUESTION = re.compile(r"^([^\W\d_][\w.-]{0,23})\s+(?:query|request)\b", re.I)
DOC = re.compile(r"^#\s*DOC\s*:\s*(.*?)\s*$", re.I)
BRACKET = re.compile(r"^(?:#\s*)?\[(DOC|SEC|PAGE|PLOT)\](?:(?:\s*:\s*|\s+)(.*))?$",re.I)
ADDRESS = re.compile(r"^@([a-zA-Z0-9_-]{1,64})(?:\s+|:\s*)(.+)$")
EXPLICIT = re.compile(r"^(section|page|plot|figure|title|layout|view)\s*:\s*(.+)$", re.I)
HELP = re.compile(r"^(?:# |<!-- )wb-reference:v1 (begin|end)(?: -->)?$")
RESERVED = {"doc","sec","eq","request","query","note","todo","fixme","title","page","section","plot","figure","code","end","warning","example","help","summary","rule","ai","api","url","html","pdf","csv"}


def alias(value):
    return isinstance(value, str) and ALIAS.fullmatch(value) and value.casefold() not in RESERVED


def matches(label, preference=""):
    """Automatic mode accepts a short initials-like tag as a candidate."""
    if not alias(label):
        return False
    if preference:
        return preference.casefold() == label.casefold()
    return label.isupper() and 2 <= len(label) <= 8


def whole_lines(kind, source, language):
    lines = source.splitlines(keepends=True)
    if kind == "code" and language in ("", "python", "python3") and not source.lstrip().startswith("%%"):
        try:
            return {t.start[0]-1: t.string.rstrip() for t in tokenize.generate_tokens(io.StringIO(source).readline)
                    if t.type == tokenize.COMMENT and not t.line[:t.start[1]].strip()}
        except (tokenize.TokenError, IndentationError, SyntaxError):
            return {}
    if kind != "markdown":
        return {}
    # Leave literals in fenced/indented code, HTML and display mathematics intact.
    result = {}
    fence = until = None
    for i, raw in enumerate(lines):
        s = raw.rstrip()
        if until:
            if until in s.casefold():
                until = None
            continue
        if fence:
            if re.fullmatch(r" {0,3}" + re.escape(fence[0]) + "{" + str(len(fence)) + ",}", s):
                fence = None
            continue
        opener = re.match(r"^ {0,3}(`{3,}|~{3,})",s)
        if opener:
            fence = opener[1]
            continue
        if s.startswith(("    ", "\t")):
            continue
        line = s.lstrip(" ")
        tag = re.match(r"<([a-z][\w:-]*)\b",line,re.I)
        if tag and not re.search(r"/>\s*$",line):
            stop = "</" + tag[1].casefold() + ">"
            if stop not in line.casefold() and tag[1].lower() not in ("br","img","hr","input","meta","source","link"):
                until = stop
            continue
        if line.startswith("<!--") and "-->" not in line:
            until = "-->"
            continue
        if line.startswith(("$$",r"\[")):
            stop = "$$" if line.startswith("$$") else r"\]"
            if stop not in line[2:]:
                until = stop
            continue
        result[i] = line
    return result


def read_cues(kind, source, language):
    """Return display source and inert instructions, preserving source line references."""
    lines = source.splitlines(keepends=True)
    eligible = whole_lines(kind, source, language)
    hidden, cues = set(), []
    for i, line in eligible.items():
        mark = HELP.fullmatch(line)
        if mark and mark[1]=="begin":
            # Never sweep to an arbitrary end marker through other content.
            for j in range(i+1, min(i+14, len(lines))):
                end = HELP.fullmatch(eligible.get(j, ""))
                if end and end[1]=="end":
                    if all(k in eligible and eligible[k].startswith(("# wb | ","> wb | "))
                           for k in range(i+1,j)):
                        hidden.update(range(i,j+1))
                    break
        if i in hidden:
            continue
        if kind=="markdown" and line.startswith("<!--") and line.endswith("-->"):
            line = line[4:-3].strip()
        bracket=BRACKET.fullmatch(line)
        match = DOC.fullmatch(line)
        if bracket or match:
            marker=bracket[1].lower() if bracket else "legacy"
            value=(bracket[2] or "").strip() if bracket else match[1]
            if not value:
                # A standalone heading introduces the next contiguous note.
                # Stop at an empty line, new heading, literal or explicit request.
                body=[]
                for j in range(i+1,min(i+33,len(lines))):
                    extra=eligible.get(j,"").strip()
                    if (not extra or DOC.fullmatch(extra) or BRACKET.fullmatch(extra) or HELP.fullmatch(extra)
                            or re.match(r"^(?:<!--\s*)?#\s*(?:request|[\w.-]+)\s*:",extra,re.I)):
                        break
                    if kind=="code":
                        if not extra.startswith("#") or extra.startswith("##"):
                            break
                        extra=extra[1:].strip()
                    elif extra.startswith(("#","<","$$","|",">","~~~","```")):
                        break
                    if not extra:
                        break
                    body.append(extra)
                    hidden.add(j)
                value=" ".join(body) or "No editorial instruction supplied"
            explicit = EXPLICIT.fullmatch(value) if marker in ("legacy","doc") else None
            action, text = (explicit[1].lower(),explicit[2].strip()) if explicit else (
                {"sec":"section","plot":"plot","page":"page"}.get(marker,"note"),value)
            address=ADDRESS.fullmatch(text) if bracket else None
            if address:
                text=address[2].strip()
            cues.append(dict(line=i+1, action="plot" if action=="figure" else action, text=text,
                             marker=marker, address=address[1] if address else None))
            hidden.add(i)
    return "".join(x if i not in hidden else ("\n" if x.endswith("\n") else "")
                   for i,x in enumerate(lines)), cues


def attach_cues(cells):
    """Keep location, intent and the basis for placement separate."""
    cues = []
    values = list(cells.values())
    def content(c):
        return bool(c and (c["blocks"] or c["outputs"]) and not c.get("rule_withheld"))
    following = {}
    next_cell = None
    for c in reversed(values):
        following[c["id"]] = next_cell
        if content(c):
            next_cell = c
    previous = None
    for i,c in enumerate(values):
        present = content(c)
        for cue in c["directives"]:
            action, address = cue["action"],cue.get("address")
            bracket = cue.get("marker","legacy")!="legacy"
            dest = None
            if address:
                dest = cells.get(address)
                placement = "cell-id"
                if dest is None and address.isdecimal() and 1<=int(address)<=len(values):
                    dest, placement = values[int(address)-1],"cell-number"
                if not content(dest):
                    dest, placement = None,"missing"
            elif action in ("title","layout","view"):
                placement="document" if previous is None or not bracket else "late"
            elif bracket or action in ("page","section"):
                dest=following[c["id"]]
                if not bracket and present:
                    dest,placement=c,"same"
                elif dest and dest["number"]==i+2:
                    placement="next"
                elif dest:
                    placement="suggested"
                else:
                    placement="missing"
            else:
                dest=c if present else previous
                placement="same" if present else "previous" if previous else "missing"
            cues.append(dict(cue, cell=c["id"], target=dest["id"] if dest else None, placement=placement))
        if present:
            previous=c
    return cues


def preferences(cues):
    """Only explicit opening options change defaults. Ambiguity stays in review."""
    settings, warnings, conflicts = {}, [], set()
    allowed={"layout":{"single","multiple"},"view":{"static","interactive"}}
    for cue in cues:
        kind,value=cue["action"],cue["text"]
        if kind in ("layout","view","title"):
            if kind in allowed:
                value=value.casefold()
            if cue["placement"]!="document" or (kind in allowed and value not in allowed[kind]):
                warnings.append("Review "+kind+" at the top of the Notebook. This cue was set aside.")
            elif kind in conflicts or (kind in settings and settings[kind]!=value):
                conflicts.add(kind)
                settings.pop(kind,None)
                warnings.append("Conflicting "+kind+" cues. Using the default.")
            else:
                settings[kind]=value
        elif cue["placement"]=="missing":
            warnings.append("Unresolved "+kind+" cue · "+value[:100]+". Review the destination.")
        elif cue["placement"]=="suggested":
            warnings.append("An empty or withheld cell separates the "+kind+" cue from its proposed destination. Review the tree.")
    return settings,warnings
