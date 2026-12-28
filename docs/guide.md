# Modelling guide

This page explains how complexity theory is represented in Ontoplex and how to read an entry. For questions and answers, start with the [tutorial](tutorial.md). All types and relations are listed in the [reference](reference.md).


## 1. The idea

The ontology is a graph. Its nodes are complexity classes, problems, resource bounds and a few helper objects. Its edges are relations such as "is contained in" or "is hard for". The laws of complexity theory, for instance that inclusion is transitive, are axioms about these relations.

**Classes are individuals.** In OWL, one could model NP as an OWL class whose instances are the problems in NP. We do not do this, because OWL cannot say much about relations between its own classes, for example that one is *not* contained in another, or that one consists of the complements of another. So NP is an individual of the OWL class `Class`, and SAT is an individual of the OWL class `Problem`.

| Zoo | Ontology |
|---|---|
| NP is contained in PSPACE | `isSubClassOf(NP, PSPACE)` |
| SAT is in NP | `isMemberOf(SAT, NP)` |
| SAT is hard for NP | `isHardFor_wrtPolyTimeReductions(SAT, NP)` |

The files:

* *fowl/schema.ofn*: the vocabulary, with a comment for every type and relation.
* *fowl/axioms.ofn*: general laws, such as "membership passes on to larger classes".
* *fowl/data/zoo-entries/*: one file for each Zoo entry, with the facts about that class.


## 2. An example: SC

The Zoo defines [SC](https://complexityzoo.net/Complexity_Zoo:S#sc) by a Turing machine that uses polynomial time and polylogarithmic space *simultaneously*. It adds a remark on P ∩ polyL and results on DCFL, RL and BPL. The file *SC.ofn* turns this into the following (declarations left out, order changed).

**Texts.** The original text is kept as an annotation, next to a readable label and comments:

```
AnnotationAssertion(rdfs:label :SC "Steve's Class")
AnnotationAssertion(rdfs:comment :SC "Named in honor of Stephen Cook.")
```

History and motivation stay in comments. They are not formalised.

**The definition.** It is described by an individual of its own, a *definition node*:

```
ObjectPropertyAssertion(:definedBy :SC :def_SC)
ClassAssertion(:DeterministicTuringMachine :def_SC)
ObjectPropertyAssertion(:timeBound :def_SC :Poly)
ObjectPropertyAssertion(:spaceBound :def_SC :PolyLog)
```

Both bounds belong to the same node, so they hold for the same machine. This is exactly the difference between SC and P ∩ polyL.

**Results**, with their sources:

```
ObjectPropertyAssertion(Annotation(:reference/zoo "[Nis92]") Annotation(:reference/doi "10.1007/BF01205052")
    :isSubClassOf :RL :SC)
```

**A statement that OWL cannot express**, as a first-order formula in TPTP syntax. SC is contained in the intersection of P and polyL:

```
AnnotationAssertion(fowl:tptp_annotation :SC "fof(sc_subclass_p_intersect_polyl, axiom,
    (![X]: ('isMemberOf'(X, 'SC') => ('isMemberOf'(X, 'P') & 'isMemberOf'(X, polyL))))).")
```

**An open statement.** "SC might be smaller than P ∩ polyL" is recorded as an `openFormula`, which no tool asserts (section 6).

### Names

* An IRI cannot contain `^`, so IRIs have `~` instead: `P~NP` is P^NP. The label shows the usual notation. In comments, `[power]` stands for `^` and `[sharp]` for `#`.
* Definition nodes start with `def_`.
* Names that start with `_` are helper individuals, for example the carrier of a conditional statement (`_if_BPP_contains_NP_then_RP_eq_NP`) or a level of a hierarchy.


## 3. Definitions

There are two forms.

**Short form.** One relation names the kind of machine and the resource, and links the class directly to a bound:

```
ObjectPropertyAssertion(:bpTime :BPP :Poly)
```

BPP is the class of problems solvable in polynomial time by a randomized machine with bounded error. The axioms know how these relations compare. For instance, if `dTime(X, f)` and `bpTime(Y, f)`, then X is contained in Y.

**General form.** A definition node, as for SC, is used when a class needs several bounds or extra conditions. A node has

* one kind of machine (`DeterministicTuringMachine`, `ArthurMerlinProtocol`, `PathCountingTuringMachine`, ...),
* any number of bounds (`timeBound`, `spaceBound`, `depthBound`, `queryBound`, ...),
* any number of conditions (`hasCondition`),
* for oracle machines, an oracle (`usesOracle`).

Example: P^NP(log), polynomial time with O(log n) queries to an NP oracle.

```
ClassAssertion(:DeterministicOracleTuringMachine :def_P_NP_log)
ObjectPropertyAssertion(:timeBound :def_P_NP_log :Poly)
ObjectPropertyAssertion(:queryBound :def_P_NP_log :Log)
ObjectPropertyAssertion(:usesOracle :def_P_NP_log :NP)
```

One rule decides what is a kind and what is a condition: *whatever makes a machine more powerful is part of its kind, and conditions only restrict*. So adding a condition to a node can never enlarge the class, and leaving out a condition that one cannot express is recorded in the comment of the node.

Kinds of machines form a tree. A kind stands below another one if its machines can be turned into machines of the other kind within the same bounds.


## 4. Reductions and hardness

`isReducibleTo` relates two problems. `isHardFor` relates a problem to a class. A complete problem is hard for the class and a member of it. There is no separate relation for completeness.

Both relations have sub-relations for the kinds of reductions. These form two parallel trees. The main part of the first one:

```
isReducibleTo
├── isReducibleTo_byTuringReduction                  computable, any number of queries
│   ├── isReducibleTo_byManyOneReduction             computable, one query, same answer
│   └── isReducibleTo_inPolyTime                     Cook reductions
│       ├── isReducibleTo_inLogSpace
│       └── isReducibleTo_inPolyTime_TruthTable      queries fixed in advance
│           └── isReducibleTo_inPolyTime_ManyOne     Karp reductions
│               └── isReducibleTo_inQuasiLinearTime
└── isReducibleTo_inFixedParameterTime               parameterized problems
    └── isReducibleTo_inFixedParameterTime_Parsimonious
```

The second tree has the same shape: `isHardFor_wrtPolyTimeManyOneReductions` stands below `isHardFor_wrtPolyTimeTruthTableReductions`, and so on. Each lower relation implies the ones above it. The [reference](reference.md#reductions-and-hardness) lists all of them.

For each kind of reduction there are three laws:

1. If X is hard for a class, it is hard for every smaller class.
2. If X is hard for a class, then every member of the class reduces to X.
3. If X is hard for a class and X reduces to Y, then Y is hard for the class.

A reduction is a relation between problems here, not an object. One can say *that* A reduces to B in logarithmic space, but not describe the function that does it.

If a source does not name the kind of reduction, the general relation `isHardFor` is used. Many entries say only that a problem is NP-complete. This is recorded as `isHardFor_wrtPolyTimeReductions`, which includes both Cook and Karp reductions.


## 5. Oracles and hierarchies

**Oracles.** A class with an oracle is an individual of the type `Class.Relative`. It is linked to its base and to its oracle. The oracle is a problem (`hasPower`) or a class (`hasPowerClass`):

```
ObjectPropertyAssertion(:hasBase <https://ontoplex.org/ZPP~NP> :ZPP)
ObjectPropertyAssertion(:hasPower <https://ontoplex.org/ZPP~NP> :NP_complete_problem)
```

"There is an oracle relative to which ..." is a first-order formula. There, `relativize(C, O)` stands for the class C with the oracle O:

```
fof(oracle_p_eq_rp_neq_bpp, axiom, (?[O]: ('Oracle'(O)
    & 'isEqualTo'(relativize('P', O), relativize('RP', O))
    & ~ 'isEqualTo'(relativize('P', O), relativize('BPP', O))))).
```

An inclusion between two classes is not carried over to the classes with an oracle, because not every proof relativizes.

**Hierarchies.** The polynomial hierarchy, the NC hierarchy and others are individuals with levels. Classes are on a level (`isOnLevel`), levels follow each other (`isNextLevel`), and a class such as PH is the union of all levels (`isUnionOf`). It follows that each class on a level is contained in those one level higher and in the union.


## 6. Open, conjectured and conditional statements

The ontology asserts only what is known. This matters, because a single wrong assertion can make everything derivable. Statements that are not known are kept in three other ways.

**Claims.** An open or conjectured relation between two objects is described by a node of the type `Claim`. *BPP.ofn* contains the open question whether BPP collapses to some fixed polynomial time bound:

```
ClassAssertion(:Claim :_claim_BPP_1)
AnnotationAssertion(:claimStatus :_claim_BPP_1 "open")
AnnotationAssertion(:claimRelation :_claim_BPP_1 :isEqualTo)
ObjectPropertyAssertion(:claimSubject :_claim_BPP_1 :BPP)
ObjectPropertyAssertion(:claimObject :_claim_BPP_1 :BPTIME_n_d)
AnnotationAssertion(:claimCondition :_claim_BPP_1 "for some fixed constant d")
```

The relation is an annotation, so a reasoner does not conclude that the two classes are equal. The status is `open`, `conjectured` or `conditional`.

**Open formulas.** An open statement that needs quantifiers is stored with the annotation `openFormula`. The translator does not add it to the first-order theory.

**Conditional statements** whose condition can be expressed are ordinary facts: "if NP is contained in BPP, then RP = NP" is known, although its condition is open. They are asserted as first-order implications:

```
fof(bpp_contains_np_implies_rp_eq_np, axiom, ('isSubClassOf'('NP', 'BPP') => 'isEqualTo'('RP', 'NP'))).
```

If the condition cannot be expressed, for example "if LWE is hard for quantum machines", the statement is a claim with the status `conditional`.

A related point: `isNotSubClassOf` means that a non-inclusion is *known*. If neither `isSubClassOf` nor `isNotSubClassOf` holds between two classes, the ontology does not know the answer.


## 7. OWL and first-order logic

Statements are in OWL 2 where possible. OWL reasoning is decidable, and ordinary Semantic Web tools can work with it. OWL covers

* all relations between named individuals,
* the trees of types and relations, with their domains and ranges,
* transitivity and symmetry,
* chains such as "a member of a class is a member of every larger class".

Some statements do not fit:

* **Too expressive for OWL.** "Equality is inclusion in both directions" needs two relations between the same two individuals. "If NP is contained in BPP, then ..." is an implication between facts. Oracle statements quantify over problems.
* **Not allowed together.** OWL 2 DL restricts how transitive relations and chains may be combined. Some laws are fine in OWL alone, but not all of them at once. For example, OWL does not allow stating that strict inclusion is irreflexive once it is transitive.
* **Too slow.** For most kinds of reductions, the laws of section 4 are first-order formulas, because the corresponding chains made the OWL reasoner many times slower.

These statements are first-order formulas in [TPTP](https://tptp.org) syntax, attached to an individual or relation with the annotation `fowl:tptp_annotation`. This is the [FOWL](https://doi.org/10.3233/SW-243440) approach. OWL tools ignore the annotations. *translator/fowl_to_tptp.py* collects them, translates the OWL axioms of the schema and *axioms.ofn* as well, and writes one theory for first-order provers.

Names in quotes, such as `'isSubClassOf'` or `'BPP'`, are the names of the OWL part. Predicates without quotes, such as `is_time_constructible`, exist only in first-order logic.


## 8. What the ontology does not express

* **Proofs and constructions.** A reduction, a machine or an oracle has no inner structure.
* **Numbers.** Bounds are names with an order (`Log` is below `Poly`), not functions to calculate with.
* **One-off definitions.** Some classes are defined by a construction that occurs only once in the Zoo. Their definition is a comment.
* **Most of cryptography and learning theory**, and statements about random oracles or about what a proof technique can achieve. A few are first-order formulas with special predicates, and the rest are comments.

If a statement could not be formalised, its text is still in the entry.
