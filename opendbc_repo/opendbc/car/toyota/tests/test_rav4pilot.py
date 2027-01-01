"""RAV4Pilot: a RAV4 2023-25 with a CAN filter in its front radar's line, steered by LTA.

The filter tests run the filter's own C code when RADAR_FILTER_CORE points to its firmware/core folder
(tools/rav4pilot/radar-filter on RAV4Pilot's stable branch), with the panda safety reading the car's bus.
"""
import os
from pathlib import Path
import random
import subprocess
import tempfile
import unittest

from cffi import FFI

from opendbc.can import CANPacker
from opendbc.car import Bus, DT_CTRL, gen_empty_fingerprint, structs
from opendbc.car.can_definitions import CanData
from opendbc.car.toyota.interface import CarInterface
from opendbc.car.toyota.radar_interface import RadarInterface
from opendbc.car.toyota.values import CAR, CarControllerParams, DBC, ToyotaFlags, ToyotaSafetyFlags
from opendbc.safety.tests.common import CANPackerSafety
from opendbc.safety.tests.libsafety import libsafety_py
from opendbc.sunnypilot.car.toyota.values import ToyotaFlagsSP

RAV4 = CAR.TOYOTA_RAV4_TSS2_2023
ButtonType = structs.CarState.ButtonEvent.Type
FILTER_CORE = os.environ.get("RADAR_FILTER_CORE")


def params(candidate=RAV4, filter_heard=True, alpha_long=True):
  fingerprint = gen_empty_fingerprint()
  if filter_heard:
    fingerprint[0][0x2FF] = 4  # this filter's heartbeat is four bytes long
  CP = CarInterface.get_params(candidate, fingerprint, [], alpha_long, False, False)
  CP_SP = CarInterface.get_params_sp(CP, candidate, fingerprint, [], alpha_long, False, False)
  return CP, CP_SP


class TestRadarFilterParams(unittest.TestCase):
  def test_openpilot_longitudinal_through_the_filter(self):
    CP, CP_SP = params()
    self.assertTrue(CP.openpilotLongitudinalControl)
    self.assertTrue(CP_SP.flags & ToyotaFlagsSP.SMART_DSU)
    # the radar, and Toyota's emergency braking in it, stay on
    self.assertFalse(CP.flags & ToyotaFlags.DISABLE_RADAR)
    self.assertFalse(CP.safetyConfigs[0].safetyParam & ToyotaSafetyFlags.STOCK_LONGITUDINAL)
    self.assertTrue(CP.safetyConfigs[0].safetyParam & ToyotaSafetyFlags.LTA)
    self.assertFalse(CP.radarUnavailable)

  def test_toyota_cruise_when_alpha_longitudinal_is_off(self):
    for filter_heard in (False, True):
      CP, _ = params(filter_heard=filter_heard, alpha_long=False)
      self.assertFalse(CP.openpilotLongitudinalControl)
      self.assertFalse(CP.flags & ToyotaFlags.DISABLE_RADAR)
      self.assertTrue(CP.safetyConfigs[0].safetyParam & ToyotaSafetyFlags.STOCK_LONGITUDINAL)

  def test_radar_is_never_silenced_when_the_filter_is_not_heard(self):
    CP, _ = params(filter_heard=False)
    self.assertFalse(CP.flags & ToyotaFlags.DISABLE_RADAR)
    self.assertFalse(CP.openpilotLongitudinalControl)
    self.assertFalse(CP.autoResumeSng)
    self.assertTrue(CP.alphaLongitudinalAvailable)  # or the setting would be cleared for the next start
    self.assertTrue(CP.safetyConfigs[0].safetyParam & ToyotaSafetyFlags.STOCK_LONGITUDINAL)

  def test_other_radar_acc_cars_keep_sunnypilots_behavior(self):
    CP, _ = params(CAR.TOYOTA_RAV4_TSS2_2022, filter_heard=False)
    self.assertTrue(CP.flags & ToyotaFlags.DISABLE_RADAR)
    self.assertTrue(CP.openpilotLongitudinalControl)


class TestFollowDistanceButton(unittest.TestCase):
  def test_button_from_the_four_byte_heartbeat(self):
    CP, CP_SP = params()
    CI = CarInterface(CP, CP_SP)
    nanos, events = 0, []
    for pressed in (False, True, False):
      for _ in range(10):
        nanos += 20_000_000
        heartbeat = bytes([0x80 if pressed else 0x00, 0xF4, 0x00, 0x00])
        ret, _ = CI.update([(nanos, [CanData(0x2FF, heartbeat, 0)])])
        events += [e.pressed for e in ret.buttonEvents if e.type == ButtonType.gapAdjustCruise]
    self.assertEqual(events, [True, False])


def target_frames(packer, counter, timestamp, distance=30., lateral=1., speed=-2., target_id=7, state=5, present=1):
  return [packer.make_can_msg("ACC_TARGET_1", 1, {"COUNTER": counter, "STATE": state, "REL_SPEED": speed, "TARGET_ID": target_id}),
          packer.make_can_msg("ACC_TARGET_2", 1, {"COUNTER": counter, "LONG_DIST": distance, "LAT_DIST": lateral, "PRESENT": present}),
          packer.make_can_msg("ACC_TARGET_3", 1, {"COUNTER": counter, "TIMESTAMP": timestamp})]


class TestRadarTarget(unittest.TestCase):
  def setUp(self):
    self.packer = CANPacker("toyota_tss2_ars510")
    self.nanos = self.counter = 0

  def _run(self, RI, cycles=10, bus=1, **target):
    """Radar cycles of 60 ms, each sent three times at 50 Hz. Returns what the radar interface published"""
    published = []
    for _ in range(cycles):
      timestamp = self.nanos // 1000 + 1
      for _ in range(3):
        self.nanos += 20_000_000
        self.counter = (self.counter + 1) % 16
        frames = [CanData(addr, dat, bus) for addr, dat, _ in target_frames(self.packer, self.counter, timestamp, **target)]
        if (ret := RI.update([(self.nanos, frames)])) is not None:
          published.append(ret)
    return published

  def test_one_point_per_cycle_with_and_without_the_filter(self):
    for filter_heard in (False, True):
      for alpha_long in (False, True):
        with self.subTest(filter_heard=filter_heard, alpha_long=alpha_long):
          CP, CP_SP = params(filter_heard=filter_heard, alpha_long=alpha_long)
          self.assertEqual(DBC[CP.carFingerprint][Bus.radar], "toyota_tss2_ars510")
          self.setUp()
          published = self._run(RadarInterface(CP, CP_SP))
          self.assertEqual(len(published), 10)
          for ret in published[1:]:
            self.assertFalse(ret.errors.canError or ret.errors.radarUnavailableTemporary)
            self.assertEqual(len(ret.points), 1)
            self.assertAlmostEqual(ret.points[0].dRel, 30., delta=0.03)
            self.assertAlmostEqual(ret.points[0].yRel, 1., delta=0.02)
            self.assertAlmostEqual(ret.points[0].vRel, -2., delta=0.13)

  def test_no_point_without_a_target(self):
    RI = RadarInterface(*params())
    self.assertEqual(len(self._run(RI)[-1].points), 1)
    self.assertEqual(len(self._run(RI, state=1, present=0)[-1].points), 0)

  def test_new_track_for_a_new_car(self):
    RI = RadarInterface(*params())
    first = self._run(RI, target_id=7)[-1].points[0].trackId
    second = self._run(RI, target_id=8)[-1].points[0].trackId
    self.assertNotEqual(first, second)


class TestLtaController(unittest.TestCase):
  """Drives the LTA controller with the panda safety in the loop. Adapted from ds-sebastian's LTA tests (MIT)."""

  def setUp(self):
    CP, CP_SP = params()
    self.CI = CarInterface(CP, CP_SP)
    self.params = CarControllerParams(CP)
    self.safety = libsafety_py.libsafety
    self.safety.set_safety_hooks(structs.CarParams.SafetyModel.toyota, CP.safetyConfigs[0].safetyParam)
    self.safety.init_tests()
    self.packer = CANPackerSafety("toyota_nodsu_pt_generated")
    self.frame = 0

  def _step(self, speed, angle, lat_active, desired=None, offset=0., driver_torque=0., rate=0.):
    """Runs the controller until it sends STEERING_LTA. angle is the torque sensor angle. Returns (request, safety allowed)"""
    while True:
      for _ in range(6):
        self.safety.safety_rx_hook(self.packer.make_can_msg_safety("WHEEL_SPEEDS", 0, {f"WHEEL_SPEED_{n}": speed * 3.6 for n in ("FR", "FL", "RR", "RL")}))
        # the safety keeps the last few samples, keep them all equal to this frame's
        self.safety.safety_rx_hook(self.packer.make_can_msg_safety("STEER_TORQUE_SENSOR", 0, {"STEER_ANGLE": angle,
                                                                                               "STEER_TORQUE_DRIVER": driver_torque}))
      self.safety.set_controls_allowed(True)
      self.CI.CS.out = structs.CarState(vEgo=speed, vEgoRaw=speed, steeringAngleDeg=angle - offset, steeringAngleOffsetDeg=offset,
                                        steeringTorque=driver_torque, steeringRateDeg=rate)
      CC = structs.CarControl(latActive=lat_active, enabled=lat_active)
      CC.actuators.steeringAngleDeg = (angle if desired is None else desired) - offset
      _, can_sends = self.CI.CC.update(CC.as_reader(), structs.CarControlSP(), self.CI.CS, int(self.frame * DT_CTRL * 1e9))
      self.frame += 1
      self.safety.set_timer(int(self.frame * DT_CTRL * 1e6))
      for addr, dat, bus in can_sends:
        if addr == 0x191:
          angle_can = (dat[1] << 8) | dat[2]
          self.sent_angle = (angle_can - (1 << 16) if angle_can & 0x8000 else angle_can) * 0.0573
          return bool(dat[0] & 1), self.safety.safety_tx_hook(libsafety_py.make_CANPacket(addr, bus, dat))

  def test_request_cut_follows_wheel(self):
    for _ in range(100):
      self.assertEqual((True, True), self._step(10., 5., True, desired=15.))
    for _ in range(50):
      self.assertEqual((False, True), self._step(10., 5., True, desired=15., driver_torque=600.))

  def test_override_follows_wheel(self):
    for _ in range(100):
      self._step(10., 5., True, desired=15.)
    self.assertAlmostEqual(self.sent_angle, 15., delta=0.06)
    for _ in range(100):
      self.assertEqual((True, True), self._step(10., 5., True, desired=15., driver_torque=200.))
    self.assertAlmostEqual(self.sent_angle, 5., delta=0.06)

  def test_driver_torque_blend(self):
    start, end = self.params.LTA_DRIVER_BLEND_START, self.params.MAX_LTA_DRIVER_TORQUE_ALLOWANCE
    for driver_torque, expected in ((0., 10.), (start, 10.), ((start + end) / 2, 5.), (end - 1, 10. / (end - start))):
      with self.subTest(driver_torque=driver_torque):
        self.setUp()
        for _ in range(200):
          self.assertEqual((True, True), self._step(10., 0., True, desired=10., driver_torque=driver_torque))
        self.assertAlmostEqual(self.sent_angle, expected, delta=0.06)

  def test_release_in_fast_driver_turn(self):
    for sign in (-1, 1):
      with self.subTest(sign=sign):
        self.setUp()
        for _ in range(50):
          self.assertEqual((True, True), self._step(5., sign * 10., True))
        wheel = 10.
        while wheel < 300.:
          wheel += 150. * DT_CTRL * 2  # STEERING_LTA period
          self.assertEqual((False, True), self._step(5., sign * wheel, True, desired=sign * 10., driver_torque=sign * 150., rate=sign * 150.))
        released = 0
        while self._step(5., sign * 10., True) == (False, True):
          released += 1
        self.assertEqual(released, self.params.LTA_RELEASE_FRAMES - 1)
        self.assertEqual((True, True), self._step(5., sign * 10., True))

  def test_no_release_hands_off(self):
    for sign in (-1, 1):
      with self.subTest(sign=sign):
        self.setUp()
        for _ in range(100):
          self.assertEqual((True, True), self._step(2., sign * 92., True))
        for _ in range(50):
          self.assertEqual((True, True), self._step(5., sign * 20., True, rate=sign * 150.))

  def test_safety_never_blocks_the_controller(self):
    for seed in range(40):
      with self.subTest(seed=seed):
        rng = random.Random(seed)
        self.setUp()
        speed, wheel, desired, torque, rate, offset = rng.uniform(1, 35), 0., 0., 0., 0., rng.uniform(-4, 4)
        lat_active = True
        for _ in range(400):
          speed = min(max(speed + rng.uniform(-0.05, 0.05), 0.5), 38.)
          if rng.random() < 0.02:
            desired = rng.uniform(-120., 120.)
          if rng.random() < 0.03:
            torque, rate = rng.choice((0., 0., 30., 90., 149., 151., 400., 600.)) * rng.choice((-1, 1)), rng.uniform(-300., 300.)
          if rng.random() < 0.01:
            lat_active = not lat_active
          wheel = min(max(wheel + rate * DT_CTRL * 2, -400.), 400.)
          rate *= 0.95
          _, allowed = self._step(speed, wheel, lat_active, desired=desired, offset=offset, driver_torque=torque, rate=rate)
          self.assertTrue(allowed)


@unittest.skipUnless(FILTER_CORE, "RADAR_FILTER_CORE isn't set")
class TestFilterWithPanda(unittest.TestCase):
  """The filter's firmware rules between a simulated radar and the car, with the panda watching the car's bus."""

  @classmethod
  def setUpClass(cls):
    cls.ffi = FFI()
    cls.ffi.cdef("""
      typedef struct { uint32_t id; bool extended; bool rtr; uint8_t len; uint8_t data[8]; } rf_frame_t;
      typedef struct { uint32_t start_us, last_op_acc_us, last_radar_acc_us, last_heartbeat_us, last_drop_us;
                       bool started, op_seen, radar_acc_seen, drop_seen, distance_button; uint8_t counter; } rf_state_t;
      void rf_reset(rf_state_t *s);
      bool rf_on_car_frame(rf_state_t *s, uint32_t now_us, const rf_frame_t *f);
      bool rf_on_radar_frame(rf_state_t *s, uint32_t now_us, const rf_frame_t *f);
      bool rf_tick(rf_state_t *s, uint32_t now_us, rf_frame_t *hb);
    """)
    cls.build = tempfile.TemporaryDirectory()
    cls.addClassCleanup(cls.build.cleanup)
    library = f"{cls.build.name}/filter.so"
    subprocess.check_call(["cc", "-shared", "-fPIC", "-I", FILTER_CORE, str(Path(FILTER_CORE) / "radar_filter.c"), "-o", library])
    cls.filter = cls.ffi.dlopen(library)

  def setUp(self):
    CP, CP_SP = params()
    self.CI = CarInterface(CP, CP_SP)
    self.safety = libsafety_py.libsafety
    self.safety.set_safety_hooks(structs.CarParams.SafetyModel.toyota, CP.safetyConfigs[0].safetyParam)
    self.safety.init_tests()
    self.packer = CANPacker("toyota_nodsu_pt_generated")
    self.state = self.ffi.new("rf_state_t *")
    self.filter.rf_reset(self.state)
    self.on_car_bus = {}
    self.radar_acc_blocked = 0

  def _frame(self, addr, dat):
    return self.ffi.new("rf_frame_t *", {"id": addr, "len": len(dat), "data": dat})

  def _to_car(self, addr, dat):
    self.on_car_bus[addr] = self.on_car_bus.get(addr, 0) + 1
    self.safety.safety_rx_hook(libsafety_py.make_CANPacket(addr, 0, dat))

  def _drive(self, milliseconds, sending, start=0, button=0):
    """The radar's frames at the car's real rates, and openpilot's 0x343 from the real controller while sending"""
    for ms in range(start, start + milliseconds):
      now = ms * 1000
      self.safety.set_timer(now)
      radar = []
      if ms % 30 == 0:
        radar += [self.packer.make_can_msg("ACC_CONTROL", 0, {"ACC_TYPE": 1, "DISTANCE": button})[:2], (0x283, bytes(7))]
      if ms % 50 == 5:
        radar += [(0x344, bytes(8))]
      if ms % 1000 == 7:
        radar += [(0x411, bytes(8))]
      if ms % 10 == 3 and sending(ms):
        self.CI.CS.out = structs.CarState(vEgo=20., vEgoRaw=20.)
        _, can_sends = self.CI.CC.update(structs.CarControl().as_reader(), structs.CarControlSP(), self.CI.CS, now * 1000)
        for addr, dat, bus in can_sends:
          if addr == 0x343:
            self.assertTrue(self.safety.safety_tx_hook(libsafety_py.make_CANPacket(addr, bus, dat)))
            self.assertFalse(self.filter.rf_on_car_frame(self.state, now, self._frame(addr, dat)), "the radar must not get openpilot's command")
      for addr, dat in radar:
        if self.filter.rf_on_radar_frame(self.state, now, self._frame(addr, dat)):
          self._to_car(addr, dat)
        else:
          self.assertEqual(addr, 0x343, "the filter may hold back nothing but the cruise command")
          self.radar_acc_blocked += 1
      heartbeat = self.ffi.new("rf_frame_t *")
      if self.filter.rf_tick(self.state, now, heartbeat):
        self._to_car(heartbeat.id, bytes(heartbeat.data[0:heartbeat.len]))
    return start + milliseconds

  def test_openpilot_replaces_only_the_cruise_command(self):
    self._drive(20_000, lambda ms: True, start=10)  # openpilot's first command is out before the radar's next one
    self.assertFalse(self.safety.get_relay_malfunction())
    self.assertNotIn(0x343, self.on_car_bus)
    self.assertGreater(self.radar_acc_blocked, 600)
    # the pre-collision messages keep their rates
    self.assertAlmostEqual(self.on_car_bus[0x283], 20_000 / 30, delta=2)
    self.assertAlmostEqual(self.on_car_bus[0x344], 400, delta=2)
    self.assertEqual(self.on_car_bus[0x411], 20)
    self.assertAlmostEqual(self.on_car_bus[0x2FF], 1000, delta=2)

  def test_short_stutter_is_covered_by_the_filter(self):
    # openpilot sends every 30 ms, so 60 ms without it leaves a gap of up to 130 ms. The filter waits 150 ms.
    self._drive(10_000, lambda ms: ms < 100 or ms % 2000 > 60, start=10)
    self.assertFalse(self.safety.get_relay_malfunction())

  def test_panda_stops_openpilot_when_the_radars_command_comes_back(self):
    # openpilot silent for more than 150 ms: the filter hands cruise back to the radar, and panda blocks openpilot until restart
    now = self._drive(3_000, lambda ms: True, start=10)
    self.assertFalse(self.safety.get_relay_malfunction())
    self._drive(300, lambda ms: False, start=now)
    self.assertTrue(self.safety.get_relay_malfunction())


if __name__ == "__main__":
  unittest.main()
