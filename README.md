# RC13 · Exact graph search in Rust and Python

[![Synthetic acceptance](https://github.com/jblack874/RC13-ChatGPT-Rust/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/jblack874/RC13-ChatGPT-Rust/actions/workflows/ci.yml)

**How many vertices can we keep without retaining an entire maximal edge or triangle?** RC13 studies this question on small, synthetic graphs. Rust searches for witnesses and rules out infeasible sizes. Python builds experiments, checks results independently and records the evidence needed to repeat a run.

[Quick start](#quick-start) · [Problem definition](#problem-definition) · [Worked example](#worked-example) · [Verification](#verification) · [Measurements](#measurements) · [Research directions](#research-directions)

| Milestone | Scope | Evidence |
| --- | --- | --- |
| DEV01 | Graph statistics and bounded subset decisions | 416 differential cases in the DEV03 regression |
| DEV02 | Fixed anchors, deletion certificates, ordered batches, local workbench | 1,539 distinct cases checked with one and four native workers |
| **DEV03 · main** | Seeded native sweeps and restartable experiments | [Merged change](https://github.com/jblack874/RC13-ChatGPT-Rust/pull/1) and Windows ARM64 execution |
| **DEV04 · experimental** | Whole-graph optimum certificates, anchor profiles and one-edge transitions | [Draft development and validation](https://github.com/jblack874/RC13-ChatGPT-Rust/pull/2) · ARM64 owner review pending |
| **DEV05 · experimental** | Conflict-ordered root packing and verification | [Matched 6,000-input experiment](DEV05.md) with separate native and process timings |

The badge tracks the short integration workflow on `main`. Hardware acceptance, mathematical verification and merging are separate decisions.

## Quick start

Use a fresh checkout. In VS Code, choose **File → Open Folder** and select the directory containing `Cargo.toml`. Open **Terminal → New Terminal**. The engine uses the Python and Rust standard libraries. Cargo builds from the checked-in lockfile with network access disabled.

| Requirement | Configuration |
| --- | --- |
| Python | 3.10 or newer for the baseline. The workflow exercises 3.12. |
| Rust | Stable toolchain with Cargo, Rust 2021 edition, minimum declared version 1.70 |
| Windows ARM64 | MSVC ARM64/ARM64EC build tools, Windows SDK and the `aarch64-pc-windows-msvc` Rust host. Check with `rustc -vV`. |
| Linux | A native linker and standard build tools. The workflow also runs on Ubuntu. |
| Storage | A writable checkout for `target/` and local `evidence/`. Use one active run per checkout. |

```powershell
git clone https://github.com/jblack874/RC13-ChatGPT-Rust.git
Set-Location RC13-ChatGPT-Rust
python --version
rustc -vV
cargo --version
python start.py
python -m rc13 demo --input fixtures/example.json
```

If the project is already open at its root, start at `python --version`. The `start.py` command builds the native kernel and runs the DEV01 and DEV02 qualification suite. Its DEV02 completion label identifies that suite. Use `sprint.py` for the DEV03 experiment.

<details>
<summary>More commands, local workbench and troubleshooting</summary>

```powershell
python -m rc13 reference --input fixtures/example.json
python -m rc13.batch_cli fixtures/batch_example.json --workers 4
python -m rc13.workbench
```

The workbench binds to `127.0.0.1:8765` by default. Use **Ctrl+C** to stop it. The reference command works without a native binary. Native commands require a release build and report an error if it is missing.

For a missing `link.exe`, add **Desktop development with C++** and the architecture-specific MSVC tools through Visual Studio Installer. Restart the terminal after installation. VS Code is the editor. The linker comes from the build tools.

</details>

## DEV04 research candidate

Run this section only on the DEV04 branch or its verified release package, from the folder containing `math_sprint.py`. The previous commands exercise the accepted baseline. Use a separate checkout with Python 3.12 or newer. No extra Python packages are required.

```powershell
python -u math_sprint.py --seconds 1500 --workers auto --resume
```

The target is approximately 25 minutes. Fixed checks always finish before time-limited sampling. A finite seed cap can end sampling earlier. A compatible interrupted run resumes from completed batches after checking source, native hashes and settings. Progress includes host counters and verified counts. The final private archive contains a summary, numerical results, example proofs, checksums and logs. To replay selected proofs locally, run the following from the same verified source.

```powershell
$Audit = Get-ChildItem ./evidence/DEV04_*_audit.zip | Sort-Object LastWriteTime -Descending | Select-Object -First 1
python review04.py $Audit.FullName
```

| Question | Method | Independent check |
| --- | --- | --- |
| What is the largest feasible set in the original graph? | [Rust optimizer](src/bin/opt04.rs) branches on a violated constraint, splits disconnected components and packs disjoint constraints. | [Python checker](cert04.py) replays each upper bound and checks the witness, then computes the optimum with a two-half subset transform. |
| Can adding an edge change the optimum in either direction? | [Transition census](transitions04.py) tests all single-edge additions that stay within the labeled, four-clique-free domain through order six. | [Whole-graph census](optgates04.py) compares Rust optima with direct subset enumeration and separate Python optimization. |
| How many outside sets survive at each size? | [Rust profiles](src/bin/math04.rs) enumerate feasible sets. | [Python recurrence](cover04.py) computes the independence polynomial. [Finite catalogues](catalog04.py) add literal checks. |

A witness proves a lower bound. A packing of disjoint constraints bounds the number that can remain. Branching takes the largest child bound, while disconnected constraints allow addition of component bounds plus isolated vertices. [The checker](cert04.py) rejects bad branches, missing children and unreachable records. Only a validated witness and a matching upper bound close a native optimum. A surviving interval remains unresolved even if another method finds the exact answer.

For example, adding a diagonal to a four-cycle turns four maximal edges into two maximal triangles and increases retention from two to three. Closing a five-vertex path into a cycle reduces retention from three to two. These [constructive examples](whole04.py) disprove monotonicity in either direction under edge addition. Holding the original forbidden sets fixed during a search remains essential.

Trials use labeled inputs. The anchor catalogues overlap and are separate from the whole-graph census. Timed trials preserve aggregate counts, reproducible seed ranges and selected proofs. They do not retain a full trace for every seed. Independent Python optimization and certificate replay share the Python constraint builder. Literal finite checks provide a third method on small inputs.

## Problem definition

Let $G=(V,E)$ be a simple undirected graph with labels $0,\ldots,n-1$. Submit each edge once with $u<v$. On a $K_4$-free graph, define $\mathcal{F}(G)$ to contain every triangle and every edge whose endpoints have no common neighbor. These are precisely the inclusion-maximal cliques of size two or three. **Maximality is evaluated in the original graph.** Isolated vertices impose no constraint.

| Problem | Input | Success condition |
| --- | --- | --- |
| Whole graph | $0\le n\le20$ and $0\le k\le n$ | A set $S$ of size $k$ contains no member of $\mathcal{F}(G)$. |
| Four fixed anchors | $4\le n\le20$, four distinct anchors $A$, and $0\le k\le n-4$ | An outside set $S\subseteq V\setminus A$ of size $k$ avoids every projection $F\setminus A$ with $F\cap A\ne\varnothing$. |

For fixed anchors, constraints wholly outside $A$ are ignored. An empty projection is an internal violation. A singleton forces the removal of that vertex. Delete residual pairs incident to forced vertices, then interpret the remaining pairs as edges of a conflict graph. The allowable outside sets are exactly its independent sets on the unforced vertices.

The main use cases are testing how tight a bound is, constructing counterexamples to proposed invariants, and comparing exact algorithms against independently derived answers. Ordinary independent sets arise on triangle-free graphs. A triangle can retain two of its vertices under the whole-graph rule.

## Worked example

[The five-vertex fixture](fixtures/example.json) consists of a triangle and a disjoint edge.

```json
{"n":5,"edges":[[0,1],[0,2],[1,2],[3,4]],"k":3,"budget":100000}
```

Selected fields from the native result for this fixture are shown below. Vertex $i$ corresponds to bit $2^i$.

```json
{"degrees":[2,2,2,1,1],"triangles":[7],"maximal_23":[7,24],"status":"FOUND","witness":22}
```

Mask `22` selects vertices 1, 2 and 4. At most two vertices can come from the triangle and at most one from the edge. This proves three is optimal for this graph. Another implementation can return mask `11` for the equally valid set of vertices 0, 1 and 3.

<details>
<summary>How the fixed-anchor bound works</summary>

Take anchors 0–3, outside vertices 4 and 5, and edges `[[0,4],[0,5],[4,5]]`. The triangle projects to the pair $\{4,5\}$. Keeping one outside vertex is feasible. Keeping both leaves no deletion budget, yet at least one deletion is necessary.

More generally, let $D$ be the forced vertices and $M$ a matching in the residual graph. Each disjoint edge requires a different deletion, so any feasible solution deletes at least $|D|+|M|$ vertices. A bound exceeding $n-4-k$ certifies infeasibility. Otherwise further search may be necessary.

A five-cycle illustrates why even a maximum matching can leave a gap. It has a matching of size two and no larger one because there are only five vertices. An independent set uses at most two vertices around the cycle, so a minimum cover needs three. This argument concerns the residual five-cycle.

</details>

## Architecture

```mermaid
flowchart TD
    A["CLI or local workbench"] --> B["Python input validation"]
    B --> C["Rust executable"]
    B --> D["Python reference oracle"]
    C --> E["Graph analysis and exact search"]
    E --> F["Compare status, witness and bounds"]
    D --> F
    F --> G["Result and local evidence"]
```

This diagram shows a verified job. Python communicates with native executables through standard input and output. A batch amortizes process startup across multiple jobs. Rust uses integer masks for vertices, adjacency and forbidden sets. The decision solver branches on the vertices of a violated constraint. Every feasible subset must omit at least one of them. It caches exhausted states and stops at the requested node budget.

<details>
<summary>Repository map and entry points</summary>

| Path | Responsibility |
| --- | --- |
| [Cargo.toml](Cargo.toml) · [Cargo.lock](Cargo.lock) | Native targets and dependency lock |
| [src/lib.rs](src/lib.rs) | Adjacency, triangle support, clique tests and bounded subset search |
| [src/anchor.rs](src/anchor.rs) | Projection, forced deletions and greedy matching certificates |
| [src/batch.rs](src/batch.rs) · [src/main.rs](src/main.rs) | Ordered native batches and request parsing |
| [src/bin/sweep.rs](src/bin/sweep.rs) | Seeded bipartite sweep with known answers |
| [rc13/](rc13/) | Python interface, independent oracles, validation and local UI |
| [fixtures/](fixtures/) · [tests/](tests/) | Example requests and regression tests |
| [start.py](start.py) · [sprint.py](sprint.py) | Baseline verification and extended DEV03 runs |
| [.vscode/tasks.json](.vscode/tasks.json) · [CI workflow](.github/workflows/ci.yml) | Editor tasks and automated integration checks |

</details>

## Verification

```mermaid
flowchart TD
    A["Check tools and run unit tests"] --> B{"Release build available?"}
    B -->|Yes| C["Compare with independent references"]
    B -->|No| D["Mark dependent checks blocked"]
    C --> E["Calibrate and run seeded trials"]
    D --> F["Collect logs and telemetry"]
    E --> F
    F --> G["Verify local archive and report disposition"]
```

| Outcome | What it establishes |
| --- | --- |
| `FOUND` | Verify the witness cardinality, vertex domain and every original forbidden constraint. |
| `EXHAUSTED` | The solver ruled out the requested size. Independent confirmation requires replay, a valid bound or a separate exhaustive check. |
| `HOLD_BUDGET` | The budget expired before a decision. Feasibility remains open. |
| `NOT_APPLICABLE` | The graph contains a four-clique and falls outside the supported search predicate. |
| Run-level `PASS` or `HOLD` | The requested engineering checks completed successfully or need review. A deliberately tested budget hold can be a correct outcome. |

The DEV03 acceptance run compared 416 baseline cases and 1,539 batch cases with Python references. It also checked 40 larger anchor cases, evenly split between feasible and infeasible outcomes. Its native sweep constructs bipartite graphs with a perfect matching. One shore supplies a witness of size $m$, and the $m$ matched pairs exclude size $m+1$. These known answers let the sweep check classifications without a separate exhaustive Python search per seed.

<details>
<summary>Reproduce a run and interpret the audit</summary>

```powershell
python -m unittest discover -s tests -v
cargo test --offline --locked
cargo build --release --bins --offline --locked
python -m rc13.benchmark
python -u sprint.py --seconds 30 --workers 2
python -u sprint.py --seconds 600 --workers auto --resume
```

Record the source revision, toolchain, worker count and budget when comparing results. Keep the same source and settings for a restart. A time-limited run can cover a different number of seeds on a different machine.

DEV03 stores a gate register, build logs, sample history, run summary and checksums under `evidence/`. The ZIP is checked after creation. Host CPU and available memory include other applications. Keep raw archives private. Publish only reviewed aggregates stripped of local paths and identifiers.

</details>

## Measurements

One DEV03 run used Windows 11 ARM64, a Snapdragon X processor with 10 logical CPUs, approximately 15.6 GiB of RAM, Python 3.14.7 (x64) and native Rust 1.101.0 (ARM64 MSVC). The source was compared retrospectively with the [reviewed DEV03 revision](https://github.com/jblack874/RC13-ChatGPT-Rust/commit/a8b3edf2148fb85c606cafb6f85bedb3127b7905). The run did not embed a build-time Git attestation.

| Matched workload | Python oracle | Rust, 1 worker | Rust, 4 workers | Rust, 10 workers |
| --- | ---: | ---: | ---: | ---: |
| 64 decision jobs, median of 3 | 111.073 ms | 15.400 ms | 17.212 ms | — |
| 512 seeded calibration jobs, median of 3 | — | 27.626 ms | 17.116 ms | 21.409 ms |

The 64-job [benchmark](rc13/benchmark.py) rotates the timing order. Rust timings include validation, process startup and JSON handling. The implementations use different exact algorithms. The faster worker count changed with the workload.

The sustained native sweep used 10 workers and advanced through **79,150,592 seed evaluations in 588.075 seconds**. This counts generated trials. It does not measure distinct graph classes or independently replayed proofs. Neither table nor sweep establishes performance on the experimental DEV04 workloads.

## Research directions

- **Bound quality.** Measure how much is lost to greedy pair selection and how much remains after computing a maximum matching. Keep the two gaps separate.
- **Optimality evidence.** Pair constructive witnesses with independently replayable upper bounds. Preserve both bounds when a budget expires.
- **Structure.** Study component separability, vertex relabeling and changes to clique maximality after adding an edge.
- **Scope.** Exact search is exponential in the worst case. The supported order stops at 20. Finite catalogues count labeled inputs, and samples may repeat isomorphic graphs. Larger orders, historical targets and general-purpose proof checking have no acceptance here.

### Independent comparisons

[RC13 ResearchEngine Benchmarks](https://github.com/jblack874/RC13-ResearchEngine-Benchmarks) maintains the common baseline, independent experimental branches and comparison harness. This repository owns the primary engine and its own version sequence. Compare only matched inputs, hardware, budgets and revisions. Timings and acceptance decisions from the comparison project stay with those builds.

## Experimental branch work

[DEV06 lab](labs/README.md) adds a bounded independent-transversal census with an independent Python reviewer. The [DEV05 hour runner](ops05/RUN.md) is a separate companion. Build the exact PR 4 distribution from a checkout containing its commit with `python ops05/package.py`. The extension preserves the measured source tree and does not include lab code in the timed package.
