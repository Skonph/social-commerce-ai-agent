# AI-Assisted Engineering & 2-Stage PR Guide (`CONTRIBUTING_AI.md`)

This repository uses a **contract-first, gate-verified** workflow for human and AI contributors:

1. **Stage 1 PR — Contract & Spec *(Human-Reviewed, Small)*:** Define Pydantic schemas (`backend/app/schemas/`), TypeScript interfaces, and failing unit/replay/property tests before implementing logic.
2. **Stage 2 PR — Implementation *(Gate-Reviewed)*:** Implement behind approved contracts on a **clean branch/worktree** with bounded retry loops. If an AI-generated branch turns tangled, discard and refine the spec instead of hand-patching slop.
3. **Executable Rules Over Prose:** Keep [`AGENTS.md`](AGENTS.md) short (`<= 120` lines, enforced by `backend/tests/unit/test_contract_invariants.py`). Convert recurring audit findings (`SC-F-*`) into invariant or fuzz tests.
4. **Zero-LLM-Math & Full-Stack Typing:** Money uses `Decimal`; CI enforces both Python `mypy` and TypeScript `tsc --noEmit`.
