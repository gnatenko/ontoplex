# Tutorial

This tutorial shows what the ontology knows and how to get answers out of it. We start with a theorem that everybody knows, look at how it is represented, and then move on to questions where a computer is actually helpful. You need basic complexity theory, but no knowledge of OWL or logic programming.

For steps 1 to 5 you need only Python 3 and a copy of this repository. Open a terminal in its main folder.


## Step 1. Why is EXP not contained in P?

By the time hierarchy theorem, of course. Let us see whether the ontology agrees:

```
$ python3 tools/ask.py why EXP P
EXP is not contained in P, because
  dTime(P, Poly)   entry P
  Poly << Exp   order of the bounds, hierarchy theorem
  dTime(EXP, Exp)   entry EXP
```

This is the textbook proof, in three lines:

* `dTime(P, Poly)` is the definition of P: the problems solvable in deterministic time O(f) for some polynomial f.
* `dTime(EXP, Exp)` is the definition of EXP in the same style.
* `Poly << Exp` says that exponential bounds grow so much faster than polynomial ones that the hierarchy theorem applies.

The end of a line tells you in which entry the fact is recorded. There is one entry for each class of the Zoo, in the folder *fowl/data/zoo-entries/*. If you open *EXP.ofn* there, you find the definition in this form:

```
ObjectPropertyAssertion(:dTime :EXP :Exp)
```

Read it as "`dTime` holds between EXP and Exp". Nearly everything in the ontology has this shape: two objects and a relation between them.

Nobody wrote into the ontology that EXP is not contained in P. It *follows* from the definitions and from a general law, which is stated once for all classes in *fowl/axioms.ofn*: if X is DTIME(f), Y is DTIME(g) and f << g, then X is strictly contained in Y. There is a similar law for space, so the same works for L and PSPACE:

```
$ python3 tools/ask.py why PSPACE L
PSPACE is not contained in L, because
  dSpace(L, Log)   entry L
  Log << Poly   order of the bounds, hierarchy theorem
  dSpace(PSPACE, Poly)   entry PSPACE
```


## Step 2. Results from the literature

Most facts are not definitions but theorems from papers. Is BPP contained in PP?

```
$ python3 tools/ask.py why BPP PP
BPP is contained in PP, because
  isSubClassOf(BPP, BQP)   entry BQP, [BV97]
  isSubClassOf(BQP, PP)   entry BQP, [ADH97]
```

The proof goes through BQP. The first inclusion is due to Bernstein and Vazirani, the second one to Adleman, DeMarrais and Huang. The keys in brackets are those of the [reference list of the Zoo](https://complexityzoo.net/Zoo_References). In *BQP.ofn*, the DOI of the paper stands next to the fact:

```
ObjectPropertyAssertion(Annotation(:reference/zoo "[BV97]") Annotation(:reference/doi "10.1137/s0097539796300921")
    :isSubClassOf :BPP :BQP)
```

Of course, one can also prove BPP ⊆ PP directly. The program only combines facts that are recorded, and it shows a short combination. It does not know how the theorems themselves are proved.

This becomes useful when the facts are spread over many entries. The Zoo does not say in one place that deterministic context-free languages are in NC, but it follows:

```
$ python3 tools/ask.py why DCFL NC
DCFL is contained in NC, because
  isStrictSubClassOf(DCFL, CFL)   entry CFL, [Bra77]
  isSubClassOf(CFL, LOGCFL)   entry CFL
  isSubClassOf(LOGCFL, AC^1)   entry LOGCFL
  isSubClassOf(AC^1, NC^2)   entry AC1
  isFromHierarchy(NC^2, _nc)   entry NC2
  isUnionOf(NC, _nc)   entry NC
```

The last two lines say that NC is the union of a hierarchy, and that NC^2 is one of its levels.


## Step 3. Known, unknown and open

Now ask what is known about two classes, in both directions:

```
$ python3 tools/ask.py compare P EXP
P in EXP: contained, strictly
EXP in P: not contained
```

```
$ python3 tools/ask.py compare BPP NP
BPP in NP: not known
NP in BPP: not known
```

"Not known" means that the answer does not follow from what is recorded. For BPP and NP, this is the state of the art. In general it can also mean that a result is missing in the Zoo or in the ontology.

Some questions are explicitly recorded as open:

```
$ python3 tools/ask.py compare NP coNP
NP in coNP: not known
coNP in NP: not known
Claim (open): isEqualTo(NP, coNP)
```

A *claim* is a statement that the ontology describes without asserting it. No reasoner will conclude that NP = coNP because of this line. You can list everything that is open, conjectured or conditional about a class:

```
$ python3 tools/ask.py open BQP
  open: isEqualTo(DQC1, BQP)
  open: isSubClassOf(BQP, PhP), condition: It is open whether PhP contains BQP.
  conditional: isEqualTo(QPIP, BQP), condition: the Learning With Errors problem is hard for quantum
      polynomial-time machines (soundness then holds against BQP provers)
  conjectured: isStrictSubClassOf(TreeBQP, BQP), condition: This might provide weak evidence that TreeBQP does
      not equal BQP.
```


## Step 4. What if?

Here the computer does work that is tedious by hand. Suppose somebody proves that quantum computers can solve every problem in PP. What would collapse?

```
$ python3 tools/ask.py suppose PP in BQP
New inclusions: 6026, new non-inclusions: 2145
Classes that become equal:
  PP = APP = BQP = PQP = QMA = YQP = AWPP = BQNP = C_1P = SBQP = A_0PP = QIP(1) = QPIP_c = PostBQP = QMA_log =
      P^PP_log = QMA-plus = QMA(2)_LOCC1
```

The program added one inclusion and derived the consequences. PP and BQP become equal, and so does everything between them: QMA, AWPP and YQP, for example. Several names in the list are just other names or other characterisations of the same class, such as PostBQP for PP.

The first line counts all new relations, also those between less known classes. If an assumption makes very many classes collapse, the answer can take up to a minute.

If an assumption contradicts known results, you get the reason:

```
$ python3 tools/ask.py suppose P in AC0
This contradicts the ontology.
P is not contained in AC^0, because
  isStrictSubClassOf(AC^0(p^k), NC^1)   entry AC0m
  isSubClassOf(NC^1, L)   entry L, [Bor77]
  isSubClassOf(L, P)   entry L
  extendsByModGates(AC^0(p^k), AC^0)   entry AC0m
```

In words: AC^0 is contained in AC^0(p^k), which is strictly contained in NC^1, which is contained in P. So P cannot be contained in AC^0.

The consequences are correct if the recorded facts are correct, but they need not be complete. For example, if NP = coNP, then the polynomial hierarchy collapses to NP. This law is not in the ontology, so `suppose NP in coNP` does not mention PH.


## Step 5. Problems

Classes contain problems, and some problems are complete. Which problems are recorded as complete for NP?

```
$ python3 tools/ask.py complete NP
  3-Colorability   (PolyTimeReductions)
  Hamiltonian-Cycle   (PolyTimeReductions)
  Maximum-Clique   (PolyTimeReductions)
  NP_complete_problem   (PolyTimeReductions)
  SAT   (PolyTimeReductions)
  Subset-Sum   (PolyTimeReductions)
  Traveling-Salesperson   (PolyTimeReductions)
```

A complete problem is a member of the class that is hard for it. In the entry of NP, these are two facts (the reference to Cook's paper is left out here):

```
ObjectPropertyAssertion(:isMemberOf :SAT :NP)
ObjectPropertyAssertion(:isHardFor_wrtPolyTimeReductions :SAT :NP)
```

The name of the second relation includes the kind of reduction, because hardness depends on it. For NL, for example, reductions have to be weaker:

```
$ python3 tools/ask.py complete NL
  DOCAEquivalence   (kind of reduction not given)
  REACHABILITY   (FOReductions)
```

(`NP_complete_problem` is a placeholder. Some entries speak about an oracle for an NP-complete problem without saying which one.)


## Step 6. Conditional theorems and a prover

Some theorems have the form "if A, then B". For example, if NP is contained in BPP, then RP = NP. Such statements are recorded as formulas of first-order logic, and the script that we used so far does not understand them. A theorem prover does. Install [Vampire](https://vprover.github.io) or [E](https://eprover.org).

We want to know: if NP is contained in BPP, does it follow that RP = NP *and* that the polynomial hierarchy is contained in P/poly? A prover needs a file with three parts.

**The laws and formulas.** They are already in *tptp/axioms.tptp*, in a format that provers read:

```
cp tptp/axioms.tptp question.p
```

**The facts.** The inclusions stated in the entries are not in that file, because a prover gets slow if it has to consider thousands of facts. We add those between the classes in question:

```
python3 tools/ask.py facts NP RP BPP PH P/poly >> question.p
```

**The question.** Append this line to *question.p* with a text editor. `=>` means "if ... then" and `&` means "and".

```
fof(question, conjecture, ('isSubClassOf'('NP', 'BPP') => ('isEqualTo'('RP', 'NP') & 'isSubClassOf'('PH', 'P/poly')))).
```

Now run one of the provers:

```
vampire question.p | grep "SZS status"
eprover --auto --tptp3-format -s question.p | grep "SZS status"
```

The answer contains the word `Theorem`, which means that the conjecture has been proved. The proof uses two conditional statements from the entry of BPP ("if NP ⊆ BPP, then RP = NP" and "if NP ⊆ BPP, then PH ⊆ BPP") and the fact that BPP is contained in P/poly.

If a conjecture does not follow, do not expect the answer "no". The prover will usually search until its time limit.


## Step 7. Browsing in Protégé

[Protégé](https://protege.stanford.edu) is the standard editor for OWL ontologies. It is good for looking around in an entry and for OWL queries. First merge the vocabulary, the laws and the entry of BQP into one file:

```
python3 tools/merge.py BQP > bqp.ofn
```

Open *bqp.ofn* in Protégé.

1. Go to the tab *Individuals* and select `BQP`. You see its description from the Zoo, its definition and its relations to other classes. Complexity classes are *individuals* here, not OWL classes. The [guide](guide.md#1-the-idea) explains why.
2. Choose *Reasoner > HermiT*, then *Reasoner > Start reasoner*. Relations that follow from the laws are now shown with a yellow background.
3. Open *Window > Tabs > DL Query*, tick *Instances*, and ask for all classes that contain BQP:

   ```
   inverse (isSubClassOf) value BQP
   ```

   The result includes PP and AWPP. Similarly, `isMemberOf value BQP` finds Factoring and the discrete logarithm.

The answers take into account only the entries that you merged. `python3 tools/merge.py > everything.ofn` merges all of them. That file also opens and can be checked for consistency, but queries over it are slow.


## Try it yourself

1. Is BPP contained in EXP? Which facts are used?
2. What is known about NP and EXP, in both directions?
3. Suppose NEXP = EXP. Which characterisations by interactive proofs would then describe the same class?
4. What is open about P?

<details>
<summary>Commands</summary>

```
python3 tools/ask.py why BPP EXP
python3 tools/ask.py compare NP EXP
python3 tools/ask.py suppose NEXP in EXP
python3 tools/ask.py open P
```

</details>


## Where to go next

* `python3 tools/ask.py` lists all commands, also `above`, `below` and `separations`, which list the neighbours of a class.
* The [guide](guide.md) explains how definitions, reductions, oracles and open problems are represented.
* The [reference](reference.md) lists all types and relations.
