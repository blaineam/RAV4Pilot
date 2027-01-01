#!/usr/bin/env python3
"""Replays public drives of 2022-25 RAV4s from comma's test data through the car code and the panda safety.

Run from sunnypilot's opendbc_repo. Uses opendbc's own replay tests and adds the front radar and the steering.
"""
import statistics
import sys
import unittest

from opendbc.car import structs
from opendbc.car.tests import test_models
from opendbc.car.toyota.values import CAR
from opendbc.safety.tests.libsafety import libsafety_py

RAV4S = (CAR.TOYOTA_RAV4_TSS2_2022, CAR.TOYOTA_RAV4_TSS2_2023)


class RecordedDrive(test_models.TestCarModelBase):
  def test_radar_target(self):
    """The ARS510's target has to move the way its own relative speed says."""
    RI = self.CarInterface.RadarInterface(self.CP, self.CP_SP)
    cycles, errors, last, points = 0, 0, None, []
    for msg in self.can_msgs[self.elm_frame:]:
      if (rr := RI.update(msg)) is None:
        continue
      cycles += 1
      errors += bool(points) and (rr.errors.canError or rr.errors.radarUnavailableTemporary)
      self.assertLessEqual(len(rr.points), 1)
      for pt in rr.points:
        self.assertTrue(0. < pt.dRel < 255. and abs(pt.yRel) < 20. and abs(pt.vRel) < 70., (pt.dRel, pt.yRel, pt.vRel))
        points.append((msg[0] * 1e-9, pt.trackId, pt.dRel, pt.vRel))
    self.assertEqual(errors, 0)
    gaps = []
    for i in range(len(points) - 16):
      (t0, track0, d0, _), (t1, track1, d1, _) = points[i], points[i + 16]
      if track0 == track1 and t1 - t0 < 1.5:
        gaps.append((d1 - d0) / (t1 - t0) - statistics.mean(p[3] for p in points[i:i + 17]))
    seconds = (self.can_msgs[-1][0] - self.can_msgs[self.elm_frame or 0][0]) * 1e-9
    print(f"\n{self.platform}: {cycles} radar cycles in {seconds:.0f} s, {len(points)} with a car ahead on {len({p[1] for p in points})} tracks", end="")
    if points:
      print(f", {min(p[2] for p in points):.0f} to {max(p[2] for p in points):.0f} m", end="")
    if gaps:
      error = statistics.median(abs(gap) for gap in gaps)
      print(f", distance change against reported speed: median error {error:.2f} m/s", end="")
      self.assertLess(error, 0.7)
    print(flush=True)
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


def load_tests(loader, _tests, _pattern):
  suite = unittest.TestSuite()
  for platform, route in test_models.get_test_cases():
    if platform in RAV4S:
      name = f"{platform}_{route.route.split('/')[0][:6]}"
      suite.addTests(loader.loadTestsFromTestCase(type(name, (RecordedDrive,), {"platform": platform, "test_route": route})))
  return suite


if __name__ == "__main__":
  sys.exit(unittest.main(verbosity=2))
