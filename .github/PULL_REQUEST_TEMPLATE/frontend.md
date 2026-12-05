## Scope

<!-- Describe the user-visible or engineering outcome. Keep this PR within one independently verifiable task/batch. -->

## Ownership and boundaries

- [ ] Changes are limited to the approved Frontend scope.
- [ ] No Backend models, serializers, views, permissions, migrations, settings, dependencies or Backend documentation were changed.
- [ ] API paths, request/response fields, enums and permission codes were checked against the destination Backend `main` contract.
- [ ] No mock fallback is introduced in API mode; Demo data remains explicitly labelled.
- [ ] No real patient data, credentials, cookies, tokens, secrets, database files or sensitive screenshots are included.

## Acceptance criteria

<!-- List the task-specific acceptance criteria and explain how each is met. -->

- [ ] Loading, empty, error, forbidden, validation and success states are handled where applicable.
- [ ] Permission checks are deny-by-default in the UI; Backend authorization remains authoritative.
- [ ] RTL, keyboard focus, responsive layout and accessibility impact were reviewed.
- [ ] New behavior has focused positive, negative and boundary tests.

## Local validation

<!-- Record exact commands and results from the tested commit. Do not mark checks that were not run. -->

- [ ] `npm ci --no-audit --no-fund`
- [ ] `npm run lint`
- [ ] `npm run typecheck`
- [ ] `npm run test`
- [ ] `npm run test:components`
- [ ] `npm run test:pages`
- [ ] `npm run test:coverage` (when relevant)
- [ ] `npm audit --audit-level=high`
- [ ] `npm run build`
- [ ] Linux Docker validation (when dependency, platform or build behavior changes)
- [ ] Browser/E2E validation (when user-visible critical flows change)

**Node/npm versions:**

**Tested commit SHA:**

**Commands and outcomes:**

## Evidence and risk

- [ ] Screenshots/video use synthetic data only and contain no patient or account secrets.
- [ ] Any known limitation, warning, migration, rollout or rollback consideration is documented.
- [ ] Documentation and support-matrix claims match observed evidence.

## CI and merge gate

- [ ] Diff and changed-file list were reviewed against the task scope.
- [ ] CI evidence is linked when it was explicitly authorized and run.
- [ ] Merge authorization has been obtained.

> The repository's PR CI is opt-in through the `run-ci` label. Do not add that label or trigger a PR CI run without explicit authorization for that PR. CI on `main` after an authorized merge is expected and must be checked before the task is marked complete.
