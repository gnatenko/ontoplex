#!/usr/bin/env python3
"""Translate fowl/schema.ofn, axioms.ofn and the formulas of the entries into a single TPTP file without using gavel.

OWL-side axioms are translated to `fof(...)` statements with case-preserving,
quoted local names (e.g. `:P/log` -> `'P/log'`, `<https://ontoplex.org/AM^cc>`
-> `'AM^cc'`).  The fowl:tptp_annotation fragments are emitted verbatim after
normalising entity references to their OWL-side local names:

    'ontoplex#X'  'ontoplex:X'  'ontoplex/X'  '<ontoplex/X>'
    bare ontoplex_X  bare ontoplex:X / ontoplex#X

all map to `'<target>'` where target = ALIAS.get(X, X).  The curated aliases
fix mangled spellings (ontoplex_P_slash_log -> 'P/log', ontoplex_AM_cc ->
'AM^cc', ...).  Statement names are kept as-is and disambiguated with _2, _3,
... where the corpus repeats them (e.g. five statements named `fact`).

Output: tptp/axioms.tptp (gavel's file is preserved as backups/axioms.tptp.gavel).
Validation: the whole file is re-parsed with gavel's stock TPTPParser when gavel
is installed; without gavel the check is skipped and the translation proceeds.
"""
import re
import sys
import os
import collections

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FOWL_DIR = os.path.join(ROOT, "fowl")
SHARED = [os.path.join(FOWL_DIR, n) for n in ("schema.ofn", "axioms.ofn")]
ENTRIES = os.path.join(FOWL_DIR, "data", "zoo-entries")
OUT = os.path.join(ROOT, "tptp", "axioms.tptp")

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from rewrite_fragments import (extract_fragments, find_matching_paren,
                               scan_statement, STMT_RE)

# Curated bare-atom aliases (user-approved).  Maps the mangled spelling found
# in the corpus to the OWL-side local name (or the Zoo-notation display name).
ALIAS = {
    "cl": "CL",
    "P_slash_log": "P/log",
    "Class_Relative": "Class.Relative",
    "P_poly": "P/poly",
    "log": "Log",
    "poly": "Poly",
    "FBQP": "FBQP",
    "PLS": "PLS",
    "SAT": "SAT",
    "AM_cc": "AM^cc",
    "coAM_cc": "coAM^cc",
    "AM_cc_cap_coAM_cc": "AM^cc_cap_coAM^cc",
}


def ref_target(local):
    return ALIAS.get(local, local)


def local(name):
    """Bare local name of an entity ref (:X or <IRI>)."""
    m = re.match(r":(.+)$", name)
    if m:
        return m.group(1)
    m = re.match(r"<([^>]*)>$", name)
    if m:
        loc = m.group(1).split("/")[-1].split("#")[-1]
        return loc or m.group(1)
    return name


def Q(name):
    return "'%s'" % local(name)


def normalize_refs(text, report=None):
    """Rewrite all ontoplex reference spellings to their quoted local name."""
    def repl(m):
        t = ref_target(m.group(1))
        if report is not None:
            report[("aliased", m.group(1)) if m.group(1) in ALIAS else ("ref", m.group(1))] += 1
        return "'%s'" % t

    text = re.sub(r"'<ontoplex/([^']+)>'", repl, text)
    text = re.sub(r"'ontoplex[:#/]([^']+)'", repl, text)
    text = re.sub(r"\bontoplex[:#]([A-Za-z0-9_]+)", repl, text)
    text = re.sub(r"\bontoplex_([A-Za-z0-9_]+)", repl, text)
    return text


# ---------------------------------------------------------------------------
# Mechanical formula normalization
#
# The corpus's annotation fragments are authored as plain FOL but mix TFF-style
# syntax (tff/thf wrappers, `:Sort`-annotated variables, `$`-prefixed arithmetic
# functors, unquoted numeric literals) that Vampire rejects when type inference
# meets mixed sorts.  These rewrites are purely syntactic: they lower every
# statement to untyped FOF while preserving structure.
# ---------------------------------------------------------------------------

SYM = {
    "$greater": "greater", "$less": "less", "$greatereq": "greatereq",
    "$lesseq": "lesseq", "$sum": "sum", "$product": "product",
    "$quotient": "quotient", "$difference": "difference",
    "$power": "power", "$ceiling": "ceiling", "$remainder_e": "remainder_e",
}


def split_segments(text):
    """Split text into (code=True, chunk) segments outside of '...' strings."""
    segs = []
    i, n = 0, len(text)
    while i < n:
        c = text[i]
        if c == "'":
            j = text.find("'", i + 1)
            if j < 0:
                segs.append((False, text[i:]))
                break
            segs.append((False, text[i:j + 1]))
            i = j + 1
        elif c == "%":
            segs.append((False, text[i:]))
            break
        else:
            j = i
            while j < n and text[j] not in "'%":
                j += 1
            segs.append((True, text[i:j]))
            i = j
    return segs


def quote_aware_sub(text, pat, repl):
    out = []
    for code, part in split_segments(text):
        out.append(pat.sub(repl, part) if code else part)
    return "".join(out)


def normalize_formula(seg):
    """Lower one annotation statement to untyped FOF that Vampire can parse."""
    if re.match(r"^(fof|tff|thf|cnf)\(\s*[^,]+,\s*type\s*,", seg):
        return "% " + seg
    seg = re.sub(r"^thf\(", "fof(", seg)
    seg = re.sub(r"^tff\(", "fof(", seg)
    sort = re.compile(r":[A-Za-z_$][A-Za-z0-9_$]*")
    seg = quote_aware_sub(seg, sort, lambda m: "")
    for k, v in SYM.items():
        seg = seg.replace(k, v)
    num = re.compile(r"(?<![A-Za-z0-9_'])([0-9]+(?:\.[0-9]+)?)(?![A-Za-z0-9_])")
    seg = quote_aware_sub(seg, num, lambda m: "'%s'" % m.group(1))
    return seg


# ---------------------------------------------------------------------------
# OWL-side parsing (functional-style OFN: whitespace-separated arguments)
# ---------------------------------------------------------------------------

def split_terms(text):
    """Split the inside of a functional-style construct into raw top-level
    terms (:X, <IRI>, or KW(...))."""
    terms = []
    i, n = 0, len(text)
    while i < n:
        while i < n and text[i].isspace():
            i += 1
        if i >= n:
            break
        if text[i] == "(":
            j = find_matching_paren(text, i)
            terms.append(text[i:j + 1])
            i = j + 1
            continue
        j = i
        depth = 0
        while j < n:
            c = text[j]
            if c == "(":
                depth += 1
            elif c == ")":
                if depth == 0:
                    break
                depth -= 1
            elif c.isspace() and depth == 0:
                break
            j += 1
        terms.append(text[i:j])
        i = j
    return terms


def parse_construct(item):
    o = item.find("(")
    j = find_matching_paren(item, o)
    return item[:o].strip(), split_terms(item[o + 1:j])


def top_items(body):
    """Yield the top-level constructs of the ontology body."""
    items = []
    i, n = 0, len(body)
    while i < n:
        while i < n and body[i].isspace():
            i += 1
        if i >= n:
            break
        if body[i] == "#":
            j = body.find("\n", i)
            i = n if j < 0 else j
            continue
        o = body.find("(", i)
        if o < 0:
            items.append(body[i:])
            break
        j = find_matching_paren(body, o)
        items.append(body[i:j + 1])
        i = j + 1
    return items


# ---------------------------------------------------------------------------
# OWL axiom -> FOL bodies
# ---------------------------------------------------------------------------

def chain_body(rels, super_q):
    n = len(rels)
    W = ["X0"] + ["X%d" % (i + 1) for i in range(1, n)] + ["X1"]
    conj = []
    for k in range(n):
        term, inv = rels[k]
        a, b = W[k], W[k + 1]
        if inv:
            a, b = b, a
        conj.append("'%s'(%s,%s)" % (local(term), a, b))
    joined = "&".join(conj)
    if n == 1:
        return "![X0,X1]:(%s=>'%s'(X0,X1))" % (joined, super_q)
    qvars = ",".join("X%d" % i for i in range(2, n + 1))
    return "![X0,X1]:(?[%s]:(%s)=>'%s'(X0,X1))" % (qvars, joined, super_q)


def translate(item):
    """Return a list of FOL body strings for an OWL axiom construct."""
    kw, args = parse_construct(item)
    args = [a for a in args if not a.startswith("Annotation(")]
    if kw == "SubClassOf":
        return ["![X0]:(%s(X0)=>%s(X0))" % (Q(args[0]), Q(args[1]))]
    if kw == "DisjointClasses":
        out = []
        for i in range(len(args)):
            for j in range(i + 1, len(args)):
                out.append("![X0]:~(%s(X0)&%s(X0))" % (Q(args[i]), Q(args[j])))
        return out
    if kw == "ObjectPropertyDomain":
        r = Q(args[0])
        c = args[1]
        if c.startswith("ObjectUnionOf("):
            inner = c[len("ObjectUnionOf("):-1].strip()
            union = "|".join("%s(X0)" % Q(x) for x in split_terms(inner))
            return ["![X0,X1]:(%s(X0,X1)=>(%s))" % (r, union)]
        return ["![X0,X1]:(%s(X0,X1)=>%s(X0))" % (r, Q(c))]
    if kw == "ObjectPropertyRange":
        r = Q(args[0])
        c = args[1]
        if c.startswith("ObjectUnionOf("):
            inner = c[len("ObjectUnionOf("):-1].strip()
            union = "|".join("%s(X1)" % Q(x) for x in split_terms(inner))
            return ["![X0,X1]:(%s(X0,X1)=>(%s))" % (r, union)]
        return ["![X0,X1]:(%s(X0,X1)=>%s(X1))" % (r, Q(c))]
    if kw == "FunctionalObjectProperty":
        r = Q(args[0])
        return ["![X0,X1,X2]:((%s(X0,X1)&%s(X0,X2))=>(X1=X2))" % (r, r)]
    if kw == "InverseFunctionalObjectProperty":
        r = Q(args[0])
        return ["![X0,X1,X2]:((%s(X1,X0)&%s(X2,X0))=>(X1=X2))" % (r, r)]
    if kw == "TransitiveObjectProperty":
        r = Q(args[0])
        return ["![X0,X1,X2]:((%s(X0,X1)&%s(X1,X2))=>%s(X0,X2))" % (r, r, r)]
    if kw == "SymmetricObjectProperty":
        r = Q(args[0])
        return ["![X0,X1]:(%s(X0,X1)=>%s(X1,X0))" % (r, r)]
    if kw == "AsymmetricObjectProperty":
        r = Q(args[0])
        return ["![X0,X1]:~(%s(X0,X1)&%s(X1,X0))" % (r, r)]
    if kw == "IrreflexiveObjectProperty":
        return ["![X0]:~%s(X0,X0)" % Q(args[0])]
    if kw == "SubObjectPropertyOf":
        assert len(args) == 2, "SubObjectPropertyOf arity: %d" % len(args)
        head, super_term = args[0], args[1]
        if head.startswith("ObjectPropertyChain("):
            inner = head[len("ObjectPropertyChain("):-1].strip()
            rels = []
            for t in split_terms(inner):
                if t.startswith("ObjectInverseOf("):
                    name = t[len("ObjectInverseOf("):-1].strip()
                    rels.append((name, True))
                else:
                    rels.append((t, False))
            return [chain_body(rels, local(super_term))]
        if super_term.startswith("ObjectInverseOf("):
            inv = super_term[len("ObjectInverseOf("):-1].strip()
            return ["![X0,X1]:(%s(X0,X1)=>%s(X1,X0))" % (Q(head), Q(inv))]
        return ["![X0,X1]:(%s(X0,X1)=>%s(X0,X1))" % (Q(head), Q(super_term))]
    if kw in ("ObjectPropertyAssertion", "NegativeObjectPropertyAssertion"):
        neg = "~" if kw.startswith("Negative") else ""
        return ["%s%s(%s,%s)" % (neg, Q(args[0]), Q(args[1]), Q(args[2]))]
    if kw == "ClassAssertion":
        return ["%s(%s)" % (Q(args[0]), Q(args[1]))]
    raise ValueError("unhandled construct: " + kw)


# ---------------------------------------------------------------------------
# Annotation side: comment-aware statement splitting
# ---------------------------------------------------------------------------

def fragment_lines(content):
    """Yield ('comment', ...) / ('stmt', ...) / ('raw', ...) chunks."""
    i, n = 0, len(content)
    while i < n:
        c = content[i]
        if c.isspace():
            while i < n and content[i].isspace():
                i += 1
            continue
        if c == "%":
            j = content.find("\n", i)
            j = n if j < 0 else j
            yield ("comment", content[i:j])
            i = j
            continue
        if STMT_RE.match(content, i):
            end = scan_statement(content, i)
            yield ("stmt", content[i:end])
            i = end
            continue
        j = i
        while j < n and not content[j].isspace() and content[j] != "%":
            j += 1
        yield ("raw", content[i:j])
        i = j


# ---------------------------------------------------------------------------
# Build
# ---------------------------------------------------------------------------

def build(fowl_text):
    k = fowl_text.find("Ontology(")
    o = fowl_text.find("(", k)
    j = find_matching_paren(fowl_text, o)
    body = fowl_text[o + 1:j]

    declared = {"Class": set(), "ObjectProperty": set(), "NamedIndividual": set()}
    owl_lines = []
    n_owl = 0
    ref_report = collections.Counter()

    for item in top_items(body):
        if item.startswith("Declaration("):
            kw, args = parse_construct(item)
            if len(args) == 1:
                dkw, dargs = parse_construct(args[0])
                if dkw in declared and len(dargs) == 1:
                    declared[dkw].add(local(dargs[0]))
            continue
        if item.startswith("Annotation(") or item.startswith("AnnotationAssertion("):
            continue
        for b in translate(item):
            owl_lines.append("%% %s" % re.sub(r"\s+", " ", item))
            owl_lines.append("fof(axiom%d,axiom,(%s))." % (n_owl, b))
            n_owl += 1

    ann_lines = []
    ann_stmts = []
    used = collections.Counter()
    n_statements = 0
    n_fragments = 0
    for fr in extract_fragments(fowl_text):
        n_fragments += 1
        ann_lines.append("")
        ann_lines.append("%% --- subject %s ---" % (fr["subject"] or "(ontology)"))
        for kind, seg in fragment_lines(fr["content"]):
            if kind == "comment":
                ann_lines.append(seg)
                continue
            if kind == "raw":
                ann_lines.append(seg)
                continue
            seg = normalize_refs(seg, ref_report)
            m = re.match(r"^(fof|tff|thf|cnf)\s*\(\s*([A-Za-z_$][\w$]*)\s*,", seg)
            if m:
                base = m.group(2)
                used[base] += 1
                if used[base] > 1:
                    base = "%s_%d" % (base, used[base])
                name = base
                if not re.match(r"^[a-z]", base):
                    name = "'%s'" % base
                seg = seg[:m.start(2)] + name + seg[m.end(2):]
            if not seg.rstrip().endswith("."):
                seg = seg.rstrip() + "."
            seg = normalize_formula(seg)
            ann_lines.append(seg)
            ann_stmts.append((fr["subject"], seg))
            n_statements += 1

    header = [
        "%% TPTP file generated by translator/fowl_to_tptp.py from fowl/schema.ofn, axioms.ofn and the entries",
        "%% OWL-side axioms: %d statements; annotation fragments: %d statements" % (n_owl, n_statements),
        "",
    ]
    return ("\n".join(header + owl_lines + ann_lines) + "\n",
            declared, ref_report, n_owl, n_statements, n_fragments, ann_stmts)


# ---------------------------------------------------------------------------
# Validation + report
# ---------------------------------------------------------------------------

def validate(full_text):
    try:
        from gavel.dialects.tptp.parser import TPTPParser
    except ImportError:
        return True, "skipped (gavel TPTPParser not installed)"
    p = TPTPParser()
    try:
        return True, len(list(p.parse(full_text)))
    except Exception as e:
        return False, str(e)


def locate_failure(full_text):
    """Find the first statement that gavel's parser rejects."""
    try:
        from gavel.dialects.tptp.parser import TPTPParser
    except ImportError:
        return ""
    p = TPTPParser()
    buff = []
    for line in full_text.split("\n"):
        buff.append(line)
        try:
            list(p.parse("\n".join(buff)))
            buff = []
        except Exception:
            continue
    return "\n".join(buff[-8:])


def annotation_vocabulary(ann_stmts):
    """Quoted predicates and bare (unquoted) predicates used as functors in
    the emitted annotation statements (comments stripped)."""
    quoted_preds = set()
    bare_preds = set()
    for _, seg in ann_stmts:
        code = re.sub(r"%[^\n]*", "", seg)
        quoted_preds.update(re.findall(r"'([^']+)'\s*\(", code))
        bare_preds.update(re.findall(r"\b([a-z][a-zA-Z0-9_]*)\s*\(", code))
    bare_preds -= {
        "fof", "tff", "thf", "cnf", "exists", "forall", "and", "or", "not",
        "axiom", "hypothesis", "theorem", "definition", "type", "if", "then",
        "else", "mod",
    }
    bare_preds = {p for p in bare_preds if not p.startswith("$")}
    return quoted_preds, bare_preds


def report(declared, ref_report, owl_n, ann_n, frag_n, ann_stmts,
           parse_ok, parse_info):
    prop = declared["ObjectProperty"]
    classes = declared["Class"]
    indiv = declared["NamedIndividual"]
    owl_preds = prop | classes

    quoted_preds, bare_preds = annotation_vocabulary(ann_stmts)
    print("== OWL side ==")
    print("axioms emitted:", owl_n, "| classes:", len(classes),
          "| object properties:", len(prop), "| individuals:", len(indiv))
    print("== annotations ==")
    print("fragments: %d | statements: %d" % (frag_n, ann_n))
    al = {k[1]: v for k, v in ref_report.items() if k[0] == "aliased"}
    rf = sum(v for k, v in ref_report.items() if k[0] == "ref")
    print("ref rewrites: %d refs (%d through curated aliases %s)"
          % (sum(ref_report.values()), sum(al.values()),
             sorted(al) if al else "-"))
    print("== validation ==")
    if parse_ok and isinstance(parse_info, int):
        print("gavel TPTPParser: OK (%d formulas)" % parse_info)
    elif parse_ok:
        print("gavel TPTPParser:", parse_info)
    else:
        print("gavel TPTPParser: FAIL -- " + str(parse_info)[:300])
    print("== cross-check ==")
    undec = sorted(p for p in quoted_preds if p not in owl_preds)
    print("quoted predicates not declared in OWL (%d): %s"
          % (len(undec), ", ".join(undec)))
    undec_bare = sorted(p for p in bare_preds if p not in owl_preds)
    print("bare predicates not declared in OWL (%d): %s"
          % (len(undec_bare), ", ".join(undec_bare)))
    consts = sorted({c for _, s in ann_stmts
                     for c in re.findall(r"'([^']+)'", re.sub(r"%[^\n]*", "", s))
                     if c not in quoted_preds})
    und_consts = [c for c in consts if c not in owl_preds and c not in indiv]
    print("annotation-only constants (%d): %s" % (len(und_consts),
          ", ".join(und_consts[:50]) + (" ..." if len(und_consts) > 50 else "")))


def ontology_body(text):
    o = text.find("(", re.search(r"^\s*Ontology\s*\(", text, re.M).start())
    return re.sub(r"^\s*(<[^>]*>\s*){1,2}", "", text[o + 1:find_matching_paren(text, o)])


def read_sources():
    """Vocabulary, general laws, and the formulas and declarations of the entries, as one text."""
    out = []
    for path in SHARED:
        with open(path, encoding="utf-8") as fh:
            out.append(ontology_body(fh.read()))
    for name in sorted(os.listdir(ENTRIES)):
        if name.endswith(".ofn"):
            with open(os.path.join(ENTRIES, name), encoding="utf-8") as fh:
                for item in top_items(ontology_body(fh.read())):
                    if item.startswith("Declaration(") or (
                            item.startswith("AnnotationAssertion(") and "tptp_annotation" in item):
                        out.append(item)
    return "Ontology(\n" + "\n".join(out) + "\n)\n"


def main():
    fowl_text = read_sources()
    full, declared, ref_report, owl_n, ann_n, frag_n, ann_stmts = build(fowl_text)

    with open(OUT, "w") as fh:
        fh.write(full)
    print("wrote", OUT)

    parse_ok, parse_info = validate(full)
    if not parse_ok:
        print("--- failing region ---")
        print(locate_failure(full))
        sys.exit(1)

    report(declared, ref_report, owl_n, ann_n, frag_n, ann_stmts, parse_ok,
           parse_info)


if __name__ == "__main__":
    main()
