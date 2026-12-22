# Judgment log: P3

Decisions for the third assignment (`tasks/p3.md`). Decisions from P1 are in [`judgment-log.md`](judgment-log.md), and from P2 in [`judgment-log-p2.md`](judgment-log-p2.md). Where a P3 decision overrides an earlier one, the entry says so.

## CI runs as one matrix workflow, one job per service

- **Question:** How should CI cover all four services?
- **Suggested:** One workflow file with a matrix, one job per service. Labelled as personal judgment.
- **Decision:** One workflow file runs each service's tests as a matrix job. Each service's result is its own check on the pull request.
- **Why:** The setup is written once, a new service is one list entry, and each service can be a required check. Trade-off: the commands are also in `scripts/check.sh`, so the two must be kept in step.

## The photo feature is out of scope for P3

- **Question:** Does P3 include the photo feature (S3 tests, the bucket and region in the deploy)?
- **Suggested:** Not applicable; this is the learner's decision.
- **Decision:** The photo feature and its S3 tests are out of scope for P3. The deploy does not pass the bucket name, region, or the registry's S3 role.
- **Why:** The learner asked to ignore it. The P3 spec's bonus section and the S3 bullet under Deploy are removed for this reason.
