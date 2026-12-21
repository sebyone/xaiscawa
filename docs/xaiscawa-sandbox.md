# xaiscawa — the snippet sandbox: executing model-authored access code

> Version 0.1.0 baseline · Python ≥ 3.10 · MPL-2.0
>
> Written for: xaiscawa maintainers and integrators who turn on the **incremental
> harvesting** layer (`raccolta`) and want to run compiled **snippets**. It explains
> what a snippet is, the execution model, the threat model, and how to run snippets
> safely — with the bundled in-process executor for trusted code, and with an
> **external sandbox** for anything else.

**⚠️ Read this before setting `raccolta.esecutore_abilitato = True`.** A snippet is
**model-authored Python**. The bundled `EsecutoreRistretto` is a *hardening layer,
not a security boundary*: Python cannot be fully sandboxed in-process. Treat
in-process execution as safe only for code you trust (your own compiler + model,
inputs you control). For untrusted input or production, run snippets in an
**external sandbox** (a separate process with OS limits, a container, a microVM, or
a provider code-execution service) via a custom `Esecutore`.

---

## 1. What a snippet is, and why it needs a sandbox

xaiscawa navigates with the LLM **in the loop at every step** (open → render to the
«vus» text → ask the model for the next action → repeat). A successful run deposits
reusable knowledge: context notes, query recipes, weighted registry steps, and the
resolved content language. The **harvesting layer** (`xaiscawa/raccolta.py`, optional,
off by default) lets the LLM compile that knowledge **once** into a small Python
*access snippet* that reproduces the path to a source's data **without the model at
run time**, and then runs that snippet on a schedule to build data cards and lists
incrementally.

```
  goal ─▶ Navigatore ─▶ «vus» ⇄ LLM (per step) ─▶ target ─▶ knowledge (notes, recipe, weights, lingua)
                                                              │
                        Compilatore: knowledge ─▶ LLM once ─▶ Snippet (Python `accedi(ctx)`)
                                                              │
                        Pianificatore: run due snippets  ─▶ records ─▶ DataCard[] / DataList
                        (NO LLM at run time; cursor-based incremental deltas)
```

The compiler **produces and stores** code; it never runs it. Running that code is a
separate, security-sensitive step — this sandbox — because the snippet body is
written by a language model and must be treated as **untrusted input**, exactly like
any other model output that could be executed.

The snippet contract is a single pure function:

```python
def accedi(ctx):
    """Return a list of record dicts for this source. `ctx` is the ONLY I/O a
    snippet gets: ctx.fetch, ctx.estrai, ctx.params, ctx.cursore, ctx.carta, …"""
    out = []
    for p in range(ctx.params.get("pagine", 1)):
        url = ctx.url_elenco(pagina=p)              # from the stored query recipe
        stato, html = ctx.fetch(url, ctx.timeout) or (0, "")
        if stato != 200:
            break
        pagina = ctx.estrai(html, url, stato)       # the bundled «vus» extractor
        for voce in ctx.seleziona(pagina):          # selectors from the notes
            out.append(ctx.carta(voce))             # one record per card
    return out
```

A snippet **imports nothing** and reaches nothing but `ctx`. `ctx` (a
`ContestoSnippet`) wraps the **injected** `fetch` (already behind the fetcher's SSRF
guard and the `Fonti` blacklist), the bundled `estrai`, the stored params and the
incremental cursor. That capability narrowing is the first line of defence — but it
is not the boundary (see §4).

---

## 2. The execution model (two gates, one pluggable executor)

Execution is gated **twice** and performed by a **pluggable** executor, so running
snippet code is never the default and is always the integrator's explicit choice.

| Layer | Config | Default | Effect |
|---|---|---|---|
| Harvesting layer | `raccolta.attiva` | `False` | With it off, no snippets, no scheduler — xaiscawa behaves exactly as before. |
| Execution master gate | `raccolta.esecutore_abilitato` | `False` | Even with the layer on, no snippet runs unless this is `True`. The bundled executor refuses to run otherwise. |
| Executor | injected `Esecutore` | none | `Pianificatore` runs no code unless you inject an executor (or pass your own `produttore`). |

The pieces:

- **`Esecutore`** — the executor interface. One method, `esegui(snippet, ctx) ->
  list`. Implement it over whatever isolation you trust (§5) and inject it into the
  scheduler.
- **`EsecutoreRistretto`** — the bundled **in-process reference executor** (§3). A
  hardening layer, **not** a security boundary.
- **`EsecutoreSottoprocesso`** — the bundled **subprocess** executor (§5.1): a real OS
  boundary with `resource` rlimits and a kill deadline (POSIX only).
- **`ContestoSnippet`** — the `ctx` a snippet receives: the only I/O it gets.
- **`Pianificatore`** — selects due snippets, obtains records (from an injected
  `esecutore`, or a caller-supplied `produttore`), and merges them incrementally.

```python
from xaiscawa import ConfigScawa, Pianificatore, EsecutoreRistretto, Fonti

cfg = ConfigScawa()
cfg.raccolta.attiva = True
cfg.raccolta.esecutore_abilitato = True          # explicit opt-in (trusted code only)

sched = Pianificatore(
    cfg,
    esecutore=EsecutoreRistretto(cfg),           # in-proc; see §4 for the caveat
    fetch=my_fetch,                               # injected; enters ctx.fetch
    fonti=Fonti(cartella=cfg.fonti_cartella),     # the blacklist ctx.fetch honours
)
summary = sched.esegui_dovuti()                   # one tick: run due snippets, merge
```

To run snippets in an **external sandbox** instead, inject *your* `Esecutore` (§5)
— or skip the executor entirely and pass a `produttore(snippet) -> records` that
runs the snippet in your own isolated runner and returns its records.

---

## 3. The bundled in-process executor (`EsecutoreRistretto`)

For trusted code, `EsecutoreRistretto` applies several cooperating restrictions
before and during the run:

1. **Shape check.** `snippet.valido()` — the snippet must match the stored contract
   and define `accedi`.
2. **Static AST validation** (`_valida_ast`). The source is parsed and every node is
   checked against an allowlist. It rejects:
   - any `import` / `from … import` (no modules reachable at all);
   - `global` / `nonlocal`;
   - **dunder** attribute access or names (`__class__`, `__globals__`, …) — the
     classic `().__class__.__bases__[0].__subclasses__()` escape route;
   - any construct outside a small set of plain control flow + data operations.
3. **Restricted compile.** The code is compiled with a **minimal builtins** set
   (`len`, `range`, `str`, `int`, `list`, `dict`, comprehension helpers, …). There
   is no `__import__`, no `open`, no `eval`/`exec`, no `getattr`.
4. **Capability-only I/O.** The snippet is handed only `ctx`. `ctx.fetch` refuses any
   host other than the snippet's own source (no pivot to other domains), honours the
   `Fonti` blacklist, and counts calls against `raccolta.sandbox_max_fetch`.
5. **Wall-clock watchdog.** `accedi(ctx)` runs on a watchdog thread with a hard
   `raccolta.sandbox_timeout`. An overrun is reported and the result abandoned.
6. **Output caps.** The result must be a list; it is capped by
   `raccolta.sandbox_max_record` (row count) and `raccolta.sandbox_max_output`
   (serialized size). Non-dict rows are dropped.

```python
from xaiscawa import EsecutoreRistretto, ContestoSnippet, ErroreSnippet

ex = EsecutoreRistretto(cfg)
ctx = ContestoSnippet(snippet, fetch=my_fetch, fonti=fonti, config=cfg)
try:
    records = ex.esegui(snippet, ctx)
except ErroreSnippet as e:
    # rejected at validation, or failed / overran at run time — quarantine, re-explore
    ...
```

**These are heuristics, not proofs.** They raise the cost of an escape and catch
careless or buggy generated code; they do **not** make arbitrary Python safe. The
next section says why, and what to do instead when the input is not trusted.

---

## 4. Why the in-process executor is not a security boundary

CPython was never designed to run untrusted code in-process. Known limits of the
restricted-exec + AST-allowlist approach:

- **Sandbox escapes are a moving target.** Historically, restricted-Python schemes
  have been broken repeatedly by reaching builtin types and walking `__subclasses__`,
  by frame/traceback objects, by generator internals, or by new syntax a stale
  allowlist does not know to forbid. Blocking dunder access and imports closes the
  well-known doors; it cannot prove there is no other.
- **A thread cannot be force-killed.** The wall-clock watchdog is **cooperative**: it
  bounds typical I/O-bound runs but cannot interrupt a tight CPU loop or a blocking
  native call. CPU and memory exhaustion are not bounded in-process.
- **No memory limit.** A snippet can allocate until the host OOMs; Python offers no
  portable in-process memory cap.
- **Shared interpreter state.** Even "pure" code runs in the host process: a
  successful escape has the host's privileges, file access, network and secrets.

**Conclusion.** Use `EsecutoreRistretto` only for code you trust — your own compiler,
your own model, inputs you control — as defence in depth. For **untrusted input or
production**, the executor must put an **OS/VM boundary** between the snippet and the
host. That is an external sandbox (§5), injected as a custom `Esecutore`.

---

## 5. External sandboxes (the production path)

Implement `Esecutore.esegui(snippet, ctx)` so the snippet body runs on the other side
of a real isolation boundary, then marshal records back. Sketches, roughly in order
of increasing isolation:

### 5.1 Separate process with OS resource limits — bundled `EsecutoreSottoprocesso`

xaiscawa ships one external executor: **`EsecutoreSottoprocesso`** (English alias
`SubprocessExecutor`). It runs each snippet in a **separate Python process** with
POSIX `resource` limits and a parent-side kill deadline:

- **`RLIMIT_CPU`** — CPU seconds, derived from `sandbox_timeout` (`ceil + 1s`). A
  tight CPU loop is killed, not merely abandoned (the in-process watchdog cannot do
  this).
- **`RLIMIT_AS`** — address space (default 256 MiB, `limite_memoria`). A huge
  allocation fails instead of OOMing the host.
- **`RLIMIT_FSIZE`** — max bytes written (default 16 MiB, `limite_fsize`).
- **`RLIMIT_NOFILE`** — open descriptors (default 64, `limite_nofile`).
- **`RLIMIT_NPROC` = 0** — the child cannot fork further processes.
- A parent-side **wall-clock kill** at `sandbox_timeout + grazia` (SIGKILL via
  `subprocess` timeout), independent of the CPU limit.

The child is launched with `python -I` (isolated mode), reads one JSON job on stdin
(snippet source + params + cursor + caps), applies the rlimits, then runs the snippet
through the **same** `EsecutoreRistretto` path — so the AST/builtins filter applies on
both sides of the boundary — and writes `{"records": …}` or `{"error": …}` on stdout.
It uses the bundled stdlib fetcher, still host-pinned and blacklist-checked by
`ContestoSnippet` (the in-process `ctx.fetch` cannot cross the process boundary). The
parent re-applies the record/size caps on whatever comes back.

```python
from xaiscawa import ConfigScawa, Pianificatore, EsecutoreSottoprocesso, Fonti

cfg = ConfigScawa()
cfg.raccolta.attiva = True
cfg.raccolta.esecutore_abilitato = True
cfg.raccolta.sandbox_timeout = 8.0

ex = EsecutoreSottoprocesso(cfg, limite_memoria=256 * 1024 * 1024)  # POSIX only
sched = Pianificatore(cfg, esecutore=ex, fonti=Fonti())
sched.esegui_dovuti()
```

**POSIX only.** On a platform without `resource` (e.g. Windows) construction raises
`ErroreSnippet` — use a container/microVM or a provider service there. **It still
shares the host kernel:** rlimits stop resource exhaustion and most accidental
damage, but a kernel-level exploit can cross a bare process boundary. For untrusted
code at scale, run this child **inside** a hardened container (§5.2) or a microVM
(§5.3), and pair it with `seccomp` to shrink the syscall surface.

### 5.2 Hardened container (gVisor)

Run the child inside a container whose runtime is **gVisor** (`runsc`), which
interposes a user-space kernel between the workload and the host kernel, shrinking
the syscall attack surface. Give it a read-only root, no capabilities, a network
policy that allows only the source host, and CPU/memory cgroup limits.

### 5.3 microVM (Firecracker)

For the strongest boundary short of separate hardware, run each batch in a
**Firecracker** microVM: a real VM boundary with fast boot and a minimal device
model, one short-lived VM per run, no host filesystem, egress limited to the source.
Marshal the snippet + cursor in, records out.

### 5.4 Provider code-execution services

Several providers offer managed, isolated code execution (ephemeral sandboxes /
"code interpreter" style services) that run a function and return its output under
their own isolation and quotas. Wrap one in an `Esecutore`: send the snippet source +
`ctx` inputs (params, cursor, the allowed host), let the service run it, read back
the records, and apply xaiscawa's output caps on the result. This offloads the
boundary to the provider — verify its isolation, egress controls and data-handling
match your requirements, and never send secrets or the user's private data as part
of the snippet inputs.

Whichever you choose, keep xaiscawa's **own** checks on both sides of the boundary:
validate the snippet's shape before sending it, and re-apply the record/size/host
caps on whatever comes back — the boundary isolates execution, it does not vouch for
the data.

---

## 6. Threats and mitigations

| Threat | What it looks like | Mitigation |
|---|---|---|
| **Sandbox escape → host RCE** | model code reaches builtins/frames and runs arbitrary code with host privileges | OS/VM boundary (§5); in-proc AST/builtins only as defence in depth, for trusted code |
| **CPU / memory exhaustion (DoS)** | infinite loop or huge allocation hangs/OOMs the host | hard `RLIMIT_CPU`/`RLIMIT_AS` + kill deadline in an external sandbox; the in-proc watchdog is only cooperative |
| **SSRF / host pivot** | snippet fetches internal URLs or other domains | `ctx.fetch` pins to the source host + honours the `Fonti` blacklist + the fetcher's SSRF guard; sandbox network policy allows only that host |
| **Data exfiltration** | snippet ships scraped or host data to an attacker endpoint | no free network (only `ctx.fetch` to the source); egress policy in the sandbox; `sandbox_max_fetch` cap |
| **Secret / PII leakage into the sandbox** | credentials or user data passed as snippet inputs | never put secrets or the user's private data in `ctx` inputs or snippet source; login blocks already never reach the model (see `fonti.py`) |
| **Resource floods on the target** | snippet hammers the source site | `sandbox_max_fetch`, per-source cadence, backoff/quarantine on failure |
| **Bad / poisoned data cards** | snippet returns garbage or attacker-shaped records | output is data, never instructions; `sandbox_max_record`/`sandbox_max_output` caps; drift signature + validation before merge |
| **Stale snippet after site drift** | page structure changed; snippet returns wrong/empty data | source signature (host + recipe + structural «vus» hash); mark stale → re-explore + re-compile, don't merge |
| **Supply of malicious snippets** | a tampered snippet file on disk | treat stored snippet files as untrusted input every run (re-validate AST + shape); restrict write access to `<raccolta>/snippets/` |

---

## 7. Configuration knobs (`ConfigRaccoltaScawa`)

All optional, all off/safe by default. Environment prefix `ACTOR_SCAWA_` (so
`ACTOR_SCAWA_RACCOLTA_ESECUTORE=1`, etc.).

| Field | Env suffix | Default | Meaning |
|---|---|---|---|
| `attiva` | `RACCOLTA_ATTIVA` | `False` | the whole harvesting layer is opt-in |
| `esecutore_abilitato` | `RACCOLTA_ESECUTORE` | `False` | **master gate** for running snippet code |
| `sandbox_timeout` | `RACCOLTA_SANDBOX_TIMEOUT` | `10.0` | hard wall-clock per snippet run (seconds) |
| `sandbox_max_record` | `RACCOLTA_SANDBOX_MAX_RECORD` | `1000` | cap on records a run may return |
| `sandbox_max_fetch` | `RACCOLTA_SANDBOX_MAX_FETCH` | `50` | cap on `ctx.fetch` calls per run |
| `sandbox_max_output` | `RACCOLTA_SANDBOX_MAX_OUTPUT` | `1_000_000` | cap on total result size (chars) per run |
| `cartella` | `RACCOLTA_CARTELLA` | `""` | snippets + data lists (empty = under the cache) |
| `cadenza_default` | `RACCOLTA_CADENZA` | `"1d"` | default cadence; per-source override in metadata |
| `max_carte_per_lista` | `RACCOLTA_MAX_CARTE` | `0` | `0` = no cap (the "no-deletion" spirit) |

**Recommended posture.** Development / trusted code: `attiva=True`,
`esecutore_abilitato=True`, `EsecutoreRistretto`, modest caps. Production / any
untrusted input: `esecutore_abilitato=True` **only** with a custom external-sandbox
`Esecutore`; keep the caps tight and the per-run fetch host pinned.

---

## 8. Lifecycle with execution

1. **Explore** (LLM in the loop): a `Navigatore` run reaches the target and deposits
   notes + recipe + weighted steps, tagged with `lingua`.
2. **Compile** (LLM once): `Compilatore` turns that knowledge + «vus» samples into
   `accedi(ctx)` + metadata under a constrained schema. The compiler stores code; it
   does not run it.
3. **Execute + schedule** (no LLM): `Pianificatore` runs due snippets through the
   injected executor against the cursor, merging each delta into the `DataList` and
   growing `DataCard`s incrementally. First run = full page(s); later runs = cheap
   deltas.
4. **Heal**: on drift / empty / failure, quarantine the snippet, re-explore with the
   `Navigatore`, and re-compile. Knowledge keeps improving; data keeps flowing.

The LLM budget is spent only on compilation and re-compilation after drift — never
per cycle, never per record. That amortisation is the point of the layer; the sandbox
is what makes paying it safe.

---

## See also

- [`docs/xaiscawa-refs.md`](xaiscawa-refs.md) — the harvesting API (`Compilatore`,
  `Pianificatore`, `DataCard`, `DataList`, `Snippet`, `Esecutore`, `ContestoSnippet`)
  and its English aliases.
- [`docs/xaiscawa-overview.md`](xaiscawa-overview.md) — where harvesting sits among
  xaiscawa's features.
- [`xaiscawa/raccolta.py`](../xaiscawa/raccolta.py) — the implementation.
- [`docs/vus-protocol-draft.md`](vus-protocol-draft.md) — the VUS protocol this layer
  serves.
