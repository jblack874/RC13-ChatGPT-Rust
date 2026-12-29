# RC13 DEV-04 · Fixed-anchor graph experiments

DEV-04 measures how sharply matching bounds predict the number of vertices that must be removed from a synthetic graph. Rust computes exact answers in a persistent worker pool. Python independently computes profiles and checks finite graph catalogues.

## Run in VS Code

Open the folder containing `Cargo.toml` and `math_sprint.py`. Use Python 3.12 or newer and a stable Rust toolchain with Cargo. On Windows ARM64, `rustc -vV` should report `aarch64-pc-windows-msvc`. Install the MSVC ARM64 build tools and Windows SDK if the linker is missing.

Run this command in the integrated terminal.

```powershell
python -u math_sprint.py --seconds 600 --workers auto --resume
```

Allow about ten minutes plus any extra time needed for verification and packaging. Keep one run active per checkout. After an interruption, use the same command with the same source and settings to resume from a compatible checkpoint. Keep earlier evidence alongside the resumed run.

The runner checks known examples, conducts a finite census, calibrates the worker pool and searches seeded graphs for matching gaps and greedy losses. Review the final verdict and the new `evidence/DEV04_*_audit.zip`. Keep audit archives out of version control because logs can contain local paths.

## Interpret the results

Each graph has 4–20 vertices, four fixed anchors and no four-vertex clique. The retained vertices must avoid every maximal edge or triangle that touches an anchor in the original graph. Removing the anchors from each such constraint gives three cases.

- An empty constraint makes every choice infeasible, including retaining zero outside vertices.
- A singleton forces deletion of that vertex.
- Remaining pairs disjoint from forced deletions form the residual graph. Feasible outside sets are its independent sets, including any unconstrained outside vertices.

`profile[k]` counts feasible sets of exactly `k` outside vertices. The last nonzero entry gives the number of optimal choices. Its index gives the maximum retained size. The witness is one such set, encoded as a bitmask over original vertex labels.

| Metric | Calculation | Interpretation |
| --- | --- | --- |
| Matching gap | Minimum outside deletions − forced deletions − maximum residual matching size | How much the exact matching bound underestimates required deletions |
| Greedy loss | Maximum residual matching size − greedy matching size | How much the numeric pair-mask ordering costs |

For example, a residual five-cycle requires three deletions but has maximum matching size two. Its matching gap is one. Cases with an internal violation have no finite deletion optimum and are excluded from the gap histograms.

## Scope and reproducibility

The census fixes anchors 0–3. It covers 28,647 labelled graphs without a four-clique on 4–6 vertices and 6,229 cones over triangle-free labelled bases of order 0–6. In a cone, anchor 0 connects to every base vertex and the other anchors are isolated. The two catalogues overlap. The counts include different labellings. A minimum reported for the cone catalogue applies only to that family.

Seeded samples can repeat equivalent graphs. Compare implementations on identical inputs, worker widths and run conditions. Calibration measures the tested workload. Host CPU includes other applications, process CPU is measured in core equivalents, and sampled memory peaks can miss brief spikes. Linux and Windows x64 smoke tests supplement the full Windows ARM64 acceptance run.
