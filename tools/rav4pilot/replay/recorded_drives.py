#!/usr/bin/env python3
"""Replays public drives of 2022-25 RAV4s from comma's test data through the car code and the panda safety.

Run from sunnypilot's opendbc_repo. Uses opendbc's own replay tests and adds the front radar and the steering.
The drives in comma's car segments have more traffic, so the radar's target is checked against them too.
"""
import json
import statistics
import sys
import unittest
from urllib.request import urlopen

from opendbc.car import structs
from opendbc.car.logreader import LogReader
from opendbc.car.tests import test_models
from opendbc.car.toyota.values import CAR
from opendbc.safety.tests.libsafety import libsafety_py

RAV4S = (CAR.TOYOTA_RAV4_TSS2_2022, CAR.TOYOTA_RAV4_TSS2_2023)


CAR_SEGMENTS = "https://huggingface.co/datasets/commaai/commaCarSegments/resolve/main"
DRIVES = 12


def radar_target(test, can_msgs):
  """Runs the radar reader over a drive. Returns its length, the radar's cycles, the points, and how far the
  distance's change over about a second is from the speed that the radar reports, in m/s."""
  RI = test.CarInterface.RadarInterface(test.CP, test.CP_SP)
  cycles, started, points = 0, False, []
  for msg in can_msgs:
    if (rr := RI.update(msg)) is None:
      continue
    started |= not rr.errors.canError
    cycles += started
    test.assertFalse(started and rr.errors.canError)
    test.assertLessEqual(len(rr.points), 1)
    for pt in rr.points:
      test.assertTrue(0. <= pt.dRel < 255. and abs(pt.yRel) < 20. and abs(pt.vRel) < 70., (pt.dRel, pt.yRel, pt.vRel))
      points.append((msg[0] * 1e-9, pt.trackId, pt.dRel, pt.vRel))
  errors = []
  for (t0, track0, d0, _), (t1, track1, d1, _), i in zip(points, points[16:], range(len(points)), strict=False):
    if track0 == track1 and t1 - t0 < 1.5:
      errors.append(abs((d1 - d0) / (t1 - t0) - statistics.mean(p[3] for p in points[i:i + 17])))
  return (can_msgs[-1][0] - can_msgs[0][0]) * 1e-9, cycles, points, errors


class RecordedDrive(test_models.TestCarModelBase):
  def test_radar_target(self):
    seconds, cycles, points, _ = radar_target(self, self.can_msgs[self.elm_frame:])
    print(f"\n{self.platform}: {cycles} radar cycles in {seconds:.0f} s, {len(points)} with a car ahead", flush=True)
    self.assertGreater(cycles / seconds, 10.)  # the radar recomputes its target about every 60 ms

  def test_steering_on_the_recorded_drive(self):
    """Steer along the recorded wheel angle and, for stretches, away from it. The panda may not block a single frame."""
    if self.CP.steerControlType != structs.CarParams.SteerControlType.angle:
      self.skipTest("this RAV4 steers by torque")
    sent, requested, start = 0, 0, self.can_msgs[0][0]
    for i, msg in enumerate(self.can_msgs):
      self.safety.set_timer(int((msg[0] - start) * 1e-3))
      CS, _ = self.CI.update(test_models.normalize_can_buses(msg, self.raw_can_keys))
      for can in msg[1]:
        if can.src < 64:
          self.safety.safety_rx_hook(libsafety_py.make_CANPacket(can.address, can.src % 4, can.dat))
      if i < 300:
        continue
      self.safety.set_controls_allowed(True)
      CC = structs.CarControl(enabled=True, latActive=CS.vEgo > 0.3 and not CS.steerFaultTemporary)
      CC.actuators.steeringAngleDeg = CS.steeringAngleDeg + (0., 8., 0., -8.)[i // 500 % 4]
      _, can_sends = self.CI.apply(CC.as_reader(), structs.CarControlSP(), msg[0])
      for addr, dat, bus in can_sends:
        if addr in (0x191, 0x2E4):  # STEERING_LTA, STEERING_LKA
          sent += 1
          requested += addr == 0x191 and dat[0] & 1
          self.assertTrue(self.safety.safety_tx_hook(libsafety_py.make_CANPacket(addr, bus % 4, dat)), (i, hex(addr), dat.hex()))
    print(f"\n{self.platform}: panda accepted all {sent} steering frames, {requested} of them steering", flush=True)
    self.assertGreater(sent, 1000)


class TrafficDrives(unittest.TestCase):
  def test_radar_target_in_traffic(self):
    """The ARS510's target has to move the way its own relative speed says."""
    platform = CAR.TOYOTA_RAV4_TSS2_2023
    with urlopen(f"{CAR_SEGMENTS}/database.json", timeout=30) as response:
      segments = [segment.rstrip("/s") for segment in json.load(response)[str(platform)]]
    drives = {segment.split("/")[0]: segment for segment in sorted(segments)}  # one of each car
    picked = list(drives.values())[:DRIVES] + [s for s in sorted(segments) if s not in drives.values()][:max(DRIVES - len(drives), 0)]
    followed, all_errors = 0, []
    for number, segment in enumerate(picked):
      path = test_models.get_cached_url(f"{CAR_SEGMENTS}/segments/{segment}/rlog.zst")
      drive = type("Drive", (RecordedDrive,), {"platform": platform})
      car_fw, can_msgs, alpha_long = drive.get_testing_data_from_logreader(LogReader(str(path), only_union_types=True, sort_by_time=True))
      self.CarInterface = test_models.interfaces[platform]
      self.CP = self.CarInterface.get_params(platform, drive.fingerprint, car_fw, alpha_long, False, docs=False)
      self.CP_SP = self.CarInterface.get_params_sp(self.CP, platform, drive.fingerprint, car_fw, alpha_long, False, docs=False)
      with self.subTest(drive=number):
        seconds, cycles, points, errors = radar_target(self, can_msgs)
        followed += len(points) > 100
        all_errors += errors
        text = f"\ndrive {number + 1}: {cycles} radar cycles in {seconds:.0f} s, {len(points)} with a car ahead on {len({p[1] for p in points})} tracks"
        if errors:
          text += f", {min(p[2] for p in points):.0f} to {max(p[2] for p in points):.0f} m, median speed error {statistics.median(errors):.2f} m/s"
        print(text, end="", flush=True)
        if errors:
          self.assertLess(statistics.median(errors), 0.8)
    print(f"\n{followed} drives with a car ahead, {len(all_errors)} checks, median speed error {statistics.median(all_errors):.2f} m/s", flush=True)
    self.assertGreaterEqual(followed, 3)


def load_tests(loader, _tests, _pattern):
  suite = unittest.TestSuite(loader.loadTestsFromTestCase(TrafficDrives))
  for platform, route in test_models.get_test_cases():
    if platform in RAV4S:
      name = f"{platform}_{route.route.split('/')[0][:6]}"
      suite.addTests(loader.loadTestsFromTestCase(type(name, (RecordedDrive,), {"platform": platform, "test_route": route})))
  return suite


if __name__ == "__main__":
  sys.exit(unittest.main(verbosity=2))
