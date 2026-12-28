#!/usr/bin/env python3
"""Ask the ontology simple questions. It needs only Python 3.

    ask.py above BQP                 classes that contain BQP, the closest ones first
    ask.py below BQP                 classes that BQP contains
    ask.py compare BPP NP            everything known about two classes
    ask.py why BQP PP                a proof of BQP in PP from asserted facts, with references
    ask.py separations NL            classes that NL is known to differ from by a non-inclusion
    ask.py complete NP               complete problems, with the kind of reduction
    ask.py suppose NP in BPP         what follows from an extra inclusion
    ask.py suppose NP not-in P       what follows from an extra non-inclusion
    ask.py open BQP                  open, conjectured and conditional statements about a class
    ask.py check                     look for contradictions
    ask.py facts NP BPP PH           the asserted relations between the named individuals, in TPTP

The program reads fowl/ and derives everything that follows from the relations of the entries
by the laws in schema.ofn and axioms.ofn that are listed under RULES below. It is not a full
reasoner: it ignores the other first-order formulas, for instance conditional statements. "Not known" means
that this program does not derive the answer, not that the question is open. Lists leave out classes with an
oracle, such as P^NP, unless the option --oracles is given.
"""
import collections
import glob
import heapq
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FOWL = os.path.join(ROOT, 'fowl')
SUB, NOT, EQ, STRICT, MEM = 'isSubClassOf', 'isNotSubClassOf', 'isEqualTo', 'isStrictSubClassOf', 'isMemberOf'
ORACLES = False                 # list classes with an oracle?
TOKEN = re.compile(r'"(?:[^"\\]|\\.)*"|<[^>]*>|#[^\n]*|[()]|[^\s()"<]+')


def short(name):
    return re.sub(r'^(:|<https://ontoplex\.org/)|>$', '', name)


def statements(text):
    """The statements of an .ofn file as nested lists."""
    stack, out = [], []
    last = None
    for m in TOKEN.finditer(text):
        t = m.group()
        if t[0] == '#':
            continue
        if t == '(':
            node = [last]
            if stack:
                stack[-1][-1] = node
            stack.append(node)
        elif t == ')':
            node = stack.pop()
            if len(stack) == 1:
                out.append(node)
        elif stack:
            stack[-1].append(t)
        last = t
    return out


class Ontology:
    def __init__(self, extra=()):
        self.why_ = {}              # the first derivation of each relation
        self.ways = collections.defaultdict(list)     # all derivations that are not steps along inclusions
        self.out = collections.defaultdict(lambda: collections.defaultdict(set))
        self.inc = collections.defaultdict(lambda: collections.defaultdict(set))
        self.queue = collections.deque()
        self.overs, self.weight, self.tables = {}, {}, {}
        self.used = collections.defaultdict(set)      # the entries that mention a name
        self.types, self.label = collections.defaultdict(set), {}
        self.claims, self.source, self.facts, self.names = collections.defaultdict(dict), {}, [], {}
        self.rules()
        for path in [os.path.join(FOWL, 'axioms.ofn')] + sorted(glob.glob(os.path.join(FOWL, 'data', 'zoo-entries', '*.ofn'))):
            self.load(path)
        for a in list(self.types):
            for t in list(self.types[a]):
                self.types[a] |= self.supertypes(t)
        for r, a, b in extra:
            self.add(r, a, b, 'assumption')
        for r, a, b in self.facts:
            self.add(r, a, b, None)
        self.run()

    # ---- reading ----
    def rules(self):
        """RULES. From the files: sub-relations, inverses, symmetry, transitivity, OWL chains of relations, and the laws from
        definition nodes to the short definitions. In code (they are first-order formulas in axioms.ofn): mutual inclusion
        is equality; complements preserve inclusion and are unique; the laws of hierarchies; logarithmic advice is
        weaker than polynomial advice; a problem that is hard for a class is hard for its subclasses."""
        text = ''.join(open(os.path.join(FOWL, f), encoding='utf-8').read() + '\n' for f in ('schema.ofn', 'axioms.ofn'))
        rows = lambda p: re.findall('^' + p, text, re.M)
        self.sup, self.inverse = collections.defaultdict(list), collections.defaultdict(list)
        for a, b in rows(r'SubObjectPropertyOf\(:([^\s()]+) :([^\s()]+)\)'):
            self.sup[a].append(b)
        for a, b in rows(r'SubObjectPropertyOf\(:([^\s()]+) ObjectInverseOf\(:([^\s()]+)\)\)'):
            self.inverse[a].append(b)
        self.symmetric = set(rows(r'SymmetricObjectProperty\(:([^\s()]+)\)'))
        chains = [([(t, 0), (t, 0)], t) for t in rows(r'TransitiveObjectProperty\(:([^\s()]+)\)')]
        for body, head in rows(r'SubObjectPropertyOf\(ObjectPropertyChain\((.*)\) :([^\s()]+)\)'):
            chains.append(([(a or b, 1 if a else 0) for a, b in re.findall(r'ObjectInverseOf\(:([^\s()]+)\)|:([^\s()]+)', body)], head))
        for h in set(self.sup) | set(self.inverse):
            if h.startswith('isHardFor') and not any(c[1] == h for c in chains):
                chains.append(([(h, 0), (SUB, 1)], h))
        self.chains = collections.defaultdict(list)
        for body, head in chains:
            if head == STRICT:          # strictness is read off from inclusion and non-inclusion
                continue
            for i, (r, _) in enumerate(body):
                self.chains[r].append((body, i, head))
        self.subtypes = collections.defaultdict(set)
        for a, b in rows(r'SubClassOf\(:([^\s()]+) :([^\s()]+)\)'):
            self.subtypes[a].add(b)
        self.node_laws = re.findall(r"'definedBy'\(C, D\) & '(\w+)'\(D\) & '(\w+)'\(D, B\)(?: & 'hasCondition'\(D, '(\w+)'\))? & '(\w+)'\(X, B\)", text)

    def supertypes(self, t):
        seen, todo = {t}, [t]
        while todo:
            for u in self.subtypes[todo.pop()] - seen:
                seen.add(u)
                todo.append(u)
        return seen

    def load(self, path):
        entry = os.path.basename(path)[:-4]
        for s in statements(open(path, encoding='utf-8').read()):
            args = [a for a in s[1:] if not isinstance(a, list)]
            if s[0] == 'ObjectPropertyAssertion' and len(args) == 3:
                r, a, b = map(short, args)
                refs = [short(x[2]).strip('"') for x in s[1:] if isinstance(x, list) and len(x) > 2 and x[1] == ':reference/zoo']
                self.names[a], self.names[b] = args[1], args[2]
                self.used[a].add(entry)
                self.used[b].add(entry)
                if r in ('claimSubject', 'claimObject'):
                    self.claims[a][r] = b
                    continue
                self.facts.append((r, a, b))
                old = self.source.get((r, a, b))
                own = lambda e: re.sub(r'[~^_]', '', e) in (re.sub(r'[~^_]', '', a), re.sub(r'[~^_]', '', b))
                if old is None or (bool(refs), own(entry)) > (bool(old[1]), own(old[0])):
                    self.source[r, a, b] = (entry, refs)
            elif s[0] == 'ClassAssertion' and len(args) == 2:
                self.types[short(args[1])].add(short(args[0]))
                self.names[short(args[1])] = args[1]
            elif s[0] == 'AnnotationAssertion' and len(args) == 3:
                p, a, text = args
                if p == 'rdfs:label':
                    self.label.setdefault(text.strip('"').replace('[power]', '^'), short(a))
                elif p.startswith(':claim'):
                    self.claims[short(a)][short(p)] = short(text).strip('"')
                elif p == ':openFormula':
                    self.claims['%s: %s' % (short(a), text[1:60])] = {'claimSubject': short(a), 'formula': text.strip('"').replace('\\"', '"')}

    # ---- deriving ----
    def add(self, r, a, b, why, step=False):
        """Record r(a, b). Inclusions found by transitivity (step) are not used to extend other inclusions: one step
        at a time is enough."""
        if a == b and r in (SUB, EQ):
            return
        key = (r, a, b)
        if not step:
            self.ways[key].append(why)
        if key in self.why_:
            return
        self.why_[key] = why
        self.out[r][a].add(b)
        self.inc[r][b].add(a)
        if r == SUB and not (step and why[0][0] == SUB):
            self.out['step'][a].add(b)
            self.inc['step'][b].add(a)
        self.queue.append((r, a, b, step))

    def run(self):
        while self.queue:
            r, a, b, step = self.queue.popleft()
            key = (r, a, b)
            for s in self.sup[r]:
                self.add(s, a, b, [key])
            for s in self.inverse[r]:
                self.add(s, b, a, [key])
            if r in self.symmetric:
                self.add(r, b, a, [key])
            for body, i, head in self.chains[r]:
                self.chain(body, i, head, key, step)
            self.laws(r, a, b, key)

    def chain(self, body, i, head, key, step):
        r, a, b = key
        if r == SUB and step and not (head == SUB and i == 0):
            return
        x, y = (b, a) if body[i][1] else (a, b)
        ends = [(x, y, [key])]
        for j in range(i + 1, len(body)):
            q, inv = body[j]
            t = (self.inc if inv else self.out)['step' if q == SUB else q]
            ends = [(u, w, k + [(q, w, v) if inv else (q, v, w)]) for u, v, k in ends for w in list(t.get(v, ()))]
        for j in range(i - 1, -1, -1):
            q, inv = body[j]
            t = (self.out if inv else self.inc)[q if q == head or q != SUB else 'step']
            ends = [(w, v, [(q, u, w) if inv else (q, w, u)] + k) for u, v, k in ends for w in list(t.get(u, ()))]
        for u, v, k in ends:
            self.add(head, u, v, k, step=head in (SUB, NOT) and any(q == SUB for q, _ in body))

    def laws(self, r, a, b, key):
        out, inc = self.out, self.inc
        if r == SUB:
            if (SUB, b, a) in self.why_:
                self.add(EQ, a, b, [key, (SUB, b, a)])
            for x in list(out['isClassOfComplementsFor'].get(a, ())):
                for y in list(out['isClassOfComplementsFor'].get(b, ())):
                    self.add(SUB, x, y, [key, ('isClassOfComplementsFor', x, a), ('isClassOfComplementsFor', y, b)])
        elif r == 'isClassOfComplementsFor':
            for x in list(inc[r][b]):
                if x != a:
                    self.add(EQ, a, x, [key, (r, x, b)])
            for y in list(out[SUB][b]):
                for z in list(out[r].get(y, ())):
                    self.add(SUB, a, z, [key, (SUB, b, y), (r, z, y)])
            for y in list(inc[SUB][b]):
                for z in list(out[r].get(y, ())):
                    self.add(SUB, z, a, [key, (SUB, y, b), (r, z, y)])
        elif r in ('isOnLevel', 'isNextLevel', 'isLevelOf', 'isFromHierarchy', 'isUnionOf'):
            self.hierarchy(r, a, b, key)
        elif r in ('extendsByAdvice_logarithmic', 'extendsByAdvice_polynomial'):
            log, poly = 'extendsByAdvice_logarithmic', 'extendsByAdvice_polynomial'
            for x in list(inc[log].get(b, ())):
                for y in list(inc[poly].get(b, ())):
                    self.add(SUB, x, y, [(log, x, b), (poly, y, b)])
        if r in ('definedBy', 'hasCondition') or r.endswith('Bound') or any(r == l[3] for l in self.node_laws):
            self.definition(r, a, b)

    def hierarchy(self, r, a, b, key):
        out, inc = self.out, self.inc
        levels = {'isOnLevel': [b], 'isNextLevel': [a], 'isLevelOf': [a]}.get(r, [])
        for l in levels:
            near = [(l, m) for m in list(out['isNextLevel'][l])] + [(k, l) for k in list(inc['isNextLevel'][l])]
            for lo, hi in near:
                for x in list(inc['isOnLevel'][lo]):
                    for y in list(inc['isOnLevel'][hi]):
                        self.add(SUB, x, y, [('isOnLevel', x, lo), ('isNextLevel', lo, hi), ('isOnLevel', y, hi)])
                for h in list(out['isLevelOf'][hi]):
                    self.add('isLevelOf', lo, h, [('isNextLevel', lo, hi), ('isLevelOf', hi, h)])
            for h in list(out['isLevelOf'][l]):
                for x in list(inc['isOnLevel'][l]):
                    self.add('isFromHierarchy', x, h, [('isOnLevel', x, l), ('isLevelOf', l, h)])
        if r in ('isFromHierarchy', 'isUnionOf'):
            for x in list(inc['isFromHierarchy'][b]):
                for u in list(inc['isUnionOf'][b]):
                    self.add(SUB, x, u, [('isFromHierarchy', x, b), ('isUnionOf', u, b)])

    def definition(self, r, a, b):
        nodes = {'definedBy': [b]}.get(r, [a]) if r in ('definedBy', 'hasCondition') or r.endswith('Bound') else \
            {n for l in self.node_laws if l[3] == r for n in self.inc[l[1]].get(b, ())}
        for n in list(nodes):
            for kind, bound, cond, rel in self.node_laws:
                if kind in self.types[n] and (not cond or cond in self.out['hasCondition'].get(n, ())):
                    for c in list(self.inc['definedBy'].get(n, ())):
                        for f in list(self.out[bound].get(n, ())):
                            for x in list(self.inc[rel].get(f, ())):
                                self.add(SUB, c, x, [('definedBy', c, n), (bound, n, f), (rel, x, f)])

    # ---- answering ----
    def find(self, text):
        known = {n for n in self.names if 'Bound' not in self.types[n]}
        for n in (text, text.replace('^', '~'), self.label.get(text), self.label.get(text.replace('~', '^'))):
            if n in known:
                return n
        plain = lambda n: re.sub(r'[~^_\s]', '', n).lower()
        low = [n for n in known if plain(n) == plain(text) and n[0] != '_']
        low = [n for n in low if n.lower() == text.lower()] or low
        if len(low) == 1:
            return low[0]
        near = sorted((n for n in known if text.lower().strip(':') in n.lower() and n[0] != '_'), key=len)[:8]
        sys.exit('No individual is called %s.%s' % (text, ' Did you mean: %s?' % ', '.join(near) if near else ''))

    def has(self, r, a, b):
        return (r, a, b) in self.why_ or (a == b and r in (SUB, EQ))

    def groups(self, names):
        """The names without helper individuals, grouped by equality."""
        left, out = {n for n in names if n[0] != '_' and (ORACLES or 'Class.Relative' not in self.types[n])}, []
        for n in sorted(left, key=lambda n: (len(n), n)):
            if n in left:
                g = [n] + sorted((self.out[EQ][n] & left) - {n}, key=lambda n: (len(n), n))
                left -= set(g)
                out.append(g)
        return out

    def proof(self, key, found=None):
        """The asserted facts and assumptions behind a derived one, in the order of their use."""
        found = {} if found is None else found
        if key not in found:
            w = self.why_.get(key)
            if not w or isinstance(w, str):
                found[key] = w or ''
            else:
                found[key] = 'derived'
                for k in w:
                    self.proof(k, found)
        return [k for k, w in found.items() if w != 'derived']

    # A short proof. The first derivation can be a detour, so inclusions and non-inclusions are searched again.
    def cost(self, facts):
        """The number of facts, where definitions and the order of the bounds count little."""
        return sum(0.25 if k[0] == 'lessless' or 'definitionRelation' in self.over(k[0]) else 1 for k in facts)

    def over(self, r):
        if r not in self.overs:
            self.overs[r] = reach(self, r)
        return self.overs[r]

    def direct(self, key, goals=None):
        """The shortest proof of a relation that does not start with a step along inclusions, or None."""
        best = None
        for why in self.ways.get(key, ()):
            if not why or isinstance(why, str):
                return [key]
            if goals is None:
                facts = [f for k in why for f in self.proof(k)]
            else:
                facts = [f for k in why for f in self.short_proof(k, goals)]
            facts = list(dict.fromkeys(facts))
            if best is None or self.cost(facts) < self.cost(best):
                best = facts
        return best

    def distances(self, start, back=False):
        """Cheapest chains of inclusions from a class upwards, or downwards: class -> (cost, previous class).
        A detour over a class that few entries mention costs extra, so that proofs go through well-known classes."""
        if (start, back) in self.tables:
            return self.tables[start, back]
        done, heap = {}, [(0, start, None)]
        while heap:
            d, x, last = heapq.heappop(heap)
            if x in done:
                continue
            done[x] = (d, last)
            for y in (self.inc if back else self.out)['direct'][x]:
                if y not in done:
                    edge = (SUB, y, x) if back else (SUB, x, y)
                    if edge not in self.weight:
                        self.weight[edge] = self.cost(self.direct(edge))
                    heapq.heappush(heap, (d + self.weight[edge] + self.detour(x) * (x != start), y, x))
        self.tables[start, back] = done
        return done

    def detour(self, x):
        return 0 if len(self.used[x]) >= 12 else 1

    def path(self, table, x, back=False):
        edges = []
        while table[x][1] is not None:
            y = table[x][1]
            edges.append((SUB, x, y) if back else (SUB, y, x))
            x = y
        return edges if back else edges[::-1]

    def short_proof(self, key, goals=()):
        """Asserted facts and assumptions that prove a derived relation. Every call unfolds one derivation, and a relation
        that is already being proved falls back to its first derivation, so the proof is never circular."""
        r, a, b = key
        if r == 'lessless':
            return [key]
        if key in goals or len(goals) > 3:
            return self.proof(key)
        if not self.weight:
            for q, x, y in list(self.ways):
                if q == SUB:
                    self.out['direct'][x].add(y)
                    self.inc['direct'][y].add(x)
            self.separations = [(x, y, self.cost(self.direct((q, x, y)))) for q, x, y in list(self.ways) if q == NOT]
        goals = tuple(goals) + (key,)
        if r == SUB:
            edges = self.path(self.distances(a), b)
        elif r == NOT:
            below, above = self.distances(a, back=True), self.distances(b)
            _, x, y = min((below[x][0] + above[y][0] + w + self.detour(x) * (x != a) + self.detour(y) * (y != b), x, y)
                          for x, y, w in self.separations if x in below and y in above)
            edges = [(NOT, x, y)] + self.path(below, x, back=True) + self.path(above, y)
        elif self.direct(key):
            edges = [key]
        else:
            return self.proof(key)
        facts = [f for e in edges for f in (self.direct(e, goals) or self.proof(e))]
        return min(list(dict.fromkeys(facts)), self.proof(key), key=self.cost)


def pretty(name):
    return name.replace('~', '^')


def names(group):
    return ' = '.join(map(pretty, group))


def wrap(items):
    line = ''
    for x in items:
        if line and len(line) + len(x) > 92:
            print('  ' + line)
            line = ''
        line += (', ' if line else '') + x
    if line:
        print('  ' + line)


def step(o, k):
    r, a, b = k
    if o.why_.get(k) == 'assumption':
        return '%s(%s, %s)   (assumption)' % (r, pretty(a), pretty(b))
    if r == 'lessless':
        return '%s << %s   order of the bounds, hierarchy theorem' % (pretty(a), pretty(b))
    entry, refs = o.source[k]
    return '%s(%s, %s)   entry %s%s' % (r, pretty(a), pretty(b), entry, ', ' + ' '.join(dict.fromkeys(refs)) if refs else '')


def neighbours(o, c, table, word):
    rest = [g for g in o.groups(table[SUB][c] - o.out[EQ][c]) if g[0] != c]
    near = [g for g in rest if not any(g[0] in table[SUB][h[0]] for h in rest if h is not g)]
    same = [g for g in o.groups(o.out[EQ][c] - {c})]
    if same:
        print('Equal to %s: %s' % (pretty(c), names([n for g in same for n in g])))
    print('%s, closest (%d):' % (word, len(near)))
    wrap(names(g) for g in near)
    print('%s, all others (%d):' % (word, len(rest) - len(near)))
    wrap(names(g) for g in rest if g not in near)


def explain(o, a, b, kinds=(EQ, SUB, NOT)):
    for r, text in ((EQ, '='), (SUB, 'is contained in'), (NOT, 'is not contained in')):
        if r in kinds and (r, a, b) in o.why_:
            print('%s %s %s, because' % (pretty(a), text, pretty(b)))
            for k in o.short_proof((r, a, b)):
                print('  ' + step(o, k))
            return True
    return False


def relation(o, a, b):
    if o.has(EQ, a, b):
        return 'equal'
    if o.has(SUB, a, b):
        return 'contained, strictly' if o.has(NOT, b, a) else 'contained, strictness not known'
    return 'not contained' if o.has(NOT, a, b) else 'not known'


def main(argv):
    global ORACLES
    ORACLES = '--oracles' in argv
    argv = [a for a in argv if a != '--oracles']
    if argv == ['check']:
        o = Ontology()
        bad = [(x, y) for r, x, y in o.why_ if r == NOT and o.has(SUB, x, y)]
        print('%d asserted relations, %d inclusions and %d non-inclusions in total, %d contradictions' % (
            len(set(o.facts)), len([k for k in o.why_ if k[0] == SUB]), len([k for k in o.why_ if k[0] == NOT]), len(bad)))
        for x, y in bad[:10]:
            print('%s in %s and not in it:' % (pretty(x), pretty(y)))
            for k in dict.fromkeys(o.short_proof((SUB, x, y)) + o.short_proof((NOT, x, y))):
                print('  ' + step(o, k))
        sys.exit(1 if bad else 0)
    if len(argv) < 2 or argv[0] in ('-h', '--help'):
        sys.exit(__doc__)
    cmd = argv[0]
    if cmd == 'suppose':
        if len(argv) != 4 or argv[2] not in ('in', 'not-in'):
            sys.exit('Usage: ask.py suppose A in B   or   ask.py suppose A not-in B')
        o = Ontology()
        a, b = o.find(argv[1]), o.find(argv[3])
        r = SUB if argv[2] == 'in' else NOT
        if o.has(r, a, b):
            print('This already follows from the ontology:')
            explain(o, a, b)
            return
        if o.has(NOT if r == SUB else SUB, a, b):
            print('This contradicts the ontology.')
            explain(o, a, b, (NOT,) if r == SUB else (SUB,))
            return
        n = Ontology([(r, a, b)])
        clash = [(x, y) for q, x, y in n.why_ if q == NOT and n.has(SUB, x, y)]
        if clash:
            x, y = min(clash, key=lambda c: (len(n.proof((SUB,) + c)) if c[0] != c[1] else 0) + len(n.proof((NOT,) + c)))
            print('This contradicts the ontology. For example, %s would be both contained and not contained in %s.' % (pretty(x), pretty(y)))
            for k in dict.fromkeys(n.proof((NOT, x, y)) + (n.proof((SUB, x, y)) if x != y else [])):
                print('  ' + step(n, k))
            return
        new = [k for k in n.why_ if k not in o.why_ and k[1][0] != '_' and k[2][0] != '_']
        count = collections.Counter(k[0] for k in new)
        print('New inclusions: %d, new non-inclusions: %d' % (count[SUB], count[NOT]))
        if r == SUB:
            seen = set()
            print('Classes that become equal:' if count[EQ] else 'No classes become equal by the laws that this program uses.')
            for k in new:
                if k[0] == EQ and k[1] not in seen:
                    seen |= {k[1]} | n.out[EQ][k[1]]
                    for g in n.groups({k[1]} | n.out[EQ][k[1]]):
                        print('  ' + names(g))
        else:
            print('No longer possibly contained in %s:' % pretty(b))
            wrap(names(g) for g in n.groups({x for q, x, y in new if q == NOT and y == b}))
            print('%s is not contained in:' % pretty(a))
            wrap(names(g) for g in n.groups({y for q, x, y in new if q == NOT and x == a}))
        return
    o = Ontology()
    args = [o.find(x) for x in argv[1:]]
    c = args[0]
    if cmd == 'above':
        neighbours(o, c, o.out, 'Classes that contain ' + pretty(c))
    elif cmd == 'below':
        neighbours(o, c, o.inc, 'Classes contained in ' + pretty(c))
    elif cmd == 'separations':
        print('%s is not contained in:' % pretty(c))
        wrap(names(g) for g in o.groups(o.out[NOT][c]))
        print('Not contained in %s:' % pretty(c))
        wrap(names(g) for g in o.groups(o.inc[NOT][c]))
    elif cmd in ('why', 'compare') and len(args) == 2:
        if cmd == 'compare':
            for a, b in (args, args[::-1]):
                print('%s in %s: %s' % (pretty(a), pretty(b), relation(o, a, b)))
            for x, k in o.claims.items():
                if {k.get('claimSubject'), k.get('claimObject')} == set(args):
                    print('Claim (%s): %s%s(%s, %s)%s' % claim(k))
        elif not explain(o, *args):
            print('Not known: neither %s in %s nor the opposite is derived.' % tuple(map(pretty, args)))
    elif cmd == 'complete':
        kinds = collections.defaultdict(set)
        for r in o.out:
            if r.startswith('isHardFor'):
                for x in o.inc[r][c]:
                    if o.has(MEM, x, c):
                        kinds[x].add(r)
        for x in sorted(kinds, key=str.lower):
            special = [r for r in kinds[x] if not any(r in reach(o, q) for q in kinds[x] if q != r)]
            print('  %s   (%s)' % (pretty(x), ', '.join(sorted(s.replace('isHardFor_wrt', '').replace('isHardFor', 'kind of reduction not given') for s in special))))
        if not kinds:
            print('No complete problem is recorded.')
    elif cmd == 'open':
        n = 0
        for x, k in o.claims.items():
            if c in (k.get('claimSubject'), k.get('claimObject')):
                n += 1
                print('  open formula: %s' % k['formula'] if 'formula' in k else '  %s: %s%s(%s, %s)%s' % claim(k))
        if not n:
            print('No claim about %s is recorded.' % pretty(c))
    elif cmd == 'facts':
        q = lambda n: "'%s'" % n.replace("'", "\\'")
        for i, (r, a, b) in enumerate(dict.fromkeys(f for f in o.facts if f[1] in args and f[2] in args)):
            print('fof(fact_%d, axiom, %s(%s, %s)).' % (i + 1, q(r), q(a), q(b)))
    else:
        sys.exit(__doc__)


def reach(o, r):
    seen, todo = set(), [r]
    while todo:
        for s in o.sup[todo.pop()]:
            if s not in seen:
                seen.add(s)
                todo.append(s)
    return seen


def claim(k):
    cond = k.get('claimCondition')
    return (k.get('claimStatus', 'open'), 'not ' if k.get('claimNegated') == 'true' else '', k.get('claimRelation', '?'),
            pretty(k.get('claimSubject', '?')), pretty(k.get('claimObject', '?')), ', condition: ' + cond if cond else '')


if __name__ == '__main__':
    main(sys.argv[1:])
