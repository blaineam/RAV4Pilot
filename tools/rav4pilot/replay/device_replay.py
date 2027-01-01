#!/usr/bin/env python3
"""Runs openpilot's own processes, as built for the comma, on a public drive of a RAV4 2023-25 with the front radar read.

Run from the root of RAV4Pilot's sunnypilot version on arm64 Linux.
"""
import sys

from opendbc.car.toyota.values import CAR
from openpilot.selfdrive.test.process_replay import replay_process_with_name
from openpilot.tools.lib.logreader import LogReader

ROUTE = "ad5a3fa719bc2f83/2023-10-17--19-48-42"


def read(url_or_path):
  return list(LogReader(url_or_path, sort_by_time=True))


if __name__ == "__main__":
  log = read(sys.argv[1] if len(sys.argv) > 1 else f"{ROUTE}/2/r")
  # card reads the CAN traffic, radard picks the lead car, plannerd plans the speed, controlsd steers
  out = replay_process_with_name(["card", "radard"], log, fingerprint=CAR.TOYOTA_RAV4_TSS2_2023, return_all_logs=True,
                                 custom_params={"AlphaLongitudinalEnabled": False}, disable_progress=True)
  tracks = [m.radarTracks for m in out if m.which() == "radarTracks"]
  leads = [m.radarState.leadOne for m in out if m.which() == "radarState" and m.radarState.leadOne.present]
  from_radar = [lead for lead in leads if lead.radar]
  car = next(m.carParams for m in out if m.which() == "carParams" and m.carParams.carFingerprint)
  print(f"car {car.carFingerprint}, radar available {not car.radarUnavailable}, radar cycles {len(tracks)}, "
        f"with a target {sum(len(t.points) > 0 for t in tracks)}, lead frames {len(leads)}, confirmed by radar {len(from_radar)}")
  assert car.carFingerprint == CAR.TOYOTA_RAV4_TSS2_2023 and not car.radarUnavailable
  assert len(tracks) > 300 and not any(t.errors.canError for t in tracks[50:])
  assert from_radar or not any(len(t.points) for t in tracks)
