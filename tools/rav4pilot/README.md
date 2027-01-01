# Following StarPilot

`.github/workflows/follow-starpilot.yaml` runs every day, on the default branch (`stable`).

1. If StarPilot's `stable` has commits that `rav4pilot` lacks, it merges them on a new branch, `upstream-sync/<starpilot>-<rav4pilot>`.
2. It rebuilds the panda firmware and the settings library for the comma, and refuses the result unless every firmware file
   holds RAV4Pilot's steering limits. The job that builds runs the merged code with read access only; a separate job
   checks that its commit replaces nothing but compiled files, then pushes it.
3. It runs the Toyota safety, car and setting tests, then starts StarPilot's full `tests` and `safety qualification` workflows on that branch.
4. It writes the outcome to `status.json` on the `update-status` branch. `needs_look` lists changed steering, braking, panda and Toyota files,
   and `suites` gets the outcome of StarPilot's own workflows when they finish.
   Known failures: three tests for other cars, because RAV4Pilot's steering limits change the shared `opendbc/car/lateral.py`. They fail without
   the merge too, and don't concern the RAV4, whose controller has its own guard: Honda Accord `test_carcontroller_output_is_never_blocked` (fails the
   safety `coverage` gate and `safety-debug`) and `test_request_waits_at_the_wheel_while_the_wheel_is_past_the_accel_limit`, and Tesla pre-AP
   `test_engaging_outside_the_envelope_returns_at_the_table_rate`.

If StarPilot changed the same lines as RAV4Pilot, the run fails, names the files and changes nothing.
The workflow never writes to `rav4pilot` or to `blaineam/openpilot`, which is what a comma installs.

## Putting an update on the install branch

Only after the owner has said yes to that exact commit:

```bash
git switch upstream-sync/<...>
python3 <stable checkout>/tools/rav4pilot/follow_upstream.py publish --approved <commit> --message "StarPilot 7.1.4"         # dry run
python3 <stable checkout>/tools/rav4pilot/follow_upstream.py publish --approved <commit> --message "StarPilot 7.1.4" --push
```

`rav4pilot` moves forward to the approved commit, and the install branch gets one release commit on top of the last one. Nothing is force-pushed.

GitHub doesn't let this workflow push a merge in which StarPilot edited its own workflow files. That run fails at the push, and the merge has to be pushed by hand.
