#!/usr/bin/env python3
"""Follow sunnypilot's comma four release without touching anything a car installs.

RAV4Pilot's sunnypilot version is a short list of commits on top of sunnypilot's release, on the branch `sunnypilot`.

  check    say whether sunnypilot has a release that `sunnypilot` is not based on
  sync     put RAV4Pilot's commits on the new release, on sunnypilot-sync/<release>-<sunnypilot>
  report   print the machine-readable summary of the branch checked out here
  propose  make the one commit that a car would install, on sunnypilot-release/<commit> in this repository
  publish  move `sunnypilot` and the install branch forward; needs the approved commit, which is the one that propose made

Nothing here forces a push. Only `publish` writes to a branch that a car can install.
"""
import argparse
import json
import re
import sys

from follow_upstream import INSTALL_URL, git, lines, outputs

UPSTREAM_URL = 'https://github.com/sunnypilot/sunnypilot'
UPSTREAM = 'refs/remotes/sunnypilot-release/release-mici'
SOURCE = 'refs/remotes/origin/sunnypilot'
INSTALL_BRANCH = 'rav4pilot-sunnypilot'
RELEASE = re.compile(r'^sunnypilot v(\S+)')  # subject of sunnypilot's release commits

# sunnypilot builds these, and RAV4Pilot must not change them: the panda's safety code and firmware, which hold
# sunnypilot's own steering, braking and acceleration limits, every compiled file, and driver monitoring.
TESTS = re.compile(r'/tests?/|/test_[^/]*$|\.md$')
UNTOUCHED = re.compile(r'^(panda|openpilot/selfdrive/(pandad|monitoring))/|^opendbc_repo/opendbc/safety/|\.(so|a|o|signed|pkl|onnx)$')

NEEDS_LOOK = (
  ('Toyota code', r'^opendbc_repo/opendbc/(car/toyota/|safety/modes/toyota|sunnypilot/car/toyota/)|^opendbc_repo/opendbc/dbc/.*toyota'),
  ('panda and safety code', r'^panda/|^opendbc_repo/opendbc/safety/|^openpilot/selfdrive/pandad/'),
  ('steering', r'^openpilot/(sunnypilot/)?selfdrive/controls/lib/(lat|drive_helpers|desire)|^opendbc_repo/opendbc/car/(lateral|vehicle_model)|/mads/'),
  ('braking and acceleration', r'^openpilot/(sunnypilot/)?selfdrive/controls/(lib/(long|speed_limit|smart_cruise|dec)|radard|plannerd)'),
  ('shared driving loop', r'^openpilot/(sunnypilot/)?(selfdrive/(controls/controlsd|car/|modeld)|modeld)|^opendbc_repo/opendbc/(can/|car/[^/]+\.py$)'),
)


def fetch():
  if 'sunnypilot-release' not in lines('remote'):
    git('remote', 'add', 'sunnypilot-release', UPSTREAM_URL)
  git('fetch', '--no-tags', 'sunnypilot-release', '+refs/heads/release-mici:' + UPSTREAM)
  git('fetch', '--no-tags', 'origin', '+refs/heads/sunnypilot:' + SOURCE,
      '+refs/heads/sunnypilot-sync/*:refs/remotes/origin/sunnypilot-sync/*')


def version(commit):
  found = RELEASE.match(git('log', '-1', '--format=%s', commit))
  return found[1] if found else commit[:9]


def series(tip):
  """sunnypilot's release that `tip` stands on, and RAV4Pilot's own commits on it, oldest first."""
  commit, own = git('rev-parse', tip + '^{commit}'), []
  while True:
    parents = git('log', '-1', '--format=%P', commit).split()
    if not parents or RELEASE.match(git('log', '-1', '--format=%s', commit)):
      return commit, own[::-1]
    if len(parents) > 1:  # a published update: its second parent is the new release with the commits on it
      commit = parents[1]
    else:
      own.append(commit)
      commit = parents[0]


def state():
  up, ours = git('rev-parse', UPSTREAM), git('rev-parse', SOURCE)
  base, own = series(ours)
  return up, ours, base, own, f'sunnypilot-sync/{up[:9]}-{ours[:9]}'


def touched(base, tip):
  return [path for path in lines('diff', '--name-only', '--no-renames', base, tip) if UNTOUCHED.search(path) and not TESTS.search(path)]


def check(_):
  fetch()
  up, ours, base, _, branch = state()
  new = git('rev-parse', up + '^{tree}') != git('rev-parse', base + '^{tree}')
  prepared = git('rev-parse', '--verify', '-q', f'refs/remotes/origin/{branch}', check=False).returncode == 0
  outputs(new=str(new and not prepared).lower(), upstream=up, version=version(up), based_on=version(base), branch=branch, prepared=str(prepared).lower())


def sync(_):
  fetch()
  up, ours, base, own, branch = state()
  if up == base:
    outputs(result='current')
    return
  git('switch', '-C', branch, up)
  for commit in own:
    run = git('cherry-pick', commit, check=False)
    if run.returncode == 0:
      continue
    conflicts = lines('diff', '--name-only', '--diff-filter=U')
    if not conflicts and not lines('status', '--porcelain', '--untracked-files=no'):
      git('cherry-pick', '--skip')  # sunnypilot's release has this change now
      print('Already in sunnypilot:', git('log', '-1', '--format=%h %s', commit))
      continue
    git('cherry-pick', '--abort')
    git('switch', '--detach', ours)
    git('branch', '-D', branch)
    if not conflicts:
      sys.exit(run.stderr)
    outputs(result='conflict', conflicts=' '.join(conflicts), conflicting_commit=git('log', '-1', '--format=%h', commit))
    return
  if bad := touched(up, 'HEAD'):
    sys.exit('RAV4Pilot would change files that must stay sunnypilot\'s: ' + ' '.join(bad))
  outputs(result='synced', branch=branch, version=version(up))


def report(_):
  up, ours, base, _, _ = state()
  files = lines('diff', '--name-only', '--no-renames', base, up)
  look = {name: hits for name, rule in NEEDS_LOOK if (hits := [path for path in files if re.search(rule, path) and not TESTS.search(path)])}
  _, own = series('HEAD')
  print(json.dumps({'upstream': up, 'upstream_version': version(up), 'based_on': version(base), 'sunnypilot': ours,
                    'commit': git('rev-parse', 'HEAD'), 'files_changed': len(files), 'needs_look': look,
                    'own_commits': [git('log', '-1', '--format=%h %s', commit) for commit in own]}, indent=2))


def installed():
  """The install branch's tip, fetched, or nothing if the branch doesn't exist yet."""
  if not git('ls-remote', '--heads', INSTALL_URL, INSTALL_BRANCH):
    return None
  git('fetch', '--no-tags', '--depth=1', '--filter=blob:none', INSTALL_URL, INSTALL_BRANCH)
  return git('rev-parse', 'FETCH_HEAD')


def propose(args):
  fetch()
  commit, ours = git('rev-parse', args.commit + '^{commit}'), git('rev-parse', SOURCE)
  if commit != ours and not git('for-each-ref', '--points-at', commit, f'refs/remotes/origin/sunnypilot-sync/*-{ours[:9]}'):
    sys.exit('That commit is not the tip of sunnypilot or of a pushed sunnypilot-sync branch based on it')
  base = series(commit)[0]
  if bad := touched(base, commit):
    sys.exit('That commit changes files that must stay sunnypilot\'s: ' + ' '.join(bad))
  previous = installed()
  release = git('commit-tree', commit + '^{tree}', *(['-p', previous] if previous else []), stdin=(
    f'RAV4Pilot on sunnypilot {version(base)}\n\n{args.message}\nSource: https://github.com/blaineam/RAV4Pilot/commit/{commit}\n'))
  git('push', 'origin', f'{release}:refs/heads/sunnypilot-release/{release[:9]}')
  outputs(release=release)


def publish(args):
  fetch()
  git('fetch', '--no-tags', 'origin', '+refs/heads/sunnypilot-release/*:refs/remotes/origin/sunnypilot-release/*')
  approved, ours, previous = git('rev-parse', args.approved + '^{commit}'), git('rev-parse', SOURCE), installed()
  if approved != args.approved or not git('for-each-ref', '--points-at', approved, 'refs/remotes/origin/sunnypilot-release/'):
    sys.exit('Give the full commit that propose made')
  if (git('log', '-1', '--format=%P', approved) or None) != previous:
    sys.exit('The install branch has moved since this was proposed; propose it again')
  source = re.search(r'^Source: \S+/commit/([0-9a-f]{40})$', git('log', '-1', '--format=%b', approved), re.MULTILINE)
  source = git('rev-parse', source[1] + '^{commit}') if source else sys.exit('That commit names no source')
  if git('rev-parse', source + '^{tree}') != git('rev-parse', approved + '^{tree}'):
    sys.exit('That commit\'s files are not its source\'s')
  if source != ours:
    if not git('for-each-ref', '--points-at', source, f'refs/remotes/origin/sunnypilot-sync/*-{ours[:9]}'):
      sys.exit('sunnypilot has moved since this update was prepared; let the next check prepare it again')
    source = git('commit-tree', source + '^{tree}', '-p', ours, '-p', source, stdin=f'Move RAV4Pilot to sunnypilot {version(series(source)[0])}\n')
  if not args.push:
    print(f'Dry run. Would move sunnypilot to {source} and {INSTALL_URL} {INSTALL_BRANCH} from {previous} to {approved}')
    return
  if source != ours:
    git('push', 'origin', f'{source}:refs/heads/sunnypilot')
  git('push', INSTALL_URL, f'{approved}:refs/heads/{INSTALL_BRANCH}')
  print(f'Published {approved}')


if __name__ == '__main__':
  parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
  commands = parser.add_subparsers(required=True)
  for command in (check, sync, report):
    commands.add_parser(command.__name__).set_defaults(run=command)
  proposal = commands.add_parser('propose')
  proposal.add_argument('commit', help='tip of sunnypilot or of a sunnypilot-sync branch')
  proposal.add_argument('--message', required=True, help='one line on what this update brings')
  proposal.set_defaults(run=propose)
  release = commands.add_parser('publish')
  release.add_argument('--approved', required=True, help='full commit that the owner said yes to')
  release.add_argument('--push', action='store_true', help='without it, only say what would move')
  release.set_defaults(run=publish)
  arguments = parser.parse_args()
  arguments.run(arguments)
