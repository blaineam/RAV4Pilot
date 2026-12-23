"""RAV4 2023-25 EPS firmware on values.RAV4_LKA_EPS_FW can be switched to LKA torque by its owner; nothing else changes."""
import pytest

from opendbc.car import gen_empty_fingerprint, structs
from opendbc.car.toyota import eps8_sdsu, lka_steering, pedal, radar_filter
from opendbc.car.toyota.fingerprints import FW_VERSIONS
from opendbc.car.toyota.interface import CarInterface
from opendbc.car.toyota.values import CAR, RAV4_LKA_EPS_FW, ToyotaFlags, ToyotaSafetyFlags, rav4_lka_eps

Ecu = structs.CarParams.Ecu
SteerControlType = structs.CarParams.SteerControlType
RAV4_2023_EPS = FW_VERSIONS[CAR.TOYOTA_RAV4_TSS2_2023][(Ecu.eps, 0x7a1, None)]
LKA_EPS = sorted(RAV4_LKA_EPS_FW)[0]
LTA_EPS = next((fw for fw in RAV4_2023_EPS if fw not in RAV4_LKA_EPS_FW), b'8965B0R99000\x00\x00\x00\x00\x00\x00')  # any unlisted EPS
RAV4_2022_EPS = FW_VERSIONS[CAR.TOYOTA_RAV4_TSS2_2022][(Ecu.eps, 0x7a1, None)][0]


def firmware(candidate, eps):
  fw = [structs.CarParams.CarFw(ecu=ecu, address=addr, subAddress=sub or 0, fwVersion=versions[0], brand='toyota', bus=0)
        for (ecu, addr, sub), versions in FW_VERSIONS[candidate].items() if ecu != Ecu.eps]
  fw += [structs.CarParams.CarFw(ecu=Ecu.eps, address=0x7a1, fwVersion=v, brand='toyota', bus=0) for v in eps]
  return fw


def filter_fingerprint():
  fingerprint = gen_empty_fingerprint()
  fingerprint[0][0x2FF] = 4
  return fingerprint


def params(eps, candidate=CAR.TOYOTA_RAV4_TSS2_2023, fingerprint=None, alpha_long=False):
  fw = firmware(candidate, eps)
  cp = CarInterface.get_params(candidate, fingerprint or gen_empty_fingerprint(), fw, alpha_long, False, False)
  cp.carFw = fw  # as car_helpers.get_car does before startup preferences run
  return cp


def lka(fingerprint=None, alpha_long=False):
  cp = params([LKA_EPS], fingerprint=fingerprint, alpha_long=alpha_long)
  assert lka_steering.prepare(cp, True, fingerprint)
  return cp


def test_allowlist_is_known_rav4_2023_firmware():
  assert RAV4_LKA_EPS_FW <= set(RAV4_2023_EPS)


def test_eps_that_ignored_lka_stays_on_lta():
  # stayed in LKA standby through a drive's torque requests: a saved LKA choice must leave it on LTA
  cp = params([b'\x028965B0R11000\x00\x00\x00\x008965B0R12000\x00\x00\x00\x00'])
  before = cp.to_dict()
  assert not lka_steering.supported(cp) and not lka_steering.prepare(cp, True)
  assert cp.to_dict() == before and cp.steerControlType == SteerControlType.angle
  assert cp.safetyConfigs[0].safetyParam & ToyotaSafetyFlags.LTA


@pytest.mark.parametrize('eps', [[LKA_EPS], [LTA_EPS]], ids=['listed', 'unlisted'])
def test_detection_keeps_lta(eps):
  cp = params(eps)
  assert cp.steerControlType == SteerControlType.angle and cp.flags & ToyotaFlags.ANGLE_CONTROL
  assert cp.safetyConfigs[0].safetyParam & ToyotaSafetyFlags.LTA


def test_not_requested_changes_nothing():
  cp = params([LKA_EPS])
  before = cp.to_dict()
  assert not lka_steering.prepare(cp, False)
  assert cp.to_dict() == before and not lka_steering.selected(cp)


@pytest.mark.parametrize('alpha_long', [False, True])
def test_selected_steers_like_the_2022(alpha_long):
  cp = lka(alpha_long=alpha_long)
  ref = params([RAV4_2022_EPS], CAR.TOYOTA_RAV4_TSS2_2022, alpha_long=alpha_long)
  assert lka_steering.selected(cp)
  assert cp.steerControlType == SteerControlType.torque and not cp.flags & ToyotaFlags.ANGLE_CONTROL
  assert cp.safetyConfigs[0].safetyParam == ref.safetyConfigs[0].safetyParam
  assert cp.lateralTuning.to_dict() == ref.lateralTuning.to_dict()
  assert (cp.steerActuatorDelay, cp.steerLimitTimer) == (ref.steerActuatorDelay, ref.steerLimitTimer)
  assert not lka_steering.prepare(cp, True)  # once only


@pytest.mark.parametrize('eps', [[LTA_EPS], [LKA_EPS, LTA_EPS], []], ids=['unlisted', 'mixed', 'none'])
def test_unlisted_eps_keeps_lta(eps):
  cp = params(eps)
  before = cp.to_dict()
  assert not lka_steering.supported(cp) and not lka_steering.prepare(cp, True)
  assert cp.to_dict() == before


@pytest.mark.parametrize('field', ['passive', 'dashcamOnly', 'notCar'])
def test_inactive_car_is_not_switched(field):
  cp = params([LKA_EPS])
  setattr(cp, field, True)
  assert not lka_steering.prepare(cp, True)


@pytest.mark.parametrize('candidate', [c for c in CAR if c != CAR.TOYOTA_RAV4_TSS2_2023])
def test_only_the_rav4_2023_platform(candidate):
  fw = [structs.CarParams.CarFw(ecu=Ecu.eps, address=0x7a1, fwVersion=LKA_EPS)]
  assert not rav4_lka_eps(candidate, fw)


@pytest.mark.parametrize('alpha_long', [False, True])
def test_radar_filter_takes_the_torque_profile(alpha_long):
  fingerprint = filter_fingerprint()
  cp = lka(fingerprint, alpha_long)
  ref = params([RAV4_2022_EPS], CAR.TOYOTA_RAV4_TSS2_2022, filter_fingerprint(), alpha_long)
  _, long_word, stock_word = radar_filter.PROFILES[CAR.TOYOTA_RAV4_TSS2_2022]
  assert cp.flags & ToyotaFlags.RADAR_CAN_FILTER and not cp.flags & ToyotaFlags.DISABLE_RADAR
  assert cp.flags & ToyotaFlags.FILTER_BUTTONS and ref.flags & ToyotaFlags.FILTER_BUTTONS
  assert cp.safetyConfigs[0].safetyParam == ref.safetyConfigs[0].safetyParam == (long_word if alpha_long else stock_word)
  assert radar_filter.configured(cp)
  if alpha_long:
    assert radar_filter.prepare_stock(cp)
    assert cp.safetyConfigs[0].safetyParam == stock_word and not cp.openpilotLongitudinalControl


def test_radar_filter_lta_profile_unchanged():
  cp = params([LTA_EPS], fingerprint=filter_fingerprint(), alpha_long=True)
  assert cp.safetyConfigs[0].safetyParam == radar_filter.LONG_WORD and radar_filter.configured(cp)


def test_safety_words_follow_steering_type():
  selected, lta = lka(), params([LTA_EPS])
  assert eps8_sdsu.words(selected) == (0x8049, 0x8249) and eps8_sdsu.words(lta) == (0x8449, 0x8649)
  assert pedal.long_word(selected) == pedal.LONG_WORD and pedal.long_word(lta) == 0x2449
