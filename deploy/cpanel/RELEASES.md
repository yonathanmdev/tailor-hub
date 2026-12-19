# Tailor Hub releases

Use a branch based on the latest main. Open a pull request into main and wait for the checks before merging. Direct pushes to main do not publish packages.

## Model changes

On the configured WSL checkout, stage the model changes and commit as usual. The pre-commit hook generates migrations from the staged source, tests them on temporary SQLite, and stages new migration files in the same commit. Inspect the result with `git show --stat HEAD` before pushing.

For a fresh Linux clone, create a working .venv and run `git config --local core.hooksPath .githooks` once if no other hooks are configured. An alternative interpreter can be set with TAILOR_PYTHON.

If a change requires a default, a rename, a data conversion, or removal of a field or model, review and stage the migration manually. Keep changes compatible with the previously running code. The CI check rejects missing migrations. Never upload the development SQLite database.

## Hosting

1. Tailor Hub cPanel tests the revision and publishes a MariaDB artifact only for a confirmed merge.
2. Deploy merged Tailor Hub release checks the merge again, then sends a short-lived GitHub Actions identity token to the HTTPS release endpoint.
3. The server verifies the token and checks the latest artifact with its private Actions read credential. It backs up Django records when migrations are pending, applies migrations and checks the login page before switching the active release.
4. Confirm the workflow reports the active commit. No scheduled poll is required.

Keep the deployment directory private. Inspect .tailor-deploy/active.json and deploy.log in the app directory if a release fails. The old last-poll file is historical. If the notification timed out, check the active SHA before retrying the notification. If paused, inspect the database and logs before resuming. A code rollback does not reverse schema changes. Keep separate MariaDB backups.

## Hosted Qwen

MEKES runs the optional Qwen3.5 0.8B Q4 classifier only when a question is not recognized by
the built-in reports. Keep the verified model and CPU runtime outside Git and outside the
public web root, in the private application directory under `.mekes-qwen/`. Unlike
`.finance-ai` for desktop use, this directory is shared directly between releases.
Only enable a server installation after its bounded sample query succeeds. Rename its
`enabled` file to `disabled` to stop new model launches immediately. The ordinary shop
reports continue to work. No application restart or scheduled task is needed.

The Linux runner takes a nonblocking file lock across Passenger workers, admits one start per
minute across the installation, runs on one CPU with low priority, limits address space to
1,200 MiB and CPU time to 12 seconds, and stops after 16 seconds of wall time. A busy or
failed model falls back to the built-in reports or a prompt to choose a supported question.
The model only selects an allowed topic. Django applies the shop, branch, role, date and
usage checks and calculates the figures. No customer list or database rows are sent to Qwen.
