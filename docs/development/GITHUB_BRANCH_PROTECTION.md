# GitHub main branch protection

This repository uses an explicit CI authorization workflow. Do not make CI run
for every pull-request update: a maintainer must authorize each PR head with the
`run-ci` label (or explicitly dispatch the workflow on the PR branch).

## Required branch rule

Create a branch protection rule (or an equivalent ruleset) targeting exactly
`main`.

Recommended settings:

- Require a pull request before merging.
- Require **1 approval** from someone other than the PR author.
- Dismiss stale approvals when new commits are pushed.
- Require conversation resolution before merging.
- Require status checks to pass before merging.
- Require branches to be up to date before merging.
- Do not allow force pushes.
- Do not allow deletions.
- Enable **Do not allow bypassing the above settings** if the repository owner
  intends the rule to apply to administrators too.

Do not configure a required check until the workflow has emitted that check at
least once for a PR. The exact GitHub Actions job check names are:

- `Backend lint, typecheck, migrations, and tests`
- `Frontend lint, typecheck, tests, and build`

Select both checks from GitHub's observed status-check list; do not type guessed
or shortened names.

## Explicit CI authorization protocol

The workflow listens for the `labeled` pull-request event only. Adding the
`run-ci` label is the explicit authorization to run both backend and frontend
checks for the current PR head.

After pushing another commit to an existing PR:

1. Remove the `run-ci` label.
2. Add the `run-ci` label again.
3. Confirm both required job checks completed successfully for the latest head SHA.

A `workflow_dispatch` run on the PR branch is also available when explicitly
authorized. The workflow runs both jobs for manual dispatch.

A successful CI run on `main` after merge is still required by the project's
delivery protocol. It does not replace the pre-merge PR checks.

## Review prerequisite

A one-approval rule requires an independent reviewer. The PR author cannot
approve their own pull request. Add at least one trusted collaborator with
review access before enforcing this rule, otherwise the repository's normal
merge workflow will be blocked.

## GitHub UI path

Repository → Settings → Rules → Rulesets (or Branches → Branch protection
rules) → New rule for `main`.

The repository owner must apply and verify the settings in GitHub. The GitHub
integration used for this audit cannot read the branch-protection endpoint
(HTTP 403), so no claim is made that the rule is already active.
