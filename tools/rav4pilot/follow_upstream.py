#!/usr/bin/env python3
"""Follow StarPilot's stable branch without touching anything a car installs.

  check    say whether StarPilot stable has commits that rav4pilot does not
  merge    merge them on a new branch, upstream-sync/<starpilot>-<rav4pilot>
  finish   commit the rebuilt device binaries on that branch and refresh prebuilt.json
  report   print the machine-readable summary of a merged branch
  verify   check a rebuilt commit from another job before pushing it; runs nothing from it
  publish  move rav4pilot and the install branch forward; needs the approved commit

Nothing here forces a push. Only `publish` writes to a branch that a car can install.
"""
import argparse
import json
import os
from pathlib import Path
import re
import struct
import subprocess
import sys

UPSTREAM_URL = 'https://github.com/StarPilotHQ/StarPilot'
UPSTREAM = 'refs/remotes/starpilot/stable'
SOURCE = 'refs/remotes/origin/rav4pilot'
INSTALL_URL = 'https://github.com/blaineam/openpilot'
INSTALL_BRANCH = 'rav4pilot'

# Compiled outputs that contain RAV4Pilot's own source. Both sides rebuild them, so they always
# conflict; the merge takes StarPilot's copy and the build job replaces it. A branch whose
# copies were not replaced fails `finish`, because StarPilot's firmware would reject our steering.
REBUILT = re.compile(r'^(openpilot/common/lib(common\.a|params_c\.so)|panda/board/obj/(gitversion\.h|[^/]+\.bin\.signed)|prebuilt\.json)$')
FIRMWARE = re.compile(r'^panda/board/obj/[^/]+\.bin\.signed$')

# Changes here can alter how the car steers, brakes or accelerates, or what the panda allows.
NEEDS_LOOK = (
  ('Toyota code', r'^opendbc_repo/opendbc/(car/toyota/|safety/modes/toyota|safety/tests/test_toyota)|^openpilot/starpilot/car/toyota/|^opendbc_repo/opendbc/dbc/.*toyota'),
  ('panda and safety code', r'^panda/|^opendbc_repo/opendbc/safety/|^openpilot/selfdrive/pandad/'),
  ('steering', r'^openpilot/starpilot/lateral/|^openpilot/selfdrive/controls/lib/(lat|drive_helpers|desire|highway)|^opendbc_repo/opendbc/car/(lateral|vehicle_model)|^openpilot/starpilot/aol/|^openpilot/selfdrive/locationd/'),
  ('braking and acceleration', r'^openpilot/starpilot/(longitudinal|conditional_mode|speed_limits)/|^openpilot/selfdrive/controls/(lib/long|radard|plannerd)'),
  ('shared driving loop', r'^openpilot/selfdrive/(controls/controlsd|car/|modeld/)|^opendbc_repo/opendbc/(can/|car/[^/]+\.py$)|^openpilot/common/(pid|params_keys)'),
)
TESTS = re.compile(r'/tests?/|/test_[^/]*$|\.md$')


def git(*args, check=True, cwd=None, stdin=None):
  run = subprocess.run(['git', *args], cwd=cwd, input=stdin, capture_output=True, text=True)
  if check and run.returncode:
    sys.exit(f"git {' '.join(args)}\n{run.stderr.strip()}")
  return run.stdout.strip() if check else run


def lines(*args, **kw):
  return [line for line in git(*args, **kw).split('\n') if line]


def fetch():
  if 'starpilot' not in lines('remote'):
    git('remote', 'add', 'starpilot', UPSTREAM_URL)
  git('fetch', '--no-tags', 'starpilot', '+refs/heads/stable:' + UPSTREAM)
  git('fetch', '--no-tags', 'origin', '+refs/heads/rav4pilot:' + SOURCE, '+refs/heads/upstream-sync/*:refs/remotes/origin/upstream-sync/*')


def state():
  up, ours = git('rev-parse', UPSTREAM), git('rev-parse', SOURCE)
  return up, ours, int(git('rev-list', '--count', f'{ours}..{up}')), f'upstream-sync/{up[:9]}-{ours[:9]}'


def outputs(**values):
  text = ''.join(f'{key}={value}\n' for key, value in values.items())
  print(text, end='')
  if os.getenv('GITHUB_OUTPUT'):
    with open(os.environ['GITHUB_OUTPUT'], 'a') as f:
      f.write(text)


def own_lines(base, tip):
  """Added and removed source lines between two commits, per file, without positions or binaries."""
  changed, name = {}, None
  for line in git('diff', '--no-color', '--no-ext-diff', '--no-renames', base, tip).split('\n'):
    if line.startswith('diff --git '):
      name = line.split(' b/', 1)[1]
    elif name and not REBUILT.match(name) and line[:1] in '+-' and line[:4] not in ('+++ ', '--- '):
      changed.setdefault(name, []).append(line)
  return changed


def check(_):
  fetch()
  up, ours, behind, branch = state()
  exists = git('rev-parse', '--verify', '-q', f'refs/remotes/origin/{branch}', check=False).returncode == 0
  outputs(new=str(bool(behind) and not exists).lower(), behind=behind, upstream=up, branch=branch, prepared=str(exists).lower())


def merge(_):
  fetch()
  up, ours, behind, branch = state()
  if not behind:
    outputs(result='current')
    return
  git('switch', '-C', branch, ours)
  run = git('merge', '--no-ff', '--no-commit', up, check=False)
  conflicts = lines('diff', '--name-only', '--diff-filter=U')
  real = [path for path in conflicts if not REBUILT.match(path)]
  if real:
    git('merge', '--abort')
    git('switch', '--detach', ours)
    git('branch', '-D', branch)
    outputs(result='conflict', conflicts=' '.join(real))
    return
  if run.returncode and not conflicts:
    sys.exit(run.stderr or run.stdout)
  for path in conflicts:
    git('checkout', '--theirs', '--', path)
    git('add', '-f', '--', path)
  version = re.search(r'DISPLAY_VERSION = "([^"]+)"', Path('openpilot/starpilot/ui/brand.py').read_text())
  version = version[1] if version else up[:9]
  git('commit', '-q', '-m', f'Merge StarPilot {version} into RAV4Pilot\n\n{behind} commits from {UPSTREAM_URL} stable at {up}.\n'
      'The compiled files are StarPilot\'s here and must be rebuilt before anything installs this.')
  before, after = own_lines(git('merge-base', ours, up), ours), own_lines(up, 'HEAD')
  lost = sorted(name for name in before if before[name] != after.get(name))
  outputs(result='merged', branch=branch, version=version, own_changes_intact=str(not lost).lower(), own_changes_differ=' '.join(lost))


def finish(_):
  changed = lines('diff', '--name-only', 'HEAD')
  other = [path for path in changed if not REBUILT.match(path)]
  if other:
    print('Leaving other build output out:', *other, sep='\n  ')
    git('checkout', '--', *other)
  firmware = [path for path in lines('ls-files', 'panda/board/obj') if FIRMWARE.match(path)]
  stale = [path for path in firmware if path not in changed]
  if stale or 'openpilot/common/libparams_c.so' not in changed:
    sys.exit('Not rebuilt: ' + ' '.join(stale or ['openpilot/common/libparams_c.so']))
  check_binaries(firmware, lambda path: Path(path).read_bytes())
  git('add', '-u')
  subprocess.run([sys.executable, 'openpilot/common/prebuilt_manifest.py', '.'], check=True)
  git('add', 'prebuilt.json')
  git('commit', '-q', '-m', 'Rebuild panda firmware and params library for the merged source')
  subprocess.run([sys.executable, 'tools/ci/check_prebuilt_receipt.py', '--revision', 'HEAD'], check=True)


def check_binaries(firmware, read):
  wheelbase = struct.pack('<f', 2.68986)  # RAV4 steering limits from toyota.h; StarPilot's own firmware has none
  missing = [path for path in firmware if wheelbase not in read(path)]
  if not firmware or missing:
    sys.exit('RAV4 steering limits are not in: ' + ' '.join(missing or ['any firmware']))
  if b'ToyotaLkaSteering' not in read('openpilot/common/libparams_c.so'):
    sys.exit('The LKA Steering setting is not in libparams_c.so')


def verify(args):
  """The build job runs upstream code, so what it hands back is only data: one commit on top of
  the branch checked out here, replacing nothing but the rebuilt files."""
  tip, new = git('rev-parse', 'HEAD'), git('rev-parse', '--verify', args.commit + '^{commit}')
  if git('rev-list', '--parents', '-n1', new).split()[1:] != [tip]:
    sys.exit('The rebuilt commit is not directly on top of this branch')
  for change in lines('diff', '--raw', '--no-renames', '--no-abbrev', tip, new):
    meta, path = change.split('\t', 1)
    if not REBUILT.match(path) or meta.split()[1] not in ('100644', '100755'):
      sys.exit('The rebuilt commit changes more than the compiled files: ' + path)
  firmware = [path for path in lines('ls-tree', '-r', '--name-only', new, '--', 'panda/board/obj') if FIRMWARE.match(path)]
  check_binaries(firmware, lambda path: subprocess.run(['git', 'cat-file', 'blob', f'{new}:{path}'], capture_output=True, check=True).stdout)


def report(_):
  up = git('rev-parse', UPSTREAM)
  files = lines('diff', '--name-only', SOURCE, 'HEAD')
  look = {name: hits for name, rule in NEEDS_LOOK
          if (hits := [path for path in files if re.search(rule, path) and not TESTS.search(path) and not REBUILT.match(path)])}
  print(json.dumps({'upstream': up, 'rav4pilot': git('rev-parse', SOURCE), 'commit': git('rev-parse', 'HEAD'),
                    'files_changed': len(files), 'needs_look': look,
                    'commits': lines('log', '--no-merges', '--format=%h %s', f'{SOURCE}..{UPSTREAM}')}, indent=2))


def publish(args):
  fetch()
  approved = git('rev-parse', args.approved + '^{commit}')
  if approved not in lines('for-each-ref', '--format=%(objectname)', 'refs/remotes/origin/upstream-sync/', SOURCE):
    sys.exit('That commit is not the tip of rav4pilot or of a pushed upstream-sync branch')
  if git('merge-base', '--is-ancestor', SOURCE, approved, check=False).returncode:
    sys.exit('rav4pilot has moved since this update was prepared; let the next check prepare it again')
  git('fetch', '--no-tags', '--depth=1', '--filter=blob:none', INSTALL_URL, INSTALL_BRANCH)
  previous = git('rev-parse', 'FETCH_HEAD')
  subprocess.run([sys.executable, 'tools/ci/check_prebuilt_receipt.py', '--revision', approved], check=True)
  release = git('commit-tree', approved + '^{tree}', '-p', previous, stdin=(
    f'RAV4Pilot release\n\n{args.message}\nSource: https://github.com/blaineam/RAV4Pilot/commit/{approved}\n'))
  if not args.push:
    print(f'Dry run. Would move rav4pilot to {approved} and {INSTALL_URL} {INSTALL_BRANCH} from {previous} to {release}')
    return
  git('push', 'origin', f'{approved}:refs/heads/rav4pilot')
  git('push', INSTALL_URL, f'{release}:refs/heads/{INSTALL_BRANCH}')
  print(f'Published {release}')


if __name__ == '__main__':
  parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
  commands = parser.add_subparsers(required=True)
  for command in (check, merge, finish, report):
    commands.add_parser(command.__name__).set_defaults(run=command)
  rebuilt = commands.add_parser('verify')
  rebuilt.add_argument('commit')
  rebuilt.set_defaults(run=verify)
  release = commands.add_parser('publish')
  release.add_argument('--approved', required=True, help='full commit that the owner said yes to')
  release.add_argument('--message', required=True, help='one line on what this update brings')
  release.add_argument('--push', action='store_true', help='without it, only say what would move')
  release.set_defaults(run=publish)
  arguments = parser.parse_args()
  arguments.run(arguments)
