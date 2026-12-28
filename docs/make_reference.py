#!/usr/bin/env python3
"""Generate docs/reference.md from the comments in fowl/schema.ofn and fowl/axioms.ofn.

Run it from anywhere after a change of the schema:  python3 docs/make_reference.py
Every type, relation and annotation is listed once. A new one without a place in TOPICS
goes to "Other relations", and one without a comment is reported as a warning.
"""
import collections
import os
import re

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
schema = open(os.path.join(ROOT, 'fowl', 'schema.ofn'), encoding='utf-8').read()
axioms = open(os.path.join(ROOT, 'fowl', 'axioms.ofn'), encoding='utf-8').read()
NAME = r'(?::[^\s()]+|<[^>]+>|fowl:\w+)'


def short(iri):
    """Local name: ':P' -> 'P', '<https://ontoplex.org/zoo/head>' -> 'zoo/head'."""
    return re.sub(r'^(:|<https://ontoplex\.org/)|>$', '', iri)


def clean(text):
    text = text.replace('\\"', '"').replace('[power]', '^').replace('[sharp]', '#').replace('[bslash]', '\\')
    return re.sub(r'([*_<|])', r'\\\1', text)


def find(pattern, text=schema):
    return re.findall('^' + pattern, text, re.M)


comment = collections.defaultdict(list)
for name, text in find(r'AnnotationAssertion\((?:rdfs)?:comment (%s) "((?:[^"\\]|\\.)*)"\)' % NAME, schema + '\n' + axioms):
    if clean(text) not in comment[name]:
        comment[name].append(clean(text))

types = find(r'Declaration\(Class\((%s)\)\)' % NAME)
relations = find(r'Declaration\(ObjectProperty\((%s)\)\)' % NAME)
annotations = find(r'Declaration\(AnnotationProperty\((%s)\)\)' % NAME)
domain = dict(find(r'ObjectPropertyDomain\((%s) (%s)\)' % (NAME, NAME)))
target = dict(find(r'ObjectPropertyRange\((%s) (%s)\)' % (NAME, NAME)))
traits = collections.defaultdict(list)
for kind, name in find(r'(Transitive|Symmetric|Functional)ObjectProperty\((%s)\)' % NAME):
    traits[name].append(kind.lower())


def ancestors(name, parents):
    out = set()
    todo = list(parents[name])
    while todo:
        p = todo.pop()
        if p not in out:
            out.add(p)
            todo += parents[p]
    return out


def tree(pairs):
    """Children of each name, without the links that follow from others."""
    parents = collections.defaultdict(list)
    for a, b in pairs:
        if b not in parents[a]:
            parents[a].append(b)
    children = collections.defaultdict(list)
    for a in list(parents):
        for b in parents[a]:
            if not any(b in ancestors(c, parents) for c in parents[a] if c != b):
                children[b].append(a)
    return parents, children


type_parents, type_children = tree(find(r'SubClassOf\((%s) (%s)\)' % (NAME, NAME)))
rel_parents, rel_children = tree(find(r'SubObjectPropertyOf\((%s) (%s)\)' % (NAME, NAME)))
done, missing, out = set(), [], []


def item(name, depth, signature=''):
    if not comment[name]:
        missing.append(name)
    out.append('%s- **%s**%s: %s' % ('  ' * depth, clean(short(name)), signature, ' '.join(comment[name]) or '(no description)'))


def show_type(name, depth=0, shown=None):
    shown = set() if shown is None else shown
    if name in shown:
        out.append('%s- **%s**: see above.' % ('  ' * depth, short(name)))
        return
    shown.add(name)
    done.add(name)
    item(name, depth)
    for c in type_children[name]:
        if c not in STOP:
            show_type(c, depth + 1, shown)


def signature(name):
    parts = []
    chain = [name] + sorted(ancestors(name, rel_parents), key=lambda x: len(ancestors(x, rel_parents)), reverse=True)
    a = next((domain[n] for n in chain if n in domain), None)
    b = next((target[n] for n in chain if n in target), None)
    if a or b:
        parts.append('%s → %s' % (short(a) if a else 'any', short(b) if b else 'any'))
    parts += sorted(set(traits[name]))
    return ' (%s)' % ', '.join(parts) if parts else ''


def show_relation(name, depth=0):
    if name in done:
        return
    done.add(name)
    item(name, depth, signature(name))
    for c in rel_children[name]:
        show_relation(c, depth + 1)


def individuals(type_name):
    out.append('')
    for n in find(r'ClassAssertion\(:%s (%s)\)' % (type_name, NAME), axioms):
        item(n, 0)


# Types that are described in a section of their own.
STOP = {':Definition', ':Claim', ':LanguageClass', ':FunctionProblem', ':Language', ':PromiseProblem'}
KINDS_OF_CLASSES = [t for t in types if t.endswith('Class') and t not in (':Class', ':NonuniformClass')]
KINDS_OF_PROBLEMS = [':Language', ':PromiseProblem', ':FunctionProblem', ':OptimizationProblem', ':ParameterizedProblem', ':DisjointPair', ':SelfReducibleProblem']
STOP |= set(KINDS_OF_CLASSES) | set(KINDS_OF_PROBLEMS) | {':Condition', ':Operation'}

# Title, introduction, relations (each with everything below it).
TOPICS = [
    ('Inclusion and membership', 'The central relations. Everything else mainly serves to derive more of them.',
     [':isSubClassOf', ':isNotSubClassOf', ':isMemberOf', ':isClassOfComplementsFor', ':isSeparableByOracleFrom', ':hasSamePMeasureAs']),
    ('Reductions and hardness', 'Two parallel trees: one between problems, one between a problem and a class. A stronger kind of reduction stands below the weaker ones that it implies.',
     [':isReducibleTo', ':isHardFor', ':isEquivalentTo_inLinearTime', ':classIsReducibleTo_inRandPolyTime', ':isDefinedByFixedParameterReducibilityTo', ':isClosureOf']),
    ('Oracles', 'A class with an oracle is an individual of the type Class.Relative.',
     [':hasBase', ':hasPower', ':hasPowerClass', ':hasPower_logQueries', ':hasCheckClass']),
    ('Hierarchies', '', [':isOnLevel', ':isNextLevel', ':isLevelOf', ':isFromHierarchy', ':isUnionOf']),
    ('Definitions: short form', 'One kind of machine and one bound. The name of the relation says which.', [':definitionRelation']),
    ('Definitions: general form', 'A class is linked to a definition node, which carries a kind of machine, bounds, conditions and possibly an oracle. The kinds of machines and the conditions are listed in the next sections.',
     [':definedBy', ':resourceBound', ':hasCondition', ':usesOracle']),
    ('Versions of a class', 'How the definition of one class is obtained from that of another. Only the relations below *extends* imply an inclusion.', [':modifierRelation']),
    ('Properties of classes', '', [':isClosedUnder', ':hasMeasureZeroIn', ':hasMeasureOneIn']),
    ('Relations between problems', '', [':isComplementOf', ':isDecisionVersionOf', ':isFunctionProblemOf', ':isFunctionVersionProblemOf', ':isSearchVersionOf']),
    ('Bounds', '', [':lessless', ':is_o_of', ':isSquareOf']),
    ('Claims', 'Open, conjectured and conditional statements are described by a node, not asserted.', [':claimSubject', ':claimObject']),
]


def section(title, intro=''):
    out.extend(['', '## ' + title, ''] + ([intro, ''] if intro else []))


out += ['# Vocabulary reference', '',
        'Generated by `docs/make_reference.py` from the comments in *fowl/schema.ofn* and *fowl/axioms.ofn*. Do not edit it by hand.',
        '', 'Names are given without the prefix `https://ontoplex.org/`. *A → B* says that a relation goes from an A to a B. An indented name is a special case of the name above it. The [guide](guide.md) explains how the parts work together.']
section('Types')
for t in types:
    if not type_parents[t] and t not in STOP:
        show_type(t)
section('Kinds of classes and problems', 'The kinds are not disjoint, and a class without a kind has simply not been classified.')
for t in KINDS_OF_CLASSES + [t for t in KINDS_OF_PROBLEMS if t not in done]:
    if t not in done:
        show_type(t)
for title, intro, names in TOPICS:
    section(title, intro)
    for n in names:
        show_relation(n)
    if title == 'Definitions: general form':
        out.extend(['', '### Kinds of machines', '', 'A kind stands below another one if its machines can be turned into machines of the other kind within the same bounds.', ''])
        show_type(':Definition')
        out.extend(['', '### Conditions', '', 'A condition can only restrict the machines.'])
        individuals('Condition')
        out.extend(['', '### Acceptance rules', '', 'Conditions for machines of the kind PathCountingTuringMachine.'])
        individuals('AcceptanceRule')
    if title == 'Properties of classes':
        out.extend(['', '### Operations'])
        individuals('Operation')
    if title == 'Bounds':
        out.extend(['', '### Shared bounds', '', 'Each of the bounds up to AckermannTimeFunctions is `lessless` the next one. The others are not part of this order. Bounds that only one entry uses are described there.'])
        individuals('Bound')
    if title == 'Claims':
        out.append('')
        for t in (':Claim',):
            show_type(t)
rest = [r for r in relations if r not in done]
section('Other relations')
for r in rest:
    if not set(ancestors(r, rel_parents)) & set(rest):
        show_relation(r)
section('Annotations', 'Annotations carry texts, references and formulas. OWL reasoners ignore them.')
for a in annotations:
    if comment[a]:
        item(a, 0)

left = [n for n in types + relations if n not in done and n not in (':Condition', ':AcceptanceRule', ':Operation')]
open(os.path.join(ROOT, 'docs', 'reference.md'), 'w', encoding='utf-8').write('\n'.join(out) + '\n')
print('%d types, %d relations written to docs/reference.md' % (len(types), len(relations)))
if missing:
    print('without a comment:', ', '.join(sorted(set(missing))))
if left:
    print('not listed:', ', '.join(left))
