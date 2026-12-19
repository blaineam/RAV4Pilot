"""Owner-selected LKA torque steering for RAV4 2023-25 EPS firmware that follows it (values.RAV4_LKA_EPS_FW).

The stock camera steers these by LTA (angle), and openpilot does the same by default. On the listed EPS firmware the
owner can choose STEERING_LKA torque instead, steered and tuned like the 2022 RAV4. Every safety word on this platform
differs between LTA and LKA only by ToyotaSafetyFlags.LTA, so the switch clears that flag and nothing else in it.
"""
from opendbc.car import structs
from opendbc.car.interfaces import CarInterfaceBase
from opendbc.car.toyota.values import CAR, ToyotaFlags, ToyotaSafetyFlags, rav4_lka_eps

SteerControlType = structs.CarParams.SteerControlType


def supported(cp) -> bool:
  return bool(
    cp is not None and cp.brand == "toyota" and cp.carFingerprint == CAR.TOYOTA_RAV4_TSS2_2023
    and not (cp.notCar or cp.passive or cp.dashcamOnly or cp.secOcRequired)
    and cp.steerControlType == SteerControlType.angle and cp.flags & ToyotaFlags.ANGLE_CONTROL
    and len(cp.safetyConfigs) == 1 and cp.safetyConfigs[0].safetyModel == structs.CarParams.SafetyModel.toyota
    and cp.safetyConfigs[0].safetyParam & ToyotaSafetyFlags.LTA
    and rav4_lka_eps(cp.carFingerprint, cp.carFw)
  )


def selected(cp) -> bool:
  return bool(cp is not None and cp.carFingerprint == CAR.TOYOTA_RAV4_TSS2_2023 and cp.steerControlType == SteerControlType.torque and
              not cp.flags & ToyotaFlags.ANGLE_CONTROL and rav4_lka_eps(cp.carFingerprint, cp.carFw))


def prepare(cp, requested: bool, fingerprint=None) -> bool:
  """Switch a supported car to LKA when requested, at startup before the car controller is built."""
  if not requested or not supported(cp):
    return False
  cp.flags &= ~int(ToyotaFlags.ANGLE_CONTROL)
  cp.steerControlType = SteerControlType.torque
  cp.safetyConfigs[0].safetyParam &= ~int(ToyotaSafetyFlags.LTA)

  # tuned like the 2022 RAV4, as interface.py tunes torque cars; this platform has no torque tune of its own
  CarInterfaceBase.configure_torque_tune(CAR.TOYOTA_RAV4_TSS2_2022, cp.lateralTuning)
  cp.steerActuatorDelay = 0.12
  cp.steerLimitTimer = 0.4

  # torque cars with the four-byte radar filter take its button forwarding, as interface.py sets for them
  if cp.flags & ToyotaFlags.RADAR_CAN_FILTER and isinstance(fingerprint, dict) and fingerprint.get(0, {}).get(0x2FF) == 4:
    cp.flags |= int(ToyotaFlags.FILTER_BUTTONS)
  return True
