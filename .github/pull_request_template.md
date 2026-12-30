## PR Type (2-Stage Contract-First Workflow)
- [ ] **Stage 1 — Contract / Spec** (schemas, TS types, failing tests — human-reviewed)
- [ ] **Stage 2 — Implementation** (clean branch behind approved contract — gate-reviewed)
- [ ] **Bugfix / Security Patch** (surgical fix + regression test)

## Summary
- 

## Verification Checklist
- [ ] Started from a clean branch/worktree (no `.env` or `backend/data/` staged)
- [ ] `Decimal` used for all pricing/money math (no `float` drift)
- [ ] `cd backend && pytest -v tests/unit tests/replay tests/security` passes
- [ ] `cd frontend && npx tsc --noEmit && npm run build` passes
- [ ] `static-type-and-fuzz` CI job passes (`mypy` + `hypothesis`)
