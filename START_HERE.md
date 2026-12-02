# RACO–FRESCO baseline comparison

Read the five-page results report in `report/`. The editable Word copy accompanies the PDF. `EdgeCloudSim/` is a complete runnable copy of the uploaded thesis repository with the changes applied. It uses the original JARs, XML inputs and workload generator. `results/` contains the completed experiment. You can inspect those files immediately.

## Run on Windows

Use a JDK 21 installation and Python 3.9 or newer. The runner and statistical analysis use only the Python standard library. From the folder containing the downloaded ZIP, use a fresh extraction directory.

```powershell
Expand-Archive -LiteralPath .\FRESCO_EdgeCloudSim_Replication.zip -DestinationPath .\FRESCO-study
Set-Location .\FRESCO-study
java -version
py -3 .\EdgeCloudSim\evaluation\run.py plan
py -3 .\EdgeCloudSim\evaluation\run.py pilot --out .\rerun
py -3 .\EdgeCloudSim\evaluation\run.py all --out .\rerun --jobs 2
py -3 .\EdgeCloudSim\evaluation\analyze.py --out .\rerun
Get-Content .\rerun\tables\checks.json
```

On Linux or macOS, extract the archive, open its root and run the same Python scripts with `python3` and forward slashes. Use a new results folder when changing Java or source. For an interrupted batch with the same source and Java, repeat the run command. Each task file is published only after its Java summary matches its contents. Run the pilot before analysis because the audit also checks the archived seed-42 trace.

The expected counts are 36 production settings, 1,080 production runs, 120 distinct workloads, 302,550 task rows, 270 matching archived Full RACO production traces, 120 matched shortest-completion load-run count vectors and zero pending assignments. Six seed-42 pilot runs are additional. They do not enter any interval.

## Integrate with an existing Git clone

The complete runnable copy is ready to use. For a Git-tracked version, `integration.patch` applies to the uploaded base commit `c1281ee87799e260d559cbad17cb4ff636ca9c06`. It adds the Java changes and evaluation scripts, including archived checks. From the extracted study root in PowerShell, substitute the path to your existing clone.

```powershell
$patchFile = (Resolve-Path .\integration.patch).Path
git -C D:\Thesis\EdgeCloudSim worktree add -b evaluation/fresco-v1 D:\Thesis\EdgeCloudSim-fresco c1281ee87799e260d559cbad17cb4ff636ca9c06
git -C D:\Thesis\EdgeCloudSim-fresco apply --check $patchFile
git -C D:\Thesis\EdgeCloudSim-fresco apply $patchFile
git -C D:\Thesis\EdgeCloudSim-fresco status --short
```

## Where the implementation lives

The Java entry point is `edu.boun.edgecloudsim.applications.tutorial3.RacoScenario`. The default remains Full RACO. The runner passes `-Draco.policy=FRESCO` to run FRESCO. Java files below live under `src/edu/boun/edgecloudsim/applications/tutorial3/`.

| File | Responsibility |
|---|---|
| FrescoPolicy.java | Computes the network-wide kth reputation threshold, battery and storage checks, timing/energy/price score, deterministic minimizer and optional physically feasible fallback. |
| RacoOrchestrator.java | Shares WLAN, execution, RAM, availability, compatibility and verified-deadline checks across policies. Routes FRESCO candidates to the finite-choice optimization. |
| RacoServer.java | Updates the fixed-point FRESCO reputation on observed terminal feedback. Tracks storage held by booked tasks until CPU completion. Full RACO uses its original decayed Beta evidence and admission cap. |
| RacoBroker.java and RacoTrace.java | Implement the common delayed verifier and timeout lifecycle, fault process and per-offer event record. |
| evaluation/run.py | Compiles the scenario, selects settings and runs one isolated Java process per policy and seed. |
| evaluation/analyze.py | Checks outcomes, timing, reputation, candidate choice, battery arithmetic, matched inputs, archived traces and severity controls. Produces the comparison tables. |

For an individual FRESCO policy, `-Dfresco.k=5` is the default threshold setting, `-Dfresco.k=2` activates filtering in the three-host pool, `-Dfresco.fallback=true` permits the best remaining physically feasible host after reputation filtering fails, and `-Dfresco.requireCorrect=true` gives invalid results zero timing reward. The specified design uses the variants separately. The score weights are 0.5, 0.4 and 0.1. Optional experiment rates `fresco.cpuRate`, `fresco.storageRate` and `fresco.edgeRate` default to zero, matching the uploaded free datacenter. They are explicit FRESCO rates with units documented in the Java source. Editing the XML tariffs alone does not change them.

## Experiment design

| Part | Varied | Held fixed |
|---|---|---|
| A, load | 6, 12, 24, 36 devices | 3 s added report delay, severe fault |
| B, delay | 0, 1, 3, 6 s | 12 devices, severe fault |
| C, fault | Normal, mild, severe | 12 devices, 3 s delay |
| Threshold and feedback sensitivities | k=1 at reference, k=2 with feasible fallback and k=2 with correctness-required reward at all four delays | 12 devices, severe fault |
| Original D, RACO ablations | All archived settings paired to the two FRESCO baselines | FRESCO has no RACO decay or cap parameter, so its existing matched reference runs are reused |

A–C share one reference cell. Each of Full RACO, default FRESCO and strict k=2 FRESCO spans nine unique conditions. The sensitivities add nine more policy/configuration cells. The 36 cells use seeds 1001–1030. No hyperparameters were fitted to those seeds. The top-k threshold includes all three registered hosts, including a host that does not support the current application. Ties at the threshold pass. Fallback and correctness-aware results are labeled separately.

## Read the tables

| File under results/tables | Contents |
|---|---|
| settings_summary.csv | One row per policy/configuration. Start here to browse the means. |
| policy_means.csv | Means and pointwise 95% intervals for each setting and metric. |
| paired_differences.csv | Full RACO minus each available baseline, computed within seed. |
| paired_interactions.csv | Paired change in that difference relative to zero delay or normal service. |
| archived_A_to_D_comparisons.csv | Each of the 46 archived configurations minus each FRESCO baseline under its matched external condition. Archive identifiers retain the original setting and stage labels. |
| run_metrics.csv | Counts, workload fingerprints and metrics at the seed level. |
| pilot.csv and checks.json | Pilot outcomes and audit totals. |

`usable`, `failed` and `refused` are per 100 offered tasks and sum to 100 before rounding. `assigned_success` is a percentage of assigned tasks. `accepted_latency` and `accepted_p95` are measured in seconds among usable completions. `mean_pending` is time-averaged unresolved work over 180 s. `post_h1` uses all post-change offers as denominator. `post_h1_share` uses post-change assignments. `fallback` is the percentage of all offers routed through the optional fallback. The SD and confidence intervals use independent seed-level observations. Raw task rows are not independent replications.

The task traces distinguish `REP_FILTER`, `FRESCO_RESOURCE`, `NO_FEASIBLE` and `CAP_FULL`. In the Java console the original aggregate `NoFeasible` also counts reputation and FRESCO-specific resource refusals. Use the disaggregated CSV columns for analysis. `fresco_pool` lists host:reputation before each connected decision, and `fresco_candidates` lists host:delivery seconds:joules:price after the shared feasibility and FRESCO resource checks. Vertical bars separate hosts. A blank pool means the decision ended before FRESCO received a connected candidate pool. Blank event fields indicate that an event did not apply.

## Model sources and scope

The attached paper is J. Zilic, V. De Maio, S. Ilager and I. Brandic, “FRESCO: Fast and Reliable Edge Offloading With Reputation-Based Hybrid Smart Contracts,” IEEE Transactions on Services Computing, 2025. [Published article](https://doi.org/10.1109/TSC.2025.3609833)

Pinned author source includes the [decision engine](https://github.com/jzilic1991/hybrid-edge-blockchain/blob/798d334ac28ff3f826dd983108b789197c2f304b/src/smt_ode.py), [energy model](https://github.com/jzilic1991/hybrid-edge-blockchain/blob/798d334ac28ff3f826dd983108b789197c2f304b/src/models.py), [settings](https://github.com/jzilic1991/hybrid-edge-blockchain/blob/798d334ac28ff3f826dd983108b789197c2f304b/src/util.py), [incentive calculation](https://github.com/jzilic1991/hybrid-edge-blockchain/blob/798d334ac28ff3f826dd983108b789197c2f304b/src/ode.py) and [reputation contract](https://github.com/jzilic1991/hybrid-edge-blockchain/blob/798d334ac28ff3f826dd983108b789197c2f304b/contracts/Reputation.sol).

The implementation specializes the paper’s mathematical scheduling rule to the thesis workload. It uses measured device delivery time for the timing incentive. The public Python code passes its selected metrics into the incentive function. This port keeps a common single-attempt verifier and the same report delay for both policies. It evaluates scheduling choices, usable results and failures. It does not measure blockchain security, gas, solver speed, monetary advantage, battery lifetime under hardware measurement, multilayer offloading or the paper’s native DAG benchmark.
