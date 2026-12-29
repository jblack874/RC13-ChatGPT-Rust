# DEV06 draft · Independent transversals

An independent transversal selects one vertex per part with no edge between any two selected vertices. In this experiment each part has four vertices and the maximum allowed degree is two. The input has cross-part edges only. The Rust census emits one representative per isomorphism class under part permutations and permutations within parts. The [design review](REVIEW.md) describes which ideas from the contributed Gemini prototype survived review.

## Run in isolation

From the repository root with Python 3.12 or newer and an installed Rust toolchain, run the commands below. The optional last invocation repeats the small controls and extends the census to four parts.

```powershell
python -B -m unittest labs.test_harness -v
python -B -m unittest discover -s labs/itc -v
python -B -u labs/run.py
python -B -u labs/run.py --four
```

The lab uses its own Cargo lockfile and a unique build directory under ignored evidence. Each run records source and binary digests, outcomes, two serial generations per size, independent verification, timing and a checked audit archive. Determinism covers repeated serial invocations only. This experiment adds no data or timings to the DEV05 comparison.

## Scope and verification

The Rust generator enumerates **maximal** cross-part graphs under the degree cap. Adding an allowed edge cannot create a transversal. Any admissible graph extends to a maximal one on the same parts, so a verified minimum on this domain determines the minimum on the entire corresponding cross-part domain. Uniqueness among maximal representatives alone cannot establish uniqueness for every subgraph.

Degree-two components are paths, cycles or isolated vertices. Any two vertices of deficient degree in different parts must already be adjacent in a maximal graph. If such a pair exists it forms a single isolated edge, since each has degree at most one. Otherwise all deficient vertices belong to one part. The kernel builds component multisets with those endpoint restrictions, normalizes words under path reversal and cycle symmetries, and permutes part labels. Its stabilizer counts include interchangeable components.

The Python reviewer rebuilds the graph, rejects repeated classes and illegal edges, enumerates choices directly and computes automorphism orders by backtracking. For each class it adds the group order divided by the stabilizer order using integers. It compares this total and the regular subfamily with separate counts computed by degree-sequence recursion over labeled neighbor choices. It checks the four-block example of count 50, ring and edgeless controls. A missing class, an empty report or a wrong count blocks acceptance.

The only census sizes are two, three and optionally four parts at degree cap two. The separate count command accepts bounded cross-part inputs. Larger censuses, other modules, concurrent generation, checkpoint resumption and a general theorem remain outside this draft. No claim of mathematical novelty is made.
