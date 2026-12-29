# DEV06 experimental harness review

The lab adapts ideas from the Gemini prototype for a bounded independent-transversal experiment. It uses a separate executable, Python checker and run directory. DEV05 timing and acceptance stay separate. The review below records issues found by source inspection. The original multi-module prototype has no execution claim here.

## Findings and design choices

| Observation in the prototypes | Consequence | Handling in this lab |
| --- | --- | --- |
| The multi-module launcher could return zero after a failed gate. The earlier launcher classified some failures as partial and returned success. | A scheduler could accept a failed run. | Gates record failure or a blocked dependency. An empty register or any non-passing entry yields HOLD. |
| One launcher marked determinism after a single execution. | A passing flag could lack a comparison. | The caller must compare actual outputs. A missing file or unsuccessful comparison fails the dependent work. |
| The original orbit check tested positivity of a floating-point sum. | A wrong stabilizer could survive the check. | Treat integer orbit mass and class identity as separate obligations. The checker controls which domains qualify. |
| The original result card was written before the last gate. | The archived status could differ from the terminal. | Seal the card after the last recorded gate, then verify the archive against the register. |
| The archive builder walked the repository and earlier runs. | It could package unrelated files. | Read only explicitly listed files in a fresh run directory. Exclude linked inputs, re-read every member and reject duplicate names. |
| Some Windows counter calls used default handle widths. Missing values could appear as zero. | Memory use could be understated. | Reuse the engine's explicit-width counter functions when available. Missing samples stay null. CPU and memory describe a single observed process per event. |
| Resume trusted batch names without rechecking their input and result bytes. | A changed job could reuse stale evidence. | This lab starts in an empty directory. Reuse requires a future input-bound checkpoint design. |
| The proposed degree-eight partition writer wrapped vertex indices modulo 128. Its checker did not reject every unsupported verdict. | Distinct partitions could serialize identically and unverified rows could inflate the checked count. | Leave this module outside the lab pending a variable-width format, complete per-job reconciliation and negative tests. |

## Evidence boundary

The launcher supplies the gate list and dependencies. The harness catches ordinary exceptions, writes indexed failures, and continues independent work. It emits progress on gate changes and at 15-second intervals during long commands. UTC and a fixed UTC−06:00 offset appear together. The offset never switches for daylight saving.

A checker subprocess must exit zero and emit one JSON object with a positive integral checked count and no conflicting status or reported failures. The harness validates the envelope. The mathematical checker must validate the actual inputs and outputs. The archive reader verifies membership, byte hashes and register consistency. Its detached SHA-256 digest supports byte comparison with a trusted copy. A hash alone cannot establish the provenance or mathematical truth of a claim.

Run the portable negative controls from the repository root.

```powershell
python -m unittest labs.test_harness -v
```

Keep raw run archives private. Error diagnostics can contain local paths. Review all public summaries before publication.
