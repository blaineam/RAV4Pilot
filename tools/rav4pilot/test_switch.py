"""python3 -m unittest discover -s tools/rav4pilot. Runs comma/switch.sh against a made-up comma."""
import os
from pathlib import Path
import shutil
import signal
import subprocess
import tempfile
import time
import unittest

SCRIPT = Path(__file__).resolve().parent / 'comma/switch.sh'
AGNOS = '''import os, sys
from pathlib import Path
root = Path(os.environ['FAKE'])
want = Path('launch_env.sh').read_text().split('"')[3]
other = '_b' if (root / 'active').read_text() == '_a' else '_a'
with open(root / 'log', 'a') as f:
  if (root / ('os' + other)).read_text() != want:
    f.write(f'download {want}\\n')
    (root / ('os' + other)).write_text(want)
  if '--swap' in sys.argv:
    f.write(f'swap to {other}\\n')
    (root / 'active').write_text(other)
'''
WRAPPED = b'SPCACHE\x01\x00\x00\x00\x10{"schema": "star"}\xff\xfe'
CAR_RECORDS = ('CarParamsPersistent', 'CarParamsPrevRoute', 'CalibrationParams', 'LiveParametersV2', 'LiveTorqueParameters', 'LiveDelay')
# openpilot: writes a setting until it is told to stop, like the real one
MANAGER = '''import signal, sys, time
from pathlib import Path
signal.signal(signal.SIGTERM, lambda *_: sys.exit(1))
while True:
  Path(sys.argv[1]).write_bytes(b'SPCACHE\\x01 written while running') if sys.argv[1] != '-' else None
  time.sleep(0.05)
'''
FAKES = {
  # the slot that is running only changes at a reboot
  'abctl': 'if [ "$1" = --boot_slot ]; then cat "$FAKE/running"; else echo "activate $2" >> "$FAKE/log"; [ "$2" = 0 ] && printf _a > "$FAKE/active" || printf _b > "$FAKE/active"; fi',
  'mount': 'case "$3" in */system_a) cp "$FAKE/os_a" "$4/VERSION";; */system_b) cp "$FAKE/os_b" "$4/VERSION";; *) exit 1;; esac',
  'umount': 'rm -f "$1/VERSION"',
  'reboot': 'echo reboot >> "$FAKE/log"; cp "$FAKE/active" "$FAKE/running"; cp "$FAKE/os$(cat "$FAKE/active")" "$FAKE/VERSION"',
  'sudo': '"$@"',
}


def run(*args, cwd=None):
  return subprocess.run(args, cwd=cwd, capture_output=True, text=True, check=True).stdout.strip()


class SwitchTest(unittest.TestCase):
  def setUp(self):
    folder = tempfile.TemporaryDirectory()
    self.addCleanup(folder.cleanup)
    self.root = Path(folder.name)
    self.data = self.root / 'data'
    (self.root / 'bin').mkdir()
    for name, body in FAKES.items():
      path = self.root / 'bin' / name
      path.write_text('#!/usr/bin/env bash\n' + body + '\n')
      path.chmod(0o755)
    remote = self.root / 'remote'
    run('git', 'init', '-q', str(remote))
    self.commits = {}
    for branch, os_version in (('rav4pilot', '20.8.3'), ('rav4pilot-sunnypilot', '20.8-sunnypilot.1')):
      run('git', 'switch', '-q', '--orphan', branch, cwd=remote)
      for name, text in {'launch_env.sh': f'if [ -z "$AGNOS_VERSION" ]; then\n  export AGNOS_VERSION="{os_version}"\nfi\n', 'prebuilt': '', 'which': branch,
                         'openpilot/common/hardware/comma/agnos.json': '[]', 'openpilot/common/hardware/comma/agnos.py': AGNOS}.items():
        (remote / name).parent.mkdir(parents=True, exist_ok=True)
        (remote / name).write_text(text)
      run('git', 'add', '-A', cwd=remote)
      run('git', '-c', 'user.name=t', '-c', 'user.email=t@example.com', 'commit', '-q', '-m', branch, cwd=remote)
      self.commits[branch] = run('git', 'rev-parse', 'HEAD', cwd=remote)
    self.sunny, self.star = self.commits['rav4pilot-sunnypilot'], self.commits['rav4pilot']
    self.url = f'file://{remote}'
    run('git', 'clone', '-q', '--depth', '1', '--branch', 'rav4pilot', self.url, str(self.data / 'openpilot'))
    (self.data / 'openpilot/.overlay_init').touch()
    (self.data / 'params/real').mkdir(parents=True)
    (self.data / 'params/d').symlink_to(self.data / 'params/real')
    self.set(IsOffroad='1', IsEngaged='0', StarPilotOnly='mine', AlphaLongitudinalEnabled='1')
    for name, text in {'active': '_a', 'running': '_a', 'os_a': '20.8.3', 'os_b': 'older', 'VERSION': '20.8.3', 'log': ''}.items():
      (self.root / name).write_text(text)

  def set(self, **params):
    for name, value in params.items():
      (self.data / 'params/d' / name).write_text(value)

  def start(self, *command, **kwargs):
    process = subprocess.Popen(command, start_new_session=True, **kwargs)
    self.addCleanup(process.wait)
    self.addCleanup(lambda: os.killpg(process.pid, signal.SIGKILL) if process.poll() is None else None)
    return process

  def openpilot(self, writes='-', pandad='exec -a ./pandad sleep 60'):
    """A manager and the process that talks to the panda."""
    (self.root / 'manager.py').write_text(MANAGER)
    manager = self.start('python3', str(self.root / 'manager.py'), str(writes))
    if pandad:
      self.start('bash', '-c', pandad)
    time.sleep(0.3)
    return manager

  def wrap(self):
    for name in CAR_RECORDS:
      (self.data / 'params/d' / name).write_bytes(WRAPPED + name.encode())

  def assert_wrapped(self):
    for name in CAR_RECORDS:
      self.assertEqual((self.data / 'params/d' / name).read_bytes(), WRAPPED + name.encode())

  def switch(self, *args, ok=True):
    env = {**os.environ, 'FAKE': str(self.root), 'SWITCH_DATA': str(self.data), 'SWITCH_URL': self.url, 'SWITCH_WATCH': '2', 'SWITCH_STOP': '3',
           'SWITCH_MANAGER': str(self.root / 'manager.py'),
           'SWITCH_VERSION_FILE': str(self.root / 'VERSION'), 'PATH': f"{self.root / 'bin'}:{os.environ['PATH']}"}
    result = subprocess.run(['bash', str(SCRIPT), *args], env=env, capture_output=True, text=True)
    self.assertEqual(result.returncode == 0, ok, result.stdout + result.stderr)
    return result.stdout + result.stderr

  def installed(self):
    return run('git', 'rev-parse', 'HEAD', cwd=self.data / 'openpilot')

  def log(self):
    return (self.root / 'log').read_text().split('\n')[:-1]

  def param(self, name):
    path = self.data / 'params/d' / name
    return path.read_text() if path.exists() else None

  def first_boot(self):
    """openpilot deletes the settings it doesn't know."""
    (self.data / 'params/d/StarPilotOnly').unlink()
    self.set(SunnyOnly='new')

  def test_there_and_back(self):
    self.switch('prepare', self.sunny)
    self.assertEqual((self.installed(), self.log()), (self.star, ['download 20.8-sunnypilot.1']))
    self.openpilot()
    self.assertIn(self.sunny, self.switch('status'))
    self.switch('install', self.sunny)
    self.assertEqual(self.installed(), self.sunny)
    self.assertEqual(self.log()[1:], ['swap to _b', 'reboot'])
    self.assertEqual((self.root / 'VERSION').read_text(), '20.8-sunnypilot.1')
    self.assertEqual(self.param('StarPilotOnly'), 'mine')
    self.first_boot()

    (self.data / 'safe_staging/finalized').mkdir(parents=True)
    self.switch('back')
    self.assertEqual(self.installed(), self.star)
    self.assertEqual(self.log()[3:], ['activate 0', 'reboot'])  # nothing to download
    self.assertEqual((self.root / 'VERSION').read_text(), '20.8.3')
    self.assertEqual((self.param('StarPilotOnly'), self.param('SunnyOnly'), self.param('AlphaLongitudinalEnabled')), ('mine', None, '1'))
    self.assertFalse((self.data / 'openpilot/.overlay_init').exists())
    self.assertTrue((self.data / 'params/d').is_symlink())

    # and there again
    self.switch('prepare', self.sunny)
    self.switch('install', self.sunny)
    self.assertEqual(self.installed(), self.sunny)

  def test_back_downloads_the_os_when_its_slot_was_reused(self):
    self.switch('prepare', self.sunny)
    self.switch('install', self.sunny)
    (self.root / 'os_a').write_text('20.9-sunnypilot')
    self.switch('back')
    self.assertEqual(self.log()[3:], ['download 20.8.3', 'swap to _a', 'reboot'])
    self.assertEqual(self.installed(), self.star)

  def test_back_when_openpilot_never_started(self):
    self.switch('prepare', self.sunny)
    self.switch('install', self.sunny)
    (self.data / 'params/d/IsOffroad').unlink()
    self.switch('back')
    self.assertEqual(self.installed(), self.star)

  def test_starpilots_car_records_are_set_aside_and_come_back(self):
    self.wrap()
    self.switch('prepare', self.sunny)
    self.switch('install', self.sunny)
    self.assertEqual([self.param(name) for name in CAR_RECORDS], [None] * 6)
    self.assertEqual(self.param('StarPilotOnly'), 'mine')
    self.set(CarParamsPersistent='sunny', CalibrationParams='sunny')  # sunnypilot writes its own
    self.switch('back')
    self.assert_wrapped()

  def test_back_after_an_install_that_left_them(self):
    """The first install had no set-aside step: the settings were saved, and the six files were moved by hand afterwards."""
    self.wrap()
    self.switch('prepare', self.sunny)
    self.switch('install', self.sunny)
    shutil.rmtree(self.data / 'rav4pilot-switch/starpilot-format')
    self.switch('back')
    self.assert_wrapped()

  def test_openpilot_stops_before_the_settings_are_touched(self):
    for command, writes in (('install', 'CarParamsPersistent'), ('back', 'CalibrationParams')):
      with self.subTest(command=command):
        if command == 'install':
          self.switch('prepare', self.sunny)
        manager = self.openpilot(self.data / 'params/d' / writes)
        self.switch(command, *([self.sunny] if command == 'install' else []))
        self.assertIsNotNone(manager.poll())
        self.assertIsNone(self.param(writes))

  def test_install_changes_nothing_when_openpilot_does_not_stop(self):
    self.switch('prepare', self.sunny)
    (self.root / 'manager.py').write_text('import signal, time\nsignal.signal(signal.SIGTERM, signal.SIG_IGN)\ntime.sleep(60)\n')
    self.start('python3', str(self.root / 'manager.py'))
    time.sleep(0.3)
    self.assertIn('partway', self.switch('install', self.sunny, ok=False))
    self.assertEqual(self.installed(), self.star)
    self.assertNotIn('reboot', self.log())

  def test_status_finds_crashes(self):
    self.assertIn("manager isn't running", self.switch('status', ok=False))
    self.openpilot(pandad='while true; do (exec -a ./pandad sleep 0.3); sleep 0.1; done')
    self.assertRegex(self.switch('status', ok=False), r'NOT HEALTHY.*\./pandad restarted \d+ times')

  def test_status_is_quiet_about_short_lived_forks(self):
    self.openpilot()
    self.start('bash', '-c', '(while true; do (exec -a openpilot.system.updated sleep 0.2); done) & exec -a openpilot.system.updated sleep 60')
    self.assertNotIn('NOT HEALTHY', self.switch('status'))

  def test_status_finds_settings_sunnypilot_cannot_read(self):
    self.switch('prepare', self.sunny)
    self.switch('install', self.sunny)
    self.openpilot()
    self.switch('status')
    self.wrap()
    self.assertIn('CarParamsPersistent', self.switch('status', ok=False))

  def test_refuses_while_the_car_is_on(self):
    self.switch('prepare', self.sunny)
    for state in ('0', ''):
      self.set(IsOffroad=state)
      for command in (('prepare', self.sunny), ('install', self.sunny)):
        self.assertIn('STOPPED', self.switch(*command, ok=False))
    self.assertEqual(self.installed(), self.star)

  def test_refuses_any_other_commit(self):
    for commit in ('', self.sunny[:9], self.star):
      self.switch('prepare', commit, ok=False)
    self.switch('install', self.sunny, ok=False)
    self.switch('back', ok=False)
    self.assertEqual((self.installed(), self.log()), (self.star, []))

  def test_refuses_damaged_files(self):
    self.switch('prepare', self.sunny)
    (self.data / 'rav4pilot-next/which').write_text('changed')
    self.switch('install', self.sunny, ok=False)
    shutil.rmtree(self.data / 'rav4pilot-next')
    self.switch('install', self.sunny, ok=False)
    self.assertEqual(self.installed(), self.star)


if __name__ == '__main__':
  unittest.main()
