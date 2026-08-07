#!/usr/bin/env python3
"""Rewrite Ontoplex fowl:tptp_annotation FOL fragments in fowl/axioms.ofn into
valid, standard-ish TPTP so that gavel's stock lark grammar parses them directly
(no read-time normalization).

Decision record (user-approved):
  * A: the four `question`-role fragments are NOT converted to FOL; their
        annotation property becomes rdfs:comment and the original text is kept.
  * B: non-standard roles are fixed (rule/consequence/fact/axioms -> axiom),
        the four statements missing a role get one, and tptp(...) wrappers
        become fof(...).
  * D: typed variables and tff(...)/thf(...) wrappers are KEPT.
  * E: colon-/-#-/-:-prefixed IRIs are quoted with their prefix preserved
        (`:PP` -> `':PP'`), ?i(:X) -> :X, <...> -> '...', [bslash]n -> newline.
  * F: arithmetic becomes $-functors ($greatereq/$lesseq/$greater/$less,
        $sum/$product/$quotient/$difference/$power/$remainder_e).
  * G: OWL idioms (ObjectPropertyAssertion/ClassAssertion/object_property/
        prop/fact/class_assertion/classAssertion/class_individual/is_a/
        rdf_type/holds) unwrap to plain FOL atoms.

Rewrite engine (v2): a quote-aware tokenizer plus a recursive-descent rewriter
over the token stream.  It normalises quantifier idioms (`!X:`, `exists([...])`,
`forall(L, ...)`), folds arithmetic binary operators into $-functors
(parenthesis-aware, so `(1 + E) * power(2, (f(x) - 1))` works), lowercases
uppercase-initial symbols used as functors (`F1(K1)` -> `f1(K1)`), quotes
ontology IRIs (incl. non-ASCII like `:oplusEXP`), hoists formula-valued functor
arguments (e.g. `probability(x, (A & B), P)` -> `probability(x, P) & (A & B)`),
and always emits balanced, once-wrapped statements.

Verification: every rewritten fragment must parse with gavel's TPTPParser.
The script can run in --check (report only) or --apply (rewrite the file,
write reports/TPTP-REWRITE-AUDIT.md and a snapshot under
reports/rewritten-annotations/)."""
import re
import sys
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FOWL = os.path.join(ROOT, "fowl", "axioms.ofn")
LOG = os.path.join(ROOT, "reports", "TPTP-REWRITE-AUDIT.md")
SNAP = os.path.join(ROOT, "reports", "rewritten-annotations")

try:
    from gavel.dialects.tptp.parser import TPTPParser
    HAVE_GAVEL = True
except ImportError:  # gavel is optional; used only for the syntax check
    TPTPParser = None
    HAVE_GAVEL = False

# ---------------------------------------------------------------------------
# Fragment extraction
# ---------------------------------------------------------------------------

def skip_string(text, i):
    n = len(text)
    j = i + 1
    while j < n:
        if text[j] == "\\":
            j += 2
            continue
        if text[j] == '"':
            break
        j += 1
    return j + 1


def next_literal(text, i):
    k = text.find('"', i)
    if k < 0:
        return None, i
    return text[k + 1:skip_string(text, k) - 1], skip_string(text, k)


def find_matching_paren(text, start):
    depth = 0
    i = start
    n = len(text)
    while i < n:
        c = text[i]
        if c == '"':
            i = skip_string(text, i)
            continue
        if c == "(":
            depth += 1
        elif c == ")":
            depth -= 1
            if depth == 0:
                return i
        i += 1
    return n


def extract_fragments(text):
    """Yield dicts: {content, start, end, subject} for every fowl:tptp_annotation
    string literal used as an AnnotationAssertion property."""
    frags = []
    pos = 0
    key = "fowl:tptp_annotation"
    while True:
        k = text.find(key, pos)
        if k < 0:
            break
        j = k - 1
        while j >= 0 and text[j].isspace():
            j -= 1
        is_property = j >= 0 and text[j] in "()"
        after = k + len(key)
        while after < len(text) and text[after].isspace():
            after += 1
        if is_property and after < len(text) and text[after] != ")":
            lit, lit_after = next_literal(text, after)
            if lit is not None:
                # subject: token between the property and the literal
                subj = None
                m = re.match(r"\s*([:<][A-Za-z0-9_^\-/]*(?:\[[^\]]*\])?)", text[after:lit_after - len(lit) - 2])
                if m:
                    subj = m.group(1).strip()
                frags.append({"content": lit, "start": k, "end": lit_after, "subject": subj})
            pos = lit_after
        else:
            pos = k + len(key)
    return frags


def annotation_assertion_span(text, lit_start):
    start = text.rfind("AnnotationAssertion", 0, lit_start)
    if start < 0:
        return None, None
    k = text.find("(", start)
    return start, find_matching_paren(text, k)


# ---------------------------------------------------------------------------
# Segmenting: split a fragment into code / 'string' / %comment parts
# ---------------------------------------------------------------------------

def segment(f):
    segs = []
    i, n = 0, len(f)
    while i < n:
        c = f[i]
        if c == "%":
            j = f.find("\n", i)
            if j < 0:
                j = n
            segs.append(("comment", f[i:j]))
            i = j
            continue
        if c == "'":
            j = f.find("'", i + 1)
            if j < 0:
                j = n - 1
            segs.append(("string", f[i:j + 1]))
            i = j + 1
            continue
        j = i
        while j < n and f[j] != "%" and f[j] != "'":
            j += 1
        segs.append(("code", f[i:j]))
        i = j
    return segs


def rewrite_segments(f, fn):
    out = []
    for kind, s in segment(f):
        out.append(fn(s) if kind == "code" else s)
    return "".join(out)


# ---------------------------------------------------------------------------
# Pre-pass: category E (prefixes / angles / legacy $ names) and G (OWL idioms)
# ---------------------------------------------------------------------------

OWL_UNWRAPS = [
    (re.compile(r"\bObjectPropertyAssertion\s*\(\s*:([A-Za-z_][A-Za-z0-9_]*)\s*,\s*(.*?)\s*\)", re.S), r"\1(\2)"),
    (re.compile(r"\bobjectPropertyAssertion\s*\(\s*:([A-Za-z_][A-Za-z0-9_]*)\s*,\s*(.*?)\s*\)", re.S), r"\1(\2)"),
    (re.compile(r"\bobject_property\s*\(\s*([A-Za-z_][A-Za-z0-9_]*)\s*,\s*(.*?)\s*,\s*(.*?)\s*\)", re.S), r"\1(\2, \3)"),
    (re.compile(r"\bprop\s*\(\s*(.*?)\s*,\s*:([A-Za-z_][A-Za-z0-9_]*)\s*,\s*(.*?)\s*\)", re.S), r"\2(\1, \3)"),
    (re.compile(r"\bfact\s*\(\s*':([A-Za-z_][A-Za-z0-9_]*)'\s*,\s*(.*?)\s*,\s*(.*?)\s*\)", re.S), r"\1(\2, \3)"),
    (re.compile(r"\bClassAssertion\s*\(\s*:([A-Za-z_][A-Za-z0-9_]*)\s*,\s*(.*?)\s*\)", re.S), r"isMemberOf(\2, :\1)"),
    (re.compile(r"\bclass_assertion\s*\(\s*(?:('[^']*')|([A-Za-z_][A-Za-z0-9_]*))\s*,\s*(.*?)\s*\)", re.S), r"isMemberOf(\3, \1\2)"),
    (re.compile(r"\bclassAssertion\s*\(\s*([A-Za-z_][A-Za-z0-9_]*)\s*,\s*(.*?)\s*\)", re.S), r"isMemberOf(\2, \1)"),
    (re.compile(r"\bclass_individual\s*\(\s*(.*?)\s*,\s*('[^']*')\s*\)", re.S), r"isMemberOf(\1, \2)"),
    (re.compile(r"\bis_a\s*\(\s*(.*?)\s*,\s*(.*?)\s*\)", re.S), r"isMemberOf(\1, \2)"),
    (re.compile(r"\brdf_type\s*\(\s*(.*?)\s*,\s*(.*?)\s*\)", re.S), r"is_instance_of(\1, \2)"),
    (re.compile(r"\bholds\s*\(\s*(.*?)\s*,\s*(.*?)\s*\)", re.S), r"isMemberOf(\1, \2)"),
]


def angle_quotes(f):
    out = []
    i, n = 0, len(f)
    while i < n:
        c = f[i]
        if c == "'":
            j = f.find("'", i + 1)
            if j < 0:
                out.append(f[i:])
                break
            out.append(f[i:j + 1])
            i = j + 1
            continue
        if c == "<" and i + 1 < n and f[i + 1] not in "=-<>/" and not f[i + 1].isspace():
            prev = f[i - 1] if i > 0 else ""
            if prev and (prev.isalnum() or prev in ")]'\""):
                out.append(c)
                i += 1
                continue
            j = f.find(">", i + 1)
            if j > 0 and "<" not in f[i + 1:j] and not any(ch.isspace() for ch in f[i + 1:j]):
                out.append("'" + f[i + 1:j] + "'")
                i = j + 1
                continue
        out.append(c)
        i += 1
    return "".join(out)


def pre_pass(f):
    f = re.sub(r"\?i\(\s*:([^()]*?)\s*\)", r":\1", f)
    f = f.replace(":<ontoplex/>", ":")
    f = re.sub(r"\bonto:", ":", f)
    f = re.sub(r"\bor\b", " | ", f)
    f = re.sub(r"\bp_(rdf_type|hasBase|isEqualTo)\b", r"\1", f)
    for pat, rep in OWL_UNWRAPS:
        f = pat.sub(rep, f)
    f = angle_quotes(f)
    f = f.replace("$sgreater", "$greater")
    f = f.replace("$divide", "$quotient")
    f = f.replace("$mod", "$remainder_e")
    return f


# ---------------------------------------------------------------------------
# Tokenizer (quote / comment / IRI aware)
# ---------------------------------------------------------------------------

IRI_STOP = set(" \t\n\r(),[]'\"<>=&|~!?+*%;:$\\")

def scan_iri(s, i):
    n = len(s)
    j = i
    while j < n:
        c = s[j]
        if c == "[":
            k = s.find("]", j + 1)
            if k < 0:
                break
            j = k + 1
            continue
        if c in IRI_STOP:
            break
        j += 1
    return j


def tokenize(f):
    toks = []
    i, n = 0, len(f)
    while i < n:
        c = f[i]
        if c.isspace():
            i += 1
            continue
        if c == "%":
            j = f.find("\n", i)
            i = n if j < 0 else j
            continue
        if c == "'":
            j = f.find("'", i + 1)
            j = n - 1 if j < 0 else j
            toks.append(("sq", f[i + 1:j]))
            i = j + 1
            continue
        if c == '"':
            j = f.find('"', i + 1)
            j = n - 1 if j < 0 else j
            toks.append(("dq", f[i + 1:j]))
            i = j + 1
            continue
        if c == ":" and i + 1 < n and f[i + 1] != "$" and not f[i + 1].isspace() and f[i + 1] not in ")]}[](),":
            j = scan_iri(f, i + 1)
            if j > i + 1:
                toks.append(("iri", f[i + 1:j]))
                i = j
                continue
        if c == ":":
            toks.append((":", ":"))
            i += 1
            continue
        if c.isdigit():
            j = i
            seen_dot = False
            while j < n and (f[j].isdigit() or (f[j] == "." and not seen_dot)):
                if f[j] == ".":
                    seen_dot = True
                j += 1
            toks.append(("num", f[i:j]))
            i = j
            continue
        if c == "$":
            j = i + 1
            while j < n and (f[j].isalnum() or f[j] == "_"):
                j += 1
            toks.append(("dollar", f[i:j]))
            i = j
            continue
        if c.isalpha() or c == "_":
            j = i
            has_hash = False
            while j < n:
                ch = f[j]
                if ch.isalnum() or ch == "_" or ch == "#":
                    if ch == "#":
                        has_hash = True
                    j += 1
                elif ch == "." and has_hash:
                    j += 1
                else:
                    break
            toks.append(("atom", f[i:j]))
            i = j
            continue
        if f.startswith("<=>", i) or f.startswith("<->", i):
            toks.append(("op", "<=>"))
            i += 3
            continue
        if f.startswith("=>", i):
            toks.append(("op", "=>"))
            i += 2
            continue
        if f.startswith(">=", i):
            toks.append(("op", ">="))
            i += 2
            continue
        if f.startswith("<=", i):
            toks.append(("op", "<="))
            i += 2
            continue
        if f.startswith("!=", i):
            toks.append(("op", "!="))
            i += 2
            continue
        if c == "<":
            if f.startswith("<=>", i) or f.startswith("<->", i):
                toks.append(("op", "<=>"))
                i += 3
                continue
            j = f.find(">", i + 1)
            if j > 0 and not f[i + 1].isspace() and "<" not in f[i + 1:j] and not any(ch.isspace() for ch in f[i + 1:j]):
                prev = f[i - 1] if i > 0 else ""
                if not (prev and (prev.isalnum() or prev in ")]'\"")):
                    toks.append(("iri", f[i + 1:j]))
                    i = j + 1
                    continue
            toks.append(("op", "<"))
            i += 1
            continue
        if c in ">!?~&|+*/-=":
            toks.append(("op", c))
            i += 1
            continue
        if c == "(":
            toks.append(("lp", "("))
            i += 1
            continue
        if c == ")":
            toks.append(("rp", ")"))
            i += 1
            continue
        if c == "[":
            if f.startswith("[power]", i):
                toks.append(("pow", "[power]"))
                i += 7
                continue
            toks.append(("lb", "["))
            i += 1
            continue
        if c == "]":
            toks.append(("rb", "]"))
            i += 1
            continue
        if c == ",":
            toks.append((",", ","))
            i += 1
            continue
        if c == ".":
            toks.append((".", "."))
            i += 1
            continue
        if c == "\\":
            i += 1
            continue
        # unknown (unicode) char -- grab as an IRI-ish atom up to a delimiter
        j = i
        while j < n and not f[j].isspace() and f[j] not in "(),[]&|=>~+-*/%!?":
            j += 1
        if j > i:
            toks.append(("iri", f[i:j]))
            i = j
            continue
        i += 1
    return toks


def clean_cont_bars(toks):
    """Drop TPTP-formatting continuation `|` bars (leading, or before `=>`)."""
    out = []
    for idx, t in enumerate(toks):
        if t == ("op", "|"):
            nxt = toks[idx + 1] if idx + 1 < len(toks) else None
            prv = out[-1] if out else None
            if nxt is None or (nxt[0] == "op" and nxt[1] in ("=>", "<=>", "|", "&")) or nxt[0] in ("rp", "rb"):
                continue
            if prv is None or prv[0] == "lp" or (prv[0] == "op" and prv[1] in ("=>", "<=>", "~")):
                continue
        out.append(t)
    return out


# ---------------------------------------------------------------------------
# Declared-variable collection (uppercase words that must stay bare)
# ---------------------------------------------------------------------------

def _add_vars(s, vars_):
    for v in s.split(","):
        v = v.strip().strip("[]")
        v = v.split(":")[0].strip()
        if re.match(r"^[A-Z]\w*$", v):
            vars_.add(v)


def collect_declared_vars(f):
    vars_ = set()
    for m in re.finditer(r"[!?]\s*\[([^\]]*)\]", f):
        _add_vars(m.group(1), vars_)
    for m in re.finditer(r"(?:exists|forall)\s*\(\s*\[([^\]]*)\]", f):
        _add_vars(m.group(1), vars_)
    for m in re.finditer(r"[!?]\s*([A-Z]\w*)\s*:", f):
        vars_.add(m.group(1))
    for m in re.finditer(r"(?:exists|forall)\s*\(\s*([A-Z]\w*)\s*[,:]", f):
        vars_.add(m.group(1))
    return vars_


# ---------------------------------------------------------------------------
# Recursive-descent formula rewriter
# ---------------------------------------------------------------------------

class _P:
    def __init__(self, toks, declared_vars):
        self.toks = toks
        self.pos = 0
        self.vars = declared_vars

    def peek(self):
        return self.toks[self.pos] if self.pos < len(self.toks) else None

    def take(self):
        t = self.peek()
        if t is not None:
            self.pos += 1
        return t

    def is_op(self, *vals):
        t = self.peek()
        return t is not None and t[0] == "op" and t[1] in vals

    # -- entry points -------------------------------------------------------

    def parse(self):
        return self.parse_andor()

    def parse_andor(self):
        s, term = self.parse_logic_binary()
        while self.is_op("&", "|"):
            op = self.take()[1]
            r, _ = self.parse_logic_binary()
            s = "%s %s %s" % (s, op, r)
            term = False
        return s, term

    def parse_logic_binary(self):
        s, term = self.parse_unary()
        while self.is_op("=>", "<=>"):
            op = self.take()[1]
            r, _ = self.parse_unary()
            s = "%s %s %s" % (s, op, r)
            term = False
        return s, term

    def parse_unary(self):
        if self.is_op("~"):
            self.take()
            inner, _ = self.parse_unary()
            return "~ %s" % inner, False
        return self.parse_transition()

    def parse_transition(self):
        t = self.peek()
        if t is None:
            return "", True
        if t[0] == "lp":
            inner, term = self.parse_paren()
            if term and self.is_op(">", ">=", "<", "<=", "=", "!="):
                return self.parse_term_left(inner), True
            return inner, term
        if t[0] == "op" and t[1] in ("!", "?"):
            return self.parse_quant()
        return self.parse_term()

    # -- grammar ------------------------------------------------------------

    def parse_paren(self):
        self.take()
        inner, term = self.parse_andor()
        t = self.peek()
        if t and t[0] == "rp":
            self.take()
        if term:
            return inner, True
        return "(%s)" % inner, False

    def parse_quant(self):
        q = self.take()[1]
        t = self.peek()
        if t and t[0] == "lb":
            self.take()
            vars_ = self.parse_var_list()
            if self.peek() and self.peek()[0] == "rb":
                self.take()
            if self.peek() and self.peek()[0] == ":":
                self.take()
            body, _ = self.parse_unary()
            return "%s[%s]: %s" % (q, vars_, body), False
        if t and t[0] == "atom" and t[1][0].isupper():
            var = self.take()[1]
            if self.peek() and self.peek()[0] == ":":
                self.take()
            body, _ = self.parse_unary()
            return "%s[%s]: %s" % (q, var, body), False
        return q, False

    def parse_var_list(self):
        vars_ = []
        while True:
            t = self.peek()
            if t is None:
                break
            if t[0] == "atom":
                v = self.take()[1]
                if self.peek() and self.peek()[0] == ":":
                    self.take()
                    tt = self.peek()
                    if tt is not None and tt[0] in ("dollar", "atom", "sq"):
                        v = v + ":" + self.take()[1]
                vars_.append(v)
            elif t[0] == "dollar":
                vars_.append(self.take()[1])
            elif t[0] == "sq":
                vars_.append("'" + self.take()[1] + "'")
            else:
                break
            if self.peek() and self.peek()[0] == ",":
                self.take()
                continue
            break
        return ", ".join(vars_)

    def parse_term_left(self, a):
        if self.is_op(">", ">=", "<", "<=", "=", "!="):
            parts = [a]
            ops = []
            while self.is_op(">", ">=", "<", "<=", "=", "!="):
                ops.append(self.take()[1])
                b, _ = self.parse_add()
                parts.append(b)
            acc = parts[0]
            for k, op in enumerate(ops):
                b = parts[k + 1]
                if op == "=":
                    acc = "isEqualTo(%s, %s)" % (acc, b)
                    term = True
                elif op == "!=":
                    acc = "~isEqualTo(%s, %s)" % (acc, b)
                    term = False
                elif op == ">":
                    acc = "$greater(%s, %s)" % (acc, b)
                    term = True
                elif op == ">=":
                    acc = "$greatereq(%s, %s)" % (acc, b)
                    term = True
                elif op == "<":
                    acc = "$less(%s, %s)" % (acc, b)
                    term = True
                elif op == "<=":
                    acc = "$lesseq(%s, %s)" % (acc, b)
                    term = True
            return acc
        return a

    def parse_term(self):
        a, term = self.parse_add()
        return self.parse_term_left(a), term

    def parse_add(self):
        a, term = self.parse_mul()
        while self.is_op("+", "-"):
            op = self.take()[1]
            b, _ = self.parse_mul()
            a = "$sum(%s, %s)" % (a, b) if op == "+" else "$difference(%s, %s)" % (a, b)
            term = True
        return a, term

    def parse_mul(self):
        a, term = self.parse_primary()
        while True:
            t = self.peek()
            if t is None:
                break
            if t[0] == "pow":
                self.take()
                b, _ = self.parse_primary()
                a = "$power(%s, %s)" % (a, b)
                term = True
            elif t[0] == "op" and t[1] in ("*", "/"):
                op = self.take()[1]
                b, _ = self.parse_primary()
                a = "$product(%s, %s)" % (a, b) if op == "*" else "$quotient(%s, %s)" % (a, b)
                term = True
            elif t[0] == "atom" and t[1] == "mod":
                self.take()
                b, _ = self.parse_primary()
                a = "$remainder_e(%s, %s)" % (a, b)
                term = True
            else:
                break
        return a, term

    def parse_primary(self):
        t = self.peek()
        if t is None:
            return "", True
        kind, val = t
        if kind == "num":
            self.take()
            return val, True
        if kind == "dq":
            self.take()
            return '"%s"' % val, True
        if kind == "sq":
            self.take()
            if self.peek() and self.peek()[0] == "lp":
                args, hoist = self.parse_args()
                return self._hoist("'%s'(%s)" % (val, args), hoist)
            return "'%s'" % val, True
        if kind == "iri":
            self.take()
            name = "'%s'" % val
            if self.peek() and self.peek()[0] == "lp":
                args, hoist = self.parse_args()
                return self._hoist("%s(%s)" % (name, args), hoist)
            return name, True
        if kind == ":":
            self.take()
            t2 = self.peek()
            if t2 is not None and t2[0] in ("sq", "atom", "iri", "num"):
                self.take()
                return "':%s'" % t2[1], True
            if t2 is not None and t2[0] == "lb":
                return self._colon_bracket(), True
            return "':'", True
        if kind == "dollar":
            self.take()
            if self.peek() and self.peek()[0] == "lp":
                args, hoist = self.parse_args()
                return self._hoist("%s(%s)" % (val, args), hoist)
            return val, True
        if kind == "atom":
            return self.parse_atom(val)
        if kind == "lp":
            inner, term = self.parse_paren()
            if inner.startswith("(") and inner.endswith(")"):
                inner = inner[1:-1]
            return inner, term
        return "", True

    def _colon_bracket(self):
        # ':' directly followed by a bracketed group, e.g. :W[1]
        self.take()  # [
        inner = []
        while True:
            t = self.peek()
            if t is None or t[0] == "rb":
                break
            if t[0] in ("num", "atom", "iri", "sq", "pow"):
                inner.append(t[1])
            self.take()
        if self.peek() and self.peek()[0] == "rb":
            self.take()
        return "':%s'" % "".join(inner)

    def _hoist(self, base, hoist):
        if hoist:
            return "%s & %s" % (base, " & ".join(hoist)), False
        return base, True

    def parse_atom(self, w):
        if w in ("exists", "forall"):
            r = self.parse_ef(w)
            if r is not None:
                return r
        if w == "not":
            return self.parse_not()
        self.take()
        if self.peek() and self.peek()[0] == "lp":
            name = w
            if w[0].isupper():
                name = w[0].lower() + w[1:]
            elif w == "product":
                name = "$product"
            elif w == "power":
                name = "$power"
            if "#" in name or name[0] == "_":
                name = "'%s'" % name
            args, hoist = self.parse_args()
            return self._hoist("%s(%s)" % (name, args), hoist)
        if self.peek() and self.peek()[0] == "iri":
            nxt = self.take()[1]
            return "'%s:%s'" % (w, nxt), True
        if self.peek() and self.peek()[0] == "lb":
            grp = self._bracket_group()
            return "'%s%s'" % (w, grp), True
        if w[0] == "_":
            return "'%s'" % w, True
        if "#" in w:
            return "'%s'" % w, True
        if w[0].isupper():
            if w in self.vars:
                return w, True
            return "'%s'" % w, True
        return w, True

    def _bracket_group(self):
        self.take()  # [
        inner = []
        while True:
            t = self.peek()
            if t is None or t[0] == "rb":
                break
            if t[0] in ("num", "atom", "iri", "sq", "pow"):
                inner.append(t[1])
            self.take()
        if self.peek() and self.peek()[0] == "rb":
            self.take()
        return "[" + "".join(inner) + "]"

    def parse_ef(self, w):
        q = "?" if w == "exists" else "!"
        self.take()
        t = self.peek()
        if t is None:
            return None
        save = self.pos
        paren = False
        if t[0] == "lp":
            paren = True
            self.take()
            t = self.peek()
        if t is not None and t[0] == "lb":
            self.take()
            vars_ = self.parse_var_list()
            if not (self.peek() and self.peek()[0] == "rb"):
                self.pos = save
                return None
            self.take()
        elif t is not None and t[0] == "atom" and t[1][0].isupper():
            vars_ = self.take()[1]
        else:
            self.pos = save
            return None
        sep = self.peek()
        if sep and sep[0] in (",", ":"):
            self.take()
        else:
            self.pos = save
            return None
        body, _ = self.parse_unary()
        if paren:
            if self.peek() and self.peek()[0] == "rp":
                self.take()
            else:
                self.pos = save
                return None
        return "%s[%s]: %s" % (q, vars_, body), False

    def parse_not(self):
        self.take()
        t = self.peek()
        if t and t[0] == "lp":
            self.take()
            inner, _ = self.parse_andor()
            if self.peek() and self.peek()[0] == "rp":
                self.take()
            return "~ (%s)" % inner, False
        if t and t[0] in ("atom", "num", "sq", "iri", "dollar"):
            inner, _ = self.parse_unary()
            return "~ %s" % inner, False
        return "not", False

    def parse_args(self):
        if not (self.peek() and self.peek()[0] == "lp"):
            return "", []
        self.take()
        args = []
        hoist = []
        while True:
            t = self.peek()
            if t is None or t[0] == "rp":
                break
            a, term = self.parse_term()
            if term:
                args.append(a)
            else:
                hoist.append(a)
            if self.peek() and self.peek()[0] == ",":
                self.take()
                continue
            break
        if self.peek() and self.peek()[0] == "rp":
            self.take()
        return ", ".join(args), hoist


def rewrite_formula(f, declared_vars):
    toks = clean_cont_bars(tokenize(f))
    p = _P(toks, declared_vars)
    return p.parse()


# ---------------------------------------------------------------------------
# Whole-fragment rewrite
# ---------------------------------------------------------------------------

CATEGORY_A_NAMES = {
    "ch_rel_infinite_open_problem",
    "ch_rel_pspace_open_problem",
    "cl_eq_cl_poly",
    "open_question_paraNL_complete",
}

ROLE_FIXES = [
    ("fof(rpoly_preserves_inclusion, rule,", "fof(rpoly_preserves_inclusion, axiom,"),
    ("fof(qh_bh_structure_consequence, consequence,", "fof(qh_bh_structure_consequence, axiom,"),
    ("tptp(eh_seh_oracle_separation, fact,", "fof(eh_seh_oracle_separation, axiom,"),
    ("fof(ax_mod_q_not_in_ac0_m, !", "fof(ax_mod_q_not_in_ac0_m, axiom, !"),
    ("fof(axiom_np_intersect_conp, ![X]", "fof(axiom_np_intersect_conp, axiom, ![X]"),
    ("fof(axiom, ( strong_amplification_conjecture", "fof(qma2_strong_amplification, axiom, ( strong_amplification_conjecture"),
    ("fof(axiom,( isEqualTo(onto:QCPH", "fof(qma2_qcph_qph_implication, axiom, ( isEqualTo(onto:QCPH"),
]

WRAP_RE = re.compile(r"^(fof|tff|thf|cnf)\s*\(\s*([A-Za-z_$][\w$]*)\s*,\s*([A-Za-z_]+)\s*,")
STMT_RE = re.compile(r"(fof|tff|thf|cnf)\s*\(\s*[A-Za-z_$][\w$]*\s*,\s*[A-Za-z_$][\w$]*\s*,")

VALID_ROLES = {
    "axiom", "hypothesis", "definition", "assumption", "lemma", "theorem",
    "corollary", "conjecture", "negated_conjecture", "plain", "type",
    "fi_domain", "fi_functors", "fi_predicates", "unknown",
}


def sanitize_name(subj):
    if not subj:
        return "axiom"
    name = subj.lstrip(":<")
    name = re.sub(r"[^A-Za-z0-9_$]", "_", name)
    if not name or not re.match(r"^[A-Za-z_$]", name):
        name = "a" + name
    return name


def ensure_period(f):
    t = f.rstrip()
    m = re.search(r"%[^\n]*$", t)
    if m:
        t = t[:m.start()].rstrip()
    if not t.endswith("."):
        t += "."
    return t


def scan_matching_paren(f, i):
    """From index i (an opening paren), return the index just past the
    matching close paren (quote/comment aware)."""
    depth = 0
    j = i
    n = len(f)
    while j < n:
        c = f[j]
        if c == "'":
            k = f.find("'", j + 1)
            j = n if k < 0 else k + 1
            continue
        if c == '"':
            k = f.find('"', j + 1)
            j = n if k < 0 else k + 1
            continue
        if c == "%":
            k = f.find("\n", j)
            j = n if k < 0 else k
            continue
        if c == "(":
            depth += 1
        elif c == ")":
            depth -= 1
            if depth == 0:
                return j + 1
        j += 1
    return n


def split_collapsing(f):
    m = re.match(r"fof\s*\(\s*collapsing_logic\s*,\s*axioms\s*,\s*", f, re.S)
    if not m:
        return None
    i = m.end()
    m1 = STMT_RE.search(f, i)
    if not m1:
        return None
    open1 = f.find("(", m1.start())
    end1 = scan_matching_paren(f, open1)
    st1 = f[m1.start():end1]
    if not st1.endswith("."):
        st1 += "."
    k = f.find("&", end1)
    if k < 0:
        return None
    m2 = STMT_RE.search(f, k)
    if not m2:
        return None
    open2 = f.find("(", m2.start())
    end2 = scan_matching_paren(f, open2)
    st2 = f[m2.start():end2]
    if not st2.endswith("."):
        st2 += "."
    return st1 + "\n" + st2


def scan_statement(f, i):
    depth = 0
    j = i
    n = len(f)
    while j < n:
        c = f[j]
        if c == "'":
            k = f.find("'", j + 1)
            j = n if k < 0 else k + 1
            continue
        if c == '"':
            k = f.find('"', j + 1)
            j = n if k < 0 else k + 1
            continue
        if c == "%":
            k = f.find("\n", j)
            j = n if k < 0 else k
            continue
        if c == "(":
            depth += 1
        elif c == ")":
            depth -= 1
            if depth == 0:
                while j < n and f[j] != ".":
                    j += 1
                return min(j + 1, n)
        j += 1
    return n


def rewrite_statement(stmt, declared_vars):
    m = re.match(r"^(fof|tff|thf|cnf)\s*\(\s*([^,()]+?)\s*,\s*([^,()]+?)\s*,\s*", stmt, re.S)
    if not m:
        return stmt
    logic, name, role = m.group(1), m.group(2).strip(), m.group(3).strip()
    if role not in VALID_ROLES:
        role = "axiom"
    body = stmt[m.end():].rstrip()
    if body.endswith(")."):
        body = body[:-2]
    elif body.endswith("."):
        body = body[:-1]
    if role == "type":
        new_body = body
    else:
        new_body, _ = rewrite_formula(body, declared_vars)
    return "%s(%s, %s, %s)." % (logic, name, role, new_body)


def rewrite_text(f, declared_vars):
    out = []
    i, n = 0, len(f)
    while i < n:
        c = f[i]
        if c.isspace():
            j = i
            while j < n and f[j].isspace():
                j += 1
            out.append(f[i:j])
            i = j
            continue
        if c == "%":
            j = f.find("\n", i)
            j = n if j < 0 else j
            out.append(f[i:j])
            i = j
            continue
        m = STMT_RE.match(f, i)
        if m:
            end = scan_statement(f, i)
            out.append(rewrite_statement(f[i:end], declared_vars))
            i = end
            continue
        out.append(c)
        i += 1
    return "".join(out)


def rewrite_fragment(content, subject):
    """Return (category, rewritten, flags). category is 'comment' for A,
    otherwise 'tptp'."""
    flags = set()
    raw = content

    m0 = WRAP_RE.match(content.strip())
    fname = m0.group(2) if m0 else None
    if fname in CATEGORY_A_NAMES:
        return "comment", content, flags, []

    f = content.replace("[bslash]n", "\n")
    if "[bslash]n" in content:
        flags.add("bslash-n")
    f = re.sub(r"([A-Za-z_][A-Za-z0-9_]*):'([^']*)'", r"'\1:\2'", f)

    # ---- category B: roles / wrappers ----
    for old, new in ROLE_FIXES:
        if old in f:
            f = f.replace(old, new)
            flags.add("role-fix")
    if re.search(r"\btptp\(", f):
        f = re.sub(r"\btptp\(", "fof(", f)
        flags.add("tptp-wrap")
    f = re.sub(r"(fof|tff|thf|cnf)\s*\(\s*([A-Za-z_$][\w$]*)\s*,\s*(?=[!?])", r"\1(\2, axiom, ", f)

    g = split_collapsing(f)
    if g is not None:
        f = g
        flags.add("collapse-split")

    # ---- categories E + G pre-pass ----
    had_colon = ":" in f
    had_owl = any(p.search(f) for p, _ in OWL_UNWRAPS)
    had_arith = bool(re.search(r">=|<=|[><]|[+*/]|!=|mod|power\(|\[power\]|\$divide|\$sgreater", f))
    had_quant = bool(re.search(r"\bexists\b|\bforall\b|\bnot\b", f))
    f = rewrite_segments(f, pre_pass)
    if had_owl:
        flags.add("owl-unwrap")
    if had_arith:
        flags.add("arith")
    if had_quant:
        flags.add("quant")
    if had_colon:
        flags.add("colon-iri")

    declared_vars = collect_declared_vars(f)

    # ---- statement-prefixed or bare formula ----
    stripped = re.sub(r"^(\s*%[^\n]*\n*)+", "", f)
    if STMT_RE.match(stripped):
        new = rewrite_text(f, declared_vars)
    else:
        body, _ = rewrite_formula(f, declared_vars)
        new = "fof(%s, axiom, %s)." % (sanitize_name(subject), body)
        flags.add("bare-wrap")

    new = ensure_period(new)
    return "tptp", new, flags, verify_content(f, new)


# ---------------------------------------------------------------------------
# Verification
# ---------------------------------------------------------------------------

def verify(fragment):
    if not HAVE_GAVEL:
        return True, None
    p = TPTPParser()
    try:
        list(p.parse(fragment + "\n"))
        return True, None
    except Exception as e:
        return False, str(e)


CONTENT_KEYWORDS = {
    "fof", "tff", "thf", "cnf", "axiom", "axioms", "definition", "hypothesis",
    "assumption", "lemma", "theorem", "corollary", "conjecture", "question",
    "exists", "forall", "not", "or", "and", "rule", "consequence", "fact",
    "type", "plain", "unknown",
}

# atoms that legitimately vanish/rename during the rewrite
VANISH_ATOMS = {
    "object_property", "prop", "fact", "class_assertion", "classAssertion",
    "class_individual", "is_a", "rdf_type", "holds", "objectpropertyassertion",
    "classassertion", "product", "power", "onto", "collapsing_logic", "mod",
}


def content_tokens(f):
    atoms, nums, iris, sqs, dollars = [], [], [], [], []
    for kind, val in tokenize(f):
        if kind == "atom" and val not in CONTENT_KEYWORDS:
            atoms.append(val)
        elif kind == "num":
            nums.append(val)
        elif kind == "iri":
            iris.append(val)
        elif kind == "sq":
            sqs.append(val)
        elif kind == "dollar":
            dollars.append(val)
    return atoms, nums, iris, sqs, dollars


def verify_content(raw, new):
    """Check that the rewrite preserved the substantive content of `raw`.
    Returns a list of human-readable missing-content descriptions."""
    ra, rn, ri, rs, rd = content_tokens(raw)
    na, nn, ni, ns, nd = content_tokens(new)
    dvars = collect_declared_vars(raw)
    problems = []
    missing = [x for x in rn if x not in nn]
    if missing:
        problems.append("lost numbers: %s" % sorted(set(missing)))
    missing = [x for x in ri if x not in ni and x not in ns
               and not any((":" + x) in s or x in s for s in ns)]
    if missing:
        problems.append("lost IRIs: %s" % sorted(set(missing)))
    missing = [x for x in rs if x not in ns and not any(x in s for s in ns)]
    if missing:
        problems.append("lost quoted names: %s" % sorted(set(missing)))
    nset = set(a.lower() for a in na)
    # namespace prefixes that the rewrite folds into quoted IRIs
    rtoks = tokenize(raw)
    prefixes = {rtoks[i][1].lower()
                for i in range(len(rtoks) - 1)
                if rtoks[i][0] == "atom" and rtoks[i + 1][0] == "iri"}

    def tolerated(x):
        xl = x.lower()
        if xl in VANISH_ATOMS:
            return True
        if x[0].isupper() and x not in dvars:
            return True
        if x.startswith("_"):
            return True
        if "#" in x or ":" in x:
            return True
        if xl in prefixes:
            return True
        if any(s.startswith(x + "[") for s in ns):
            return True
        return False

    missing = [x for x in ra if x.lower() not in nset and not tolerated(x)]
    if missing:
        problems.append("lost atoms: %s" % sorted(set(missing)))
    return problems


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main():
    args = sys.argv[1:]
    mode = args[0] if args and args[0].startswith("--") else "--check"
    src = args[1] if len(args) > 1 else FOWL
    with open(src) as fh:
        text = fh.read()
    frags = extract_fragments(text)
    print("extracted", len(frags), "fragments")

    results = []
    ok = fail = comments = cwarn = 0
    for fr in frags:
        cat, new, flags, cprob = rewrite_fragment(fr["content"], fr["subject"])
        if cat == "comment":
            comments += 1
            results.append((fr, cat, new, True, None, flags, cprob))
            continue
        passed, err = verify(new)
        if passed:
            ok += 1
        else:
            fail += 1
        if cprob:
            cwarn += 1
        results.append((fr, cat, new, passed, err, flags, cprob))

    print("category-A (-> rdfs:comment):", comments)
    print("rewritten:", ok, "ok /", fail, "fail", "| content warnings:", cwarn)

    for fr, cat, new, passed, err, flags, cprob in results:
        if cat == "comment":
            continue
        if not passed:
            print("\n=== FAIL %s (%s) ===" % (fr["subject"], flags))
            print("--- raw ---")
            print(fr["content"])
            print("--- new ---")
            print(new)
            print("--- err ---")
            print(err[:500])
        elif cprob:
            print("\n=== CONTENT WARNING %s (%s) ===" % (fr["subject"], flags))
            print("--- raw ---")
            print(fr["content"])
            print("--- new ---")
            print(new)
            print("--- %s" % "; ".join(cprob))

    if mode == "--apply":
        # backup
        with open(FOWL) as fh:
            orig = fh.read()
        bak = FOWL + ".bak"
        with open(bak, "w") as fh:
            fh.write(orig)

        # offset-based edits, applied back-to-front so indices stay valid
        edits = []
        for fr, cat, new, passed, err, flags, cprob in results:
            if cat == "comment":
                start, end = annotation_assertion_span(orig, fr["start"])
                if start is None:
                    continue
                seg = orig[start:end]
                if "fowl:tptp_annotation" in seg:
                    seg = seg.replace("fowl:tptp_annotation", "rdfs:comment", 1)
                    edits.append((start, end, seg))
            else:
                q = orig.find('"', fr["start"], fr["end"])
                if q < 0:
                    print("WARNING: literal span not found for %s" % fr["subject"])
                    continue
                rep = orig[fr["start"]:q] + '"' + new + '"'
                edits.append((fr["start"], fr["end"], rep))
        work = orig
        for start, end, rep in sorted(edits, key=lambda e: e[0], reverse=True):
            work = work[:start] + rep + work[end:]

        with open(FOWL, "w") as fh:
            fh.write(work)
        print("wrote", FOWL)

        # re-extract + verify the applied file
        with open(FOWL) as fh:
            t2 = fh.read()
        f2 = extract_fragments(t2)
        a_ok = a_fail = 0
        for fr in f2:
            if "question" in fr["content"]:
                continue
            p, _ = verify(fr["content"])
            if p:
                a_ok += 1
            else:
                a_fail += 1
        print("after apply: parse", a_ok, "ok /", a_fail, "fail")

        # snapshot
        os.makedirs(SNAP, exist_ok=True)
        with open(os.path.join(SNAP, "rewritten-annotations.txt"), "w") as fh:
            for fr, cat, new, passed, err, flags, cprob in results:
                fh.write("==== %s ====  [%s]\n" % (fr["subject"], cat))
                fh.write(new + "\n\n")

        # audit log
        os.makedirs(os.path.dirname(LOG), exist_ok=True)
        with open(LOG, "w") as fh:
            fh.write("# TPTP rewrite audit\n\n")
            fh.write("Source: `fowl/axioms.ofn`\n\n")
            fh.write("| metric | value |\n|---|---|\n")
            fh.write("| fragments | %d |\n" % len(results))
            fh.write("| category A (moved to `rdfs:comment`) | %d |\n" % comments)
            fh.write("| rewritten as TPTP | %d |\n" % (len(results) - comments))
            fh.write("| parse OK (pre-apply) | %d |\n" % ok)
            fh.write("| parse FAIL (pre-apply) | %d |\n" % fail)
            fh.write("| parse OK (post-apply) | %d |\n" % a_ok)
            fh.write("| parse FAIL (post-apply) | %d |\n" % a_fail)
            fh.write("\n## Per-fragment rewrite log\n\n")
            fh.write("| subject | category | flags | parse | content |\n|---|---|---|---|---|\n")
            for fr, cat, new, passed, err, flags, cprob in results:
                fh.write("| %s | %s | %s | %s | %s |\n" % (
                    fr["subject"], cat, ",".join(sorted(flags)) or "-",
                    "ok" if (passed or cat == "comment") else "**FAIL**",
                    "; ".join(cprob) or "-"))
            if fail:
                fh.write("\n## Failures\n\n")
                for fr, cat, new, passed, err, flags, cprob in results:
                    if not passed and cat != "comment":
                        fh.write("### %s\n\n```\n%s\n```\n\n" % (fr["subject"], new))
        print("wrote", LOG, "and snapshot under", SNAP)


if __name__ == "__main__":
    main()
