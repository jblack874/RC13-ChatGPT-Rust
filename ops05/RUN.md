# RC13 DEV05 · PR 4 · Windows ARM64

The PR4 directory contains the unmodified Git tree for 143886eb35cd6bae13387ac125a0bd67992f927a. The controller and audit reader are separate. Extract once to a fresh, short path. Use the owner's PowerShell launcher or run the command below in the extracted directory.

```powershell
python -B -u run_hour.py
```

The default requests 3,600 seconds of experiments. Build and tests precede the clock. The controller completes any started paired block, then closes telemetry and reopens the audit for verification. Allow extra time for these steps. Keep the computer awake and powered. Avoid concurrent timed work. A fixed UTC−6 clock accompanies UTC in progress reports.

The first run executes the complete unchanged bench05.py with 6,000 graph seeds, both budgets and six paired rounds. After that, the controller alternates the original in-process Rust timer with persistent release processes at fixed and multicore widths. Each stress pass covers the same ordered graphs. Repeated visits are timing repetitions. They add no new graph cases. The controller verifies every batch against its initial proof digest after normalizing only the worker ID. No memory threshold ends the run. Keep the full dataset if RAM varies. Python orchestration and result hashing can limit all-core load.

Return the printed audit ZIP. It includes timings, source and binary hashes, per-seed results, progress and host samples. It contains no compiled binaries or whole project copy. The original bench verifies full proof replies online. Archive replay checks the recorded digests, counters, timings and all 6,000 reference optima. It cannot recover all transient proof bytes. The original Python reference and proof verifier share constraint construction.

```powershell
python -B review.py "path-to-audit.zip"
```

A controlled Ctrl+C normally produces a partial HOLD archive. A power cut or forced terminal close can leave only the per-block records. Rerun from a fresh extraction to avoid mixing clocks. The --smoke option is for CI and checks a short run. It never qualifies a one-hour result or an ARM64 result. Acceptance and merging remain separate decisions.
