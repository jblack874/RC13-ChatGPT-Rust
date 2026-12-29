# DEV05 · A second packing at the search root

This experimental branch keeps the DEV04.1 solver in [opt04.rs](src/bin/opt04.rs). The [candidate](src/bin/opt05.rs) tests one additional upper bound. The default executable and the DEV04.1 acceptance runner still exercise the original algorithm. Use the dedicated comparison below to run both.

## Why the bound works

Each retained set must omit at least one vertex from each original maximal edge or triangle. A packing of `p` disjoint constraints therefore gives an upper bound of `n − p` retained vertices. Two packings can overlap with each other. Take the stronger of their separate bounds. Adding their sizes could count the same omission twice.

1. Keep the DEV04.1 greedy witness and the packing in increasing order of size and then bit mask.
2. If a gap remains, count how many constraints intersect each constraint, including itself. Freeze the scores. Sort by increasing score, then size, then mask. Greedily take disjoint constraints in that order.
3. Use the improved bound when the expansion budget is zero or when it closes the gap at the root. Otherwise use the unchanged search, including the original ordering at every descendant.

On the path with edges `[[0,1],[0,2],[1,3]]`, taking the middle edge first gives one packed edge. The two end edges are disjoint. Together they bound retention by two, attained by keeping vertices 2 and 3.

Rust computes conflict counts by inclusion and exclusion on vertex and pair incidences. The [Python reviewer](cert05.py) directly counts intersecting pairs. The new proof record `[full_mask,-2]` is valid only as a single unexpanded root with a strictly improved upper bound and the original greedy witness. An open interval remains `HOLD_BUDGET`. All other records use the existing DEV04.1 rules. The independent subset-transform optimum and Python proof reviewer share a constraint builder. Small direct graph tests provide a separate check at this boundary.

## Reproduce the comparison

Run these commands in a fresh checkout with the toolchain described in the [README](README.md). A clean release build ties the executables to this checkout.

```powershell
cargo test --offline --locked
cargo build --release --bins --offline --locked
python -m unittest test_cert04 test_cert05 -v
python -u bench05.py
```

The [harness](bench05.py) fixes `whole04.sample(0)` through `whole04.sample(5999)` in seed order. Six synthetic families contribute 1,000 labeled inputs each. Repeated isomorphism classes are possible. It checks the compact sorted-key JSON digest of the input list and a second digest of independently derived per-seed expected values. The two expansion limits are 0 and 20,000 per graph. A single worker isolates changes to the algorithm.

| Measurement | Included | Excluded |
| --- | --- | --- |
| Native | Both policies compiled into opt05, graph analysis, search, proof construction, aggregate counters and deallocation | Reading and parsing preloaded inputs, output and Python |
| Persistent process | Original opt04 versus opt05, requests of 24 graphs, Python encoding, IPC, solver, proof transfer and reply decoding | Process launch, case generation and checking |

The comparison checks all four untimed replies per seed, then alternates AB and BA for six measured pairs per budget. Every timed batch must reproduce the checked proof digest. Native timings must reproduce the separate process totals. Lower elapsed time is better. The ratio is the baseline median divided by the candidate median. The two timing methods have different boundaries. Their difference is not an isolated estimate of serialization cost.

Read `report.json` and `cases05.json` under the newly printed evidence directory. The report records toolchains, source and binary digests, counters, warm timing samples and comparison columns. Treat shared-runner times as observations. A smaller proof tree alone does not establish a speedup on any platform. Keep machine-specific evidence private.
