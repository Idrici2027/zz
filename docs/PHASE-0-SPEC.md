# AGENT Z — Phase 0: Audit and Technical Specification

**Repository:** `Idrici2027/z`  
**Audit date:** 2026-12-21  
**Audit baseline:** `af9781e` (`main`, initial commit)  
**Phase status:** IN PROGRESS — audit and roadmap PR #1 was merged by `Idrici2027` on 2026-12-21; target-device evidence and remaining exit checks are outstanding.

## 1. Executive summary

The repository is publicly accessible and, at the inspected baseline, contains only a one-line `README.md` (`# z`). Git history contains one commit (`af9781e`, “Initial commit”); only `main` exists, with no tags or other branches observed. There is no Android project, build configuration, source code, tests, architecture documentation, dependency manifest, or implementation evidence. This is an audit observation, not a claim about uninspected private material or future commits.

No milestone is VERIFIED. The project progress therefore remains **0% — 0/100 VERIFIED**. The target device was not connected or benchmarked. Hardware, Android build-tool, performance, language-quality, and offline capability assumptions remain unverified until measured.

## 2. Audit findings

| Area | Finding | Evidence / limitation |
|---|---|---|
| Files and directories | Only `README.md` at repository root | Fresh clone; `find` excluding `.git` |
| Documentation | README contains only `# z` | Read from baseline |
| Git history | One commit, `af9781e` | `git log --oneline --decorate --all -20` |
| Branches/tags | `main` only; no tags observed | `git branch -a`; tags not present in clone output |
| Existing implementations | None visible | No source/build/test files in tree |
| Android compatibility | Not assessable from current repository | No Gradle/manifest/app code; Android 8.1 (API 27) must be treated as target requirement pending device confirmation |
| Target hardware | Not measured | Model reported by project prompt as Samsung SM-G610F; exact RAM, free storage, ABI, CPU, thermal behavior and firmware must be recorded on-device before sizing models |
| Network policy | AI inference/training must remain local per project requirement | Network use for ordinary user-requested web access must be separated from inference; implement explicit network boundaries and tests |
| Repository collaboration | PR required by project policy | PR #1 was merged by `Idrici2027` on 2026-12-21: https://github.com/Idrici2027/z/pull/1 |

## 3. Technical risk register

1. **Hardware feasibility (critical):** Unknown usable RAM, CPU throughput, thermal throttling and free storage. Measure on the actual SM-G610F before choosing tensor sizes or model dimensions; use conservative configurable limits.
2. **Original-model capability (critical):** Training a broadly capable language model from scratch using only a legacy handset is not realistically established. Begin with bounded, measurable tasks and small original models; do not promise general-purpose conversation or human-level understanding.
3. **Training data and licensing (high):** “Original datasets” requires provenance, consent/licensing, language coverage, data minimization and reproducible preprocessing. No dataset is selected in Phase 0.
4. **Android 8.1 constraints (high):** API 27 background execution, storage permissions, TLS/provider behavior, WebView and target SDK compatibility require device and emulator testing. Avoid relying on newer APIs without guarded fallbacks.
5. **Browser automation (high):** Site DOM changes, authentication, terms, CAPTCHAs and security controls constrain automation. Use accessible WebView/browser APIs and approved site APIs; never bypass safeguards.
6. **Security and destructive actions (critical):** Tool capabilities must be allowlisted and least-privilege; sensitive external actions need user confirmation; secrets must not enter logs or source.
7. **“Learning” safety (high):** Experience-derived procedures require sandboxed tests, review, versioning and rollback; never self-promote untested behavior or modify model weights during ordinary task execution.
8. **Scope and schedule (high):** The requested system spans ML research, Android engineering, browser automation and security. Milestones are staged; later multi-agent work is explicitly deferred until a single-agent system is verified.
9. **Repository access (resolved for publication):** Branch push and PR creation succeeded. Review/merge permissions and target-device measurements remain outstanding.

## 4. Proposed architecture (original implementation; subject to Phase 0 review)

Use a modular Android application with a narrow, testable local core and explicit capability boundaries. Per the user's latest instruction, all application logic authored for AGENT Z must be Python. The provisional packaging route is Python-for-Android with a Python UI toolkit (Kivy), subject to a successful API 27 build and target-device test. Packaging-generated Android glue is infrastructure, not project-authored agent logic. Core algorithms are authored in-project; the UI/runtime toolkit is not an intelligence engine.

- **Presentation / Android shell:** Python/Kivy UI for conversation, task status, approvals, history and settings; lifecycle-aware; API 27-compatible only after actual build/device testing.
- **Agent orchestrator:** finite-state task lifecycle (`NEW → PLANNED → AWAITING_APPROVAL / RUNNING → VERIFYING → SUCCEEDED / FAILED / CANCELLED`), bounded steps, cancellation, persisted checkpoints.
- **Goal and plan representation:** typed task/action records, dependency graph, explicit preconditions, expected outcomes, resource/permission requirements and stop conditions.
- **Tool registry/executor:** statically allowlisted tools with versioned schemas, input validation, permission checks, timeouts, audit events and result verification. No arbitrary shell/code execution.
- **Memory and knowledge:** local structured records with provenance, timestamps, confidence and deletion/correction. Start with SQLite-backed deterministic retrieval; do not label this as semantic understanding. Encryption/key storage choice must be validated against API 27.
- **Reasoning:** transparent rule evaluation, evidence/confidence tracking and bounded hypothesis/decision procedures; explanations reference supporting records. No unsupported claims of general intelligence.
- **Math and neural components:** small original tensor/autodiff primitives with gradient checks and numerical tests; model sizes chosen only after on-device benchmarks. Model serialization must include format version and integrity checks.
- **Language pipeline:** Unicode-safe text normalization/tokenization with Arabic diacritics, RTL and mixed-script tests; vocabulary and sequence model trained from scratch only on documented, permitted data. Initial quality target must be narrow and experimentally evaluated.
- **Browser integration:** Android WebView/platform browser bridge with narrowly scoped JS bridge, safe URL policy, accessible content extraction, explicit user-visible state and approvals for submissions/downloads/uploads. No CAPTCHA bypass or credential scraping.
- **Device integration:** Android APIs and explicit permissions; scoped file operations; Android background-work constraints; voice input/output are optional platform services and must be clearly identified as platform functionality rather than core AI.
- **Verification/recovery:** expected-result assertions, observed evidence, bounded retries, durable audit trail, crash recovery and idempotency where possible.
- **Learning/skills:** candidate procedures recorded separately, replayed in a test harness, reviewed and versioned; promotion only after explicit acceptance criteria pass.
- **Multi-agent:** deferred until single-agent end-to-end gates pass; no milestone counted until implemented and tested.

### Data-flow and security boundaries

User input → local parser → goal/plan → policy and permission gate → allowlisted tool → observed result → verifier → local memory/audit. Internet requests are permitted only for the specific user-authorized web operation; model inference and training must not transmit prompts or data to AI/cloud services. Network-denial tests must prove inference remains functional offline. Redact secrets and sensitive page content from telemetry/logging.

## 5. Device qualification plan

Before numerical model design, collect on the actual device: exact model/firmware/API level, supported ABIs, total/free RAM under idle and app load, available internal storage, CPU benchmark and sustained thermal behavior, battery impact, install/build compatibility and offline network behavior. Record raw commands/screenshots or test output with date. Run short repeated workloads and report median, p95, peak memory, latency and temperature; do not extrapolate from another Samsung model. If physical hardware is unavailable, mark these requirements BLOCKED and use emulator results only as preliminary evidence.

## 6. Dependency policy (provisional)

No implementation dependency is accepted yet. Each proposed dependency must be recorded with exact version, license, purpose, data/network behavior, API 27 support, maintenance status, alternatives and whether it touches an intelligence component. Python-for-Android/Buildozer and Kivy are provisional packaging/UI foundations only; they do not supply agent intelligence. Python standard library is preferred for the core. Prohibit pretrained weights, hosted inference, turnkey agent frameworks, imported reasoning/planning/memory engines, and opaque libraries acting as the intelligence core. Dependency inventory and license/security review are release gates.

## 7. Verification strategy

- **Repository/build:** clean checkout; reproducible build; dependency lock/review; API 27 manifest and lint checks.
- **Math/ML:** unit tests for vector/matrix/tensor operations, finite-difference gradient checks, deterministic seed tests, serialization round trip, malformed-input tests, small overfit sanity test and fixed evaluation corpus.
- **Language:** Arabic Unicode/RTL/mixed-script tokenization tests; held-out dataset; report exact corpus, license, split, metrics and limitations.
- **Memory/knowledge:** persistence/restart, duplicate/conflict/provenance/deletion tests; no silent source loss.
- **Planner/agent/tools:** schema validation, permission denial, cancellation, timeout, failure/replan, audit completeness, expected-vs-observed verification and idempotency tests.
- **Browser/security:** local test pages plus permitted sites; URL restrictions, no cross-origin bridge exposure, approval gates, upload/download restrictions, no CAPTCHA/security bypass, network-denial tests for local inference.
- **Android/device:** API 27 emulator and actual SM-G610F; cold-start, crash/restart, background restrictions, storage pressure, memory/latency/thermal/battery measurements.
- **Release:** end-to-end tests, threat/dependency review, documented known limitations and actual-device evidence. “Implemented”, “Tested” and “Verified” remain distinct states.

## 8. Phase 0 exit criteria

Phase 0 can be marked VERIFIED only after: (a) this audit is reviewed and committed on a dedicated branch, (b) the 100 milestones and their acceptance/tests are reviewed, (c) Android/device assumptions are explicitly validated or marked BLOCKED with evidence, (d) a PR is opened against `main`, and (e) required review checks pass. PR #1 is merged by `Idrici2027`; device-related acceptance items and any remaining review criteria are unresolved, so Phase 0 remains IN PROGRESS and progress remains 0%.
