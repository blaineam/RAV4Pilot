from dataclasses import replace
from types import SimpleNamespace

from opendbc.car import structs
from opendbc.car.toyota import lka_steering
from opendbc.car.toyota.tests.test_rav4_lka_eps import LKA_EPS, LTA_EPS, filter_fingerprint, params as car_params
from opendbc.car.toyota.values import CAR
from openpilot.common.params import Params
from openpilot.starpilot.galaxy.settings import AuthorityContext, _qualified
from openpilot.starpilot.ui.feature_settings_owner import FeatureSettingsOwner
from openpilot.starpilot.ui.feature_settings_state import FeaturePage, row_change
from openpilot.starpilot.ui.vehicle_bool import VEHICLE_BOOL_KEYS, confirmation_question
from openpilot.starpilot.vehicle_preferences import VehicleStartupPreferences

KEY = 'ToyotaLkaSteering'


def owner_for(params, current):
  # the real authority: 'vehicle' means Automatic Brake Hold support, which no RAV4 2023-25 has (radar ACC), so LKA must not need it
  def authority(group):
    return _qualified(AuthorityContext(parked=current.parked, cp=current.cp, cp_raw=None), group, params=params)
  return FeatureSettingsOwner(params, authority,
                              vehicle_fingerprint=lambda: current.cp.carFingerprint, vehicle_params=lambda: current.cp)


def rows(owner, current):
  state = owner.snapshot(FeaturePage.VEHICLE, parked=current.parked, system_long=True, lateral_context=True, metric=False)
  return [row for row in state.rows if row.key == KEY]


def set_lka(owner, current, value):
  row, = rows(owner, current)
  request = row_change(row)
  assert request is not None and request.value == value
  assert request.key in VEHICLE_BOOL_KEYS and 'next startup' in confirmation_question(request)
  assert not owner.apply(request)
  request = replace(request, confirmation=True)
  current.parked = False
  assert not owner.apply(request)
  current.parked = True
  assert owner.apply(request)


def startup(params, eps, fingerprint=None):
  cp = car_params(eps, fingerprint=fingerprint)
  return VehicleStartupPreferences.read(params, enabled=True).prepare(cp, fingerprints=fingerprint)


def test_listed_eps_can_choose_lka_and_back(tmp_path):
  params = Params(str(tmp_path))
  current = SimpleNamespace(cp=car_params([LKA_EPS]), parked=True)
  owner = owner_for(params, current)

  # off by default: the car keeps LTA
  row, = rows(owner, current)
  assert row.available and row.value == 'Off'
  assert startup(params, [LKA_EPS]).steerControlType == structs.CarParams.SteerControlType.angle

  set_lka(owner, current, 'On')
  current.cp = startup(params, [LKA_EPS])
  assert lka_steering.selected(current.cp)

  # still offered on the LKA car, so the owner can turn it off again
  set_lka(owner, current, 'Off')
  assert startup(params, [LKA_EPS]).steerControlType == structs.CarParams.SteerControlType.angle


def test_radar_filter_car_keeps_its_filter(tmp_path):
  params = Params(str(tmp_path))
  params.put_bool(KEY, True, block=True)
  from opendbc.car.toyota import radar_filter
  cp = startup(params, [LKA_EPS], filter_fingerprint())
  assert lka_steering.selected(cp) and radar_filter.configured(cp)


def test_safe_mode_and_unlisted_eps_keep_lta(tmp_path):
  params = Params(str(tmp_path))
  params.put_bool(KEY, True, block=True)
  assert not lka_steering.selected(startup(params, [LTA_EPS]))
  current = SimpleNamespace(cp=car_params([LTA_EPS]), parked=True)
  assert not rows(owner_for(params, current), current)

  params.put_bool('SafeMode', True, block=True)
  assert not lka_steering.selected(startup(params, [LKA_EPS]))


def test_other_toyotas_are_not_offered(tmp_path):
  from opendbc.car import gen_empty_fingerprint
  from opendbc.car.toyota.interface import CarInterface
  params = Params(str(tmp_path))
  current = SimpleNamespace(cp=CarInterface.get_params(CAR.TOYOTA_RAV4_TSS2_2022, gen_empty_fingerprint(), [], False, False, False), parked=True)
  assert not rows(owner_for(params, current), current)
