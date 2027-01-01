#!/usr/bin/env python3
"""Runs openpilot's own processes, as built for the comma, on a public drive of a RAV4 2023-25 with the front radar read.

Run from the root of RAV4Pilot's sunnypilot version on arm64 Linux.
"""
import json
import sys
from urllib.request import urlopen

from opendbc.car.toyota.values import CAR
from openpilot.selfdrive.test.process_replay import replay_process_with_name
from openpilot.tools.lib.logreader import LogReader

ROUTE = "ad5a3fa719bc2f83/2023-10-17--19-48-42"
CAR_SEGMENTS = "https://huggingface.co/datasets/commaai/commaCarSegments/resolve/main"


def read(url_or_path):
  return list(LogReader(url_or_path, sort_by_time=True))


def busy_drive():
  """Comma's car segments hold the CAN traffic only, but more of it: the drives follow other cars."""
  with urlopen(f"{CAR_SEGMENTS}/database.json", timeout=30) as response:
    segments = sorted(segment.rstrip("/s") for segment in json.load(response)[str(CAR.TOYOTA_RAV4_TSS2_2023)])
  drives = {segment.split("/")[0]: segment for segment in segments}  # one of each car, as in recorded_drives.py
  return f"{CAR_SEGMENTS}/segments/{list(drives.values())[6]}/rlog.zst"


def replay(processes, log):
  out = replay_process_with_name(processes, log, fingerprint=CAR.TOYOTA_RAV4_TSS2_2023, return_all_logs=True,
                                 custom_params={"AlphaLongitudinalEnabled": False}, disable_progress=True)
  tracks = [m.radarTracks for m in out if m.which() == "radarTracks"]
  leads = [m.radarState.leadOne for m in out if m.which() == "radarState" and m.radarState.leadOne.present]
  targets = sum(len(t.points) > 0 for t in tracks)
  print(f"{' and '.join(processes)}: radar cycles {len(tracks)}, with a target {targets}, lead frames {len(leads)}", flush=True)
  assert len(tracks) > 300 and not any(t.errors.canError for t in tracks[50:])
  return targets


if __name__ == "__main__":
  replay(["card", "radard"], read(f"{ROUTE}/2/r"))
  assert replay(["card"], read(busy_drive())) > 300
