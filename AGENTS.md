# Agent guidance

This repository is a vendor fork of the Home Assistant Control4 integration. The
`release` branch is the shipped line; keep changes focused and reviewable.
These principles are adapted from
[Karpathy-inspired coding guidelines](https://github.com/multica-ai/andrej-karpathy-skills).

## Think before changing code

- Read the affected setup, entity, and config-flow paths before editing. State
  assumptions and surface ambiguity or tradeoffs instead of guessing.
- Check whether a behavior belongs to this fork or upstream before changing it.
  Do not replace an existing workaround without understanding why it exists.
- For changes that can affect a live home, identify failure and rollback paths.

## Keep changes surgical

- Implement the smallest change that meets the request. Do not refactor adjacent
  code, add speculative options, or remove unrelated comments or behavior.
- Match the existing style. Remove imports or helpers made unused by your own
  change, but report pre-existing dead code separately.
- Keep credentials, controller addresses, and local deployment data out of
  commits and test output.

## Verify the outcome

- Define observable success criteria before coding. For a bug, add a test that
  fails before the fix when practical; run relevant tests after the change.
- For config-entry changes, cover setup failure, retry, reload, and unload as
  applicable. Release sockets, timers, listeners, and subscriptions even after
  partial setup. Keep per-entry state on `entry.runtime_data`.
- For entity changes, check unique IDs, availability, and callback registration
  and removal. For options or config flows, test errors and recovery as well as
  the happy path.
- Run the available pytest and validation checks. If a check cannot run, say so
  and do not claim it passed. Treat `quality_scale.yaml` statuses as claims to
  verify against code and documentation, not as proof of compliance.

Before finishing, review the diff for unrelated edits and explain what was
tested, what was not, and any remaining risk.
