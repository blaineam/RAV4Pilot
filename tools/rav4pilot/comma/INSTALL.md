# Installing RAV4Pilot on sunnypilot over SSH, and the way back

- Commit to install: **71fd404ba071239d2907f23b8eef20501f4f1a16**, published on `rav4pilot-sunnypilot` in blaineam/openpilot.
  Source: 6e2023dcee4b66b11928d445a986eb75740a3a8f here, on sunnypilot v2026.003.000. The owner approved exactly this commit on January 1, 2027.
- The comma starts on branch `rav4pilot`, the StarPilot version. That branch stays as it is, as the way back.
- On the computer, only `ssh` and `scp` are needed. Order: install, read back, and only then the install address.

## Install

Car parked, **off**, for a minute. Comma online: the first step downloads sunnypilot's own OS as well (2 GB unpacked).
The comma runs on the car's battery meanwhile, so do it after a drive, not after days of standing.

1. Copy the script from RAV4Pilot's `stable` branch to the comma and look at what is there. Write the output down.

       curl -fsSLO https://raw.githubusercontent.com/blaineam/RAV4Pilot/stable/tools/rav4pilot/comma/switch.sh
       shasum -a 256 switch.sh   # 923825a89402100a419cf3726f58993f457dc9c9bc380bca64b908aba211ed56
       scp switch.sh comma@COMMA:/data/switch.sh
       ssh comma@COMMA bash /data/switch.sh status

   `status` watches the comma for 15 seconds and ends with an error and "NOT HEALTHY" if something keeps crashing or isn't running.
   Expect: branch `rav4pilot`, commit e426496…, 0 changed files, "car off: 1". If files were changed by hand on the comma, stop and report.

2. Download. This changes nothing that runs, and can be repeated if the connection drops. Run it so that a lost connection doesn't stop it:

       ssh comma@COMMA 'tmux new -d -s prepare "bash /data/switch.sh prepare 71fd404ba071239d2907f23b8eef20501f4f1a16 > /data/prepare.log 2>&1"'
       ssh comma@COMMA tail -3 /data/prepare.log

   Go on only when the last line says "ready". Don't drive in between.

3. Switch. It stops openpilot, copies the settings, sets aside what StarPilot learned about the car in its own format (sunnypilot crashes on it),
   keeps the StarPilot install and its OS, moves the new one in and reboots.

       ssh comma@COMMA bash /data/switch.sh install 71fd404ba071239d2907f23b8eef20501f4f1a16

4. When it is back (the OS changes, so the first start takes a few minutes), read it back:

       ssh comma@COMMA bash /data/switch.sh status

   Expect: branch `rav4pilot-sunnypilot`, the same commit, 0 changed files, OS `20.8-sunnypilot.1` and the same wanted, "way back" with e426496…,
   and processes that ran without a restart. Right after a start some may still be coming up: wait two minutes before reading it.
   If the OS version is wrong or the branch isn't this one: go back.

5. With the owner at the car: sunnypilot shows its own terms, training and sunnylink screens on the comma. Those are the owner's to read and accept.
6. Car on, parked, in P, for a minute, then off. sunnypilot now knows the car. `status` shows:
   - last car `TOYOTA_RAV4_TSS2_2023`, front radar read: True, **radar silenced: False**, radar filter heard: True
   - openpilot does gas and brakes: False. That is expected: sunnypilot turns alpha longitudinal off while it doesn't know the car, and it starts without knowing it.
7. The owner turns it on again on the comma, with the car off: Settings, developer, **alpha longitudinal**. The comma asks to confirm that this may disable
   automatic emergency braking. That answer is the owner's.
8. Car on in P for a minute again, then off, and `status` once more: now openpilot does gas and brakes: True, and the rest as in step 6.
   No pre-collision or cruise warning on the dash, no "LKAS fault" or "CAN error" on the comma.

   "Radar filter heard: False" means openpilot didn't hear the filter at start. The car then keeps Toyota's own cruise; turn it off and on once.
   "Radar silenced: True" must never happen with this version. Go back if it does.

## Way back

First copy the newest script to the comma, as in step 1. A comma switched on January 1, 2027 still has the first version, which doesn't stop openpilot
before it puts the settings back, so the gas and brakes setting can get lost. Then one command:

    ssh comma@COMMA bash /data/switch.sh back

It needs the car off. It stops openpilot and puts back the StarPilot install, its settings and its OS from the comma itself, without a download, and reboots.
Only if sunnypilot has updated its OS since does it have to download StarPilot's again.
Without SSH: Settings, Software, uninstall, then type `pilot.wemiller.com/rav4pilot` on the setup screen. StarPilot's settings then have to be set again.

## Settings

- Stay: SSH keys, units, driving personality, always-on driver monitoring, blind spot.
- Have to be turned on again: openpilot doing gas and brakes (alpha longitudinal), after the car has been on once. See steps 6 and 7.
- Learned again: the camera's calibration and the steering values. StarPilot keeps them in its own format. Until the comma has calibrated, it won't steer.
- Gone in sunnypilot, and back after `back`: everything only StarPilot has (309 settings: its models, profiles, speed limit and curve controllers, themes, Galaxy, StarPort).
- New and on from the start: steering can stay on with cruise off (the cruise main button turns it on, and it stays on when braking). On the comma four most of sunnypilot's own settings, this one included, are only in the app.
- Off from the start: sunnypilot's speed limit assist and slowing for curves.
- On the comma it says at each start that this branch isn't a tested one. That is normal for a fork.

## First drive

The owner drives, quiet road, daylight. First without engaging: the comma calibrates itself again, which takes a few minutes of driving, and the car ahead shows. Then steering only. Then cruise with a long gap.
Treat the car as having no automatic emergency braking while the filter is in.

## Install address

`pilot.wemiller.com` installs this version since January 1, 2027, and `pilot.wemiller.com/rav4pilot` the StarPilot version. To change which one it is, set
`INSTALL_BRANCH` in `wrangler.toml` of blaineam/RAV4Pilot-install, commit, `npx wrangler deploy`, then check:

    curl -sI https://pilot.wemiller.com | grep -i location             # .../blaineam/rav4pilot-sunnypilot
    curl -sI https://pilot.wemiller.com/rav4pilot | grep -i location   # .../blaineam/rav4pilot

## The app

sunnypilot's phone app is a public beta (TestFlight on iPhone) and talks to the comma through sunnylink. Over Bluetooth it needs a later sunnypilot release.
Pairing is on the comma under Settings, sunnylink, and needs the owner's consent and account.

## What was and wasn't tested

- In software, on GitHub's Linux machines (run 53195735809, all green): all 12,726 of opendbc's tests, 1,452 Toyota safety tests with sunnypilot's own
  limits, the filter's own C code against the panda's safety code, and 312 car and control tests on the build made for the comma.
- On public recordings of other 2023-25 RAV4s: the front radar reader followed the car ahead on 9 of 12 drives, from 3 to 75 m.
- `switch.sh` on a made-up comma, there and back. The first version also installed this on a real comma on January 1, 2027, and left six files in StarPilot's
  format in place: pandad and the screen kept crashing until they were moved to `/data/rav4pilot-switch/starpilot-format/`. This version moves them itself.
  After that and a start in park, every check in steps 4 to 8 passed on that comma: car known, front radar read, filter heard, openpilot on gas and brakes.
  `back` hasn't run on a real comma. On the made-up one it restores those six from the saved settings, also after that first install.
- Not tested: automatic emergency braking, and braking for a car ahead through this version.
- A difference from StarPilot: if openpilot goes silent for more than 150 ms while the car is on, sunnypilot's panda blocks openpilot until the car is
  turned off and on. Toyota's own cruise command is back on the car's line at that point.
