#!/usr/bin/env python3
"""Merge the schema, the axioms and some entries into one ontology for Protege or another OWL tool.

    merge.py BQP PP > merged.ofn       the named entries (file names in fowl/data/zoo-entries/ without .ofn)
    merge.py > merged.ofn              all entries
"""
import glob
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FOWL = os.path.join(ROOT, 'fowl')
ENTRIES = os.path.join(FOWL, 'data', 'zoo-entries')

if '-h' in sys.argv or '--help' in sys.argv:
    sys.exit(__doc__)
names = [os.path.join(ENTRIES, n + '.ofn') for n in sys.argv[1:]] or sorted(glob.glob(os.path.join(ENTRIES, '*.ofn')))
for n in names:
    if not os.path.exists(n):
        sys.exit('There is no entry file ' + n)
prefixes, annotations, bodies = {}, [], []
for path in [os.path.join(FOWL, 'schema.ofn'), os.path.join(FOWL, 'axioms.ofn')] + names:
    text = open(path, encoding='utf-8').read()
    start = re.search(r'^\s*Ontology\s*\(', text, re.M)
    for p, iri in re.findall(r'^\s*Prefix\((\S*?:)\s*=\s*(<[^>]*>)\)', text[:start.start()], re.M):
        if prefixes.setdefault(p, iri) != iri:
            sys.exit('%s gives the prefix %s another meaning than the files before it' % (path, p))
    body = re.sub(r'^(\s*<[^>]*>)*', '', text[start.end():text.rindex(')')])
    # Annotations of the ontology itself have to stand before the axioms; they repeat texts of the entry.
    body = re.sub(r'^Annotation\((?:[^"()]|"(?:[^"\\]|\\.)*")*\)[ \t]*\n', '', body, flags=re.M)
    bodies.append('# ==== %s ====\n%s' % (os.path.relpath(path, ROOT), body.strip('\n')))
sys.stdout.reconfigure(encoding='utf-8')
print('\n'.join('Prefix(%s=%s)' % x for x in prefixes.items()))
print('\nOntology(<https://ontoplex.org/ontology/merged>\n')
print('\n\n'.join(bodies))
print(')')
