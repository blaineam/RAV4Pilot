# RAV4Pilot's two versions

| | On sunnypilot | On StarPilot |
| --- | --- | --- |
| Source branch here | `sunnypilot` | `rav4pilot` |
| Install branch in `blaineam/openpilot` | `rav4pilot-sunnypilot` | `rav4pilot` |
| Install address on the comma | `pilot.wemiller.com/rav4pilot-sunnypilot` | `pilot.wemiller.com/rav4pilot` |
| Followed by | `follow-sunnypilot.yaml`, daily | `follow-starpilot.yaml`, daily |

`pilot.wemiller.com` alone installs the sunnypilot version. That is the branch set as `INSTALL_BRANCH` in the install address's Worker.

Both read the RAV4 2023-25's front radar (Continental ARS510) and use the [radar filter](radar-filter/) with the same firmware.

# Following sunnypilot

The `sunnypilot` branch is sunnypilot's own comma four release (`release-mici`) with a few commits on top, each by its author.
Its `RAV4PILOT.md` lists them. They are Python and DBC files only, so the panda firmware, the safety limits, the driver monitoring and every compiled
file stay exactly sunnypilot's. `follow_sunnypilot.py` refuses anything else.

`.github/workflows/follow-sunnypilot.yaml` runs every day, on the default branch (`stable`).

1. If sunnypilot has a newer release, it puts the commits on it, on a new branch, `sunnypilot-sync/<release>-<sunnypilot>`. A commit that sunnypilot took over is dropped.
2. `sunnypilot-tests.yaml` runs the RAV4, Toyota and panda safety tests, the filter's own C code against the panda, and public drives of
   2022-25 RAV4s (x86), then openpilot's processes as built for the comma (arm64).
3. It writes the outcome to `status.json` on the `sunnypilot-status` branch. `needs_look` lists steering, braking, panda and Toyota files that the new release changes.

4. If the tests pass, it makes the one commit that a car would install, on `sunnypilot-release/<commit>` in this repository. `release` in `status.json` names it.

If sunnypilot changed the same lines, the run fails, names the files and changes nothing. The workflow never writes to `sunnypilot` or to `blaineam/openpilot`.

Only after the owner has said yes to that exact commit, from a clone of this repository with `stable`'s tools:

```bash
python3 <stable checkout>/tools/rav4pilot/follow_sunnypilot.py publish --approved <commit>         # dry run
python3 <stable checkout>/tools/rav4pilot/follow_sunnypilot.py publish --approved <commit> --push
```

To make that commit by hand, for a change on `sunnypilot` itself: `follow_sunnypilot.py propose <tip of sunnypilot> --message "<what it brings>"`.

# Switching a comma over SSH

[comma/switch.sh](comma/switch.sh) moves a comma from the StarPilot version to the sunnypilot version and back. Each version deletes the settings it
doesn't know when it starts, so the script keeps them, with the old install and the old OS.

```bash
scp tools/rav4pilot/comma/switch.sh comma@<comma>:/data/switch.sh
ssh comma@<comma> bash /data/switch.sh status
ssh comma@<comma> bash /data/switch.sh prepare <commit>   # downloads that commit and its OS; changes nothing that runs
ssh comma@<comma> bash /data/switch.sh install <commit>   # switches and reboots
ssh comma@<comma> bash /data/switch.sh back               # puts everything back and reboots
```

[comma/INSTALL.md](comma/INSTALL.md) has the whole procedure, with what to read back at each step. The script refuses while the car is on, and refuses any commit but the one given. Installing from the address on the comma's own setup screen works too, but keeps no way back.

## Steering limits that the sunnypilot version doesn't have

The StarPilot version has its own panda firmware with steering limits from a model of the RAV4. The sunnypilot version keeps sunnypilot's. How fast
each may turn the wheel, in degrees per second:

| Speed | sunnypilot, turning in / back | StarPilot version |
| --- | --- | --- |
| 10 mph | 15 / 18 | 50 |
| 20 mph | 13.5 / 17 | 50 |
| 30 mph | 11.8 / 15.9 | 50 |
| 45 mph | 9.3 / 14.2 | 25.8 |
| 55 mph | 7.7 / 13.1 | 19.3 |
| 65 mph | 7.5 / 13 | 15.6 |
| 75 mph | 7.5 / 13 | 13.3 |

The StarPilot version turns faster but allows a smaller angle at speed (50° at 30 mph, 13° at 75 mph), where sunnypilot allows 94.9° at any speed.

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
