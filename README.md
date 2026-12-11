# LIITOS Track 02: Coding Evaluation & RL Environments (`encode/httpx`)

Benchmark submission creating two original, non-overlapping, cross-component DeepSWE v1.1-style tasks in **`encode/httpx`** (`https://github.com/encode/httpx`), pinned at commit **`e347fb5e93b91f7cf63a575f595f33db8d90fe20`** (**BSD-3-Clause** license, preserved in [LICENSE.md](LICENSE.md)).

---

## Repository Structure

```text
.
├── LICENSE.md                          # encode/httpx BSD-3-Clause license
├── README.md                           # This report
├── eval_runs/                          # Saved solver diffs and verification summary
│   ├── summary.json
│   ├── httpx-retry-policy/hydrogen/run_{1,2,3}.patch
│   └── httpx-asgi-streaming/hydrogen/run_{2,3}.patch
└── tasks/
    ├── httpx-retry-policy/             # Task 1: Configurable HTTP Retry Policy
    │   ├── README.md
    │   ├── task.toml
    │   ├── instruction.md
    │   ├── environment/Dockerfile
    │   ├── solution/{reference.patch,solve.sh}
    │   └── tests/{test.sh,test_retry_policy.py}
    └── httpx-asgi-streaming/           # Task 2: Incremental ASGI Streaming & Lifecycle
        ├── README.md
        ├── task.toml
        ├── instruction.md
        ├── environment/Dockerfile
        ├── solution/{reference.patch,solve.sh}
        └── tests/{test.sh,test_asgi_streaming.py}
```

---

## Task Summaries

1. **`httpx-retry-policy`** ([tasks/httpx-retry-policy/](tasks/httpx-retry-policy/)):
   - **Scope:** Adds `httpx.Retry` (`_config.py`, `_types.py`, `__init__.py`) and integrates client-level & per-request retry orchestration into `Client` and `AsyncClient` (`_client.py`).
   - **Key Edge Cases:** `allowed_methods` gating, `Retry-After` (numeric seconds + HTTP-date + malformed fallback), exponential backoff with `max_backoff`, intermediate `Response.close()`/`aclose()` before sleep, non-replayable stream protection, `stream()` retry-before-yield, redirect/auth interaction, and `asyncio.CancelledError`/`trio.Cancelled` propagation.
2. **`httpx-asgi-streaming`** ([tasks/httpx-asgi-streaming/](tasks/httpx-asgi-streaming/)):
   - **Scope:** Upgrades `httpx.ASGITransport` (`_transports/asgi.py`) from full-body buffering to true incremental and bidirectional streaming. Zero file overlap with Task 1.
   - **Key Edge Cases:** Returning `Response` on `http.response.start`, duplex request/response streaming without deadlock, `HEAD` body suppression, `http.disconnect` signaling on early `aclose()`, task cleanup on caller cancellation, and `raise_app_exceptions` pre-start vs. mid-stream parity across both `asyncio` and `trio`.

---

## Environment & Reproducibility

- **Base Commit:** `e347fb5e93b91f7cf63a575f595f33db8d90fe20`
- **Dependencies:** `httpx[brotli,cli,http2,socks,zstd]`, `pytest==8.4.1`, `trio==0.31.0`, `trustme==1.2.1`, `uvicorn==0.38.0`, `chardet==5.2.0`, `"click<8.3"` (pinned `<8.3` because Click 8.3 emits a `DeprecationWarning` in `isolated_filesystem()` that trips `pyproject.toml`'s `filterwarnings = ["error"]` in `tests/test_main.py::test_download`).
- **Running the Verifier:**
  ```bash
  APP_DIR=/path/to/clean/httpx PYTEST_BIN=pytest LOG_DIR=/tmp/logs \
    bash tasks/<task-id>/tests/test.sh
  ```
  - **Baseline QC (untouched base):**
    - `httpx-retry-policy`: `reward=0` (`new_tests_rc=1`, 24/24 failed; `regression_tests_rc=0`, 1,412 passed, 1 skipped, 5 deselected).
    - `httpx-asgi-streaming`: `reward=0` (`new_tests_rc=1`, 10 failed, 6 passed; `regression_tests_rc=0`, 1,412 passed, 1 skipped, 5 deselected).
  - **Oracle QC (`solution/solve.sh` applied):**
    - `httpx-retry-policy`: `reward=1` (`new_tests_rc=0`, 24/24 passed; `regression_tests_rc=0`, 1,412 passed; 3x flakiness re-runs: 0.54s, 0.67s, 0.46s).
    - `httpx-asgi-streaming`: `reward=1` (`new_tests_rc=0`, 16/16 passed across `asyncio` & `trio`; `regression_tests_rc=0`, 1,412 passed; 3x flakiness re-runs: 0.26s, 0.27s, 0.39s).

---

## Evaluation Results

> **Note:** Sample sizes are `n=3` for `httpx-retry-policy` and `n=2` for `httpx-asgi-streaming` (`n < 5`), so all metrics below are **provisional**.

### Summary Table (`pass@1` and `pass@3`)

| Task ID | Model | Harness | Budget | Valid Runs (`n`) | Passes (`c`) | `pass@1` | `pass@3` | Notes |
|---|---|---|---|---:|---:|---:|---:|---|
| `httpx-retry-policy` | Gemini 4 Hydrogen (Medium) | Antigravity Subagent | 900s | 3 | 3 | `1.00` | `1.00` | Provisional (`n=3`); spec was very prescriptive |
| `httpx-asgi-streaming` | Gemini 4 Hydrogen (Medium) | Antigravity Subagent | 900s | 2 | 0 | `0.00` | `N/A` (`n<3`) | Provisional (`n=2`); meets `<0.40` target |

Formulas: $\text{pass@1} = \frac{c}{n}$, $\text{pass@3} = 1 - \frac{\binom{n-c}{3}}{\binom{n}{3}}$ (for $n \ge 3$).

### Per-Run Log (Valid Runs)

| Task ID | Model | Run ID | Reward | New Tests | Regression Tests | Root Cause / Attribution |
|---|---|---|---:|---|---|---|
| `httpx-retry-policy` | Hydrogen | `run_1` | `1` | `0` (all passed) | `0` (all passed) | Clean implementation |
| `httpx-retry-policy` | Hydrogen | `run_2` | `1` | `0` (all passed) | `0` (all passed) | Clean implementation |
| `httpx-retry-policy` | Hydrogen | `run_3` | `1` | `0` (all passed) | `0` (all passed) | Clean implementation |
| `httpx-asgi-streaming` | Hydrogen | `run_2` | `0` | `1` (2 failed, 14 passed) | `0` (1,436 passed) | Failed `test_mid_stream_exception_raise_true[asyncio]` & `[trio]`: used `ASGITransport.__aenter__`/`__aexit__` with `anyio.TaskGroup`, causing `RuntimeError` to be wrapped in `ExceptionGroup` on client exit |
| `httpx-asgi-streaming` | Hydrogen | `run_3` | `0` | `1` (2 failed, 14 passed) | `0` (1,438 passed) | Same defect: `ASGITransport.__aenter__` `TaskGroup.__aexit__` wrapped `RuntimeError` in `ExceptionGroup` |

### Invalid Runs Log (Excluded from `n`)

- **10 `pro` runs (`httpx-retry-policy` `run_1..5`, `httpx-asgi-streaming` `run_1..5`):** Excluded due to `RESOURCE_EXHAUSTED (code 429): Individual quota reached` (9 runs) and user cancellation (1 run).
- **1 `hydrogen` run (`httpx-asgi-streaming` `run_1`):** Excluded due to user cancellation before completion.
- **Verifier bug caught & fixed during evaluation:** `tests/test.sh` originally relied on `pytest` without setting `PYTHONPATH="$APP_DIR"`, which caused editable-installed `httpx` in `/tmp/httpx/venv` to shadow `$APP_DIR`. Fixed by exporting `PYTHONPATH="$APP_DIR${PYTHONPATH:+:$PYTHONPATH}"` in both `test.sh` scripts before re-running all 5 patches.

### Hill-Climbing & Calibration Notes
- **`httpx-asgi-streaming`** (`pass@1 = 0.00`, provisional `n=2`) demonstrates genuine async-lifecycle difficulty (`ExceptionGroup` wrapping vs. direct exception propagation across `asyncio` and `trio`).
- **`httpx-retry-policy`** (`pass@1 = 1.00`, provisional `n=3`) was solved on all 3 attempts because `instruction.md` spelled out the exact `Retry` signature, defaults, and edge-case rules. To lower `pass@1` below `<0.40` without tightening tests unfairly, future calibration would remove prescriptive edge-case hints from `instruction.md` and/or add realistic cross-request retry budget (`timeout` deadline across attempts).

---

## Time Spent & Limitations

- **Actual Active Engineering Time:** ~35 minutes across planning (~15 min), Task 1 (~6 min), Task 2 (~4 min), and Task 3 verification/reporting (~10 min), well within the 2-hour target / 3-hour hard-stop (wall-clock span was longer due to a 4-hour API quota reset wait and overnight pause).
- **Limitations:**
  - Sample sizes (`n=3` and `n=2`) are below 5 and only tested on one available model (`Gemini 4 Hydrogen Medium`) because `pro` hit 429 quota limits and `claude`/`codex` CLIs are not installed in this environment.
  - Docker daemon socket is permission-restricted in this environment, so `Dockerfile`s were authored to spec and verified via an isolated Python 3.12 `venv` rather than `docker build`.
  - `gh` CLI and GitHub credentials are not configured in this environment, so the repository is committed locally and ready to push to a private GitHub repo with collaborator `adit294`.
