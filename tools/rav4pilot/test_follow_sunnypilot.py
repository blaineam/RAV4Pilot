"""python3 -m unittest discover -s tools/rav4pilot"""
import argparse
import contextlib
import io
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest import mock

import follow_sunnypilot

CAR = 'opendbc_repo/opendbc/car/toyota/carcontroller.py'


def git(*args):
  return subprocess.run(['git', *args], capture_output=True, text=True, check=True).stdout.strip()


def commit(files, message, orphan=None):
  if orphan:
    git('switch', '-q', '--orphan', orphan)
  for name, data in files.items():
    Path(name).parent.mkdir(parents=True, exist_ok=True)
    Path(name).write_text(data)
  git('add', '-f', *files)
  git('commit', '-q', '-m', message)
  return git('rev-parse', 'HEAD')


class FollowTest(unittest.TestCase):
  def setUp(self):
    self.addCleanup(os.chdir, os.getcwd())
    root = tempfile.TemporaryDirectory()
    self.addCleanup(root.cleanup)
    root = Path(root.name)
    for name in ('upstream', 'origin', 'install'):
      git('init', '-q', '--bare', str(root / name))
    git('init', '-q', str(root / 'work'))
    os.chdir(root / 'work')
    for key, value in {'user.name': 't', 'user.email': 't@example.com'}.items():
      git('config', key, value)
    git('remote', 'add', 'origin', str(root / 'origin'))
    for name, value in {'UPSTREAM_URL': str(root / 'upstream'), 'INSTALL_URL': str(root / 'install')}.items():
      patch = mock.patch.object(follow_sunnypilot, name, value)
      patch.start()
      self.addCleanup(patch.stop)
    patch = mock.patch.dict(os.environ)
    patch.start()
    self.addCleanup(patch.stop)
    os.environ.pop('GITHUB_OUTPUT', None)

    self.old = self.release({CAR: 'a\nb\nc\nd\ne\nf\ng\n', 'panda/fw.signed': '1'}, '1')
    commit({'radar.py': 'radar'}, 'Read the radar')
    self.ours = commit({CAR: 'a\nb\nc\nd\ne\nf\nours\n'}, 'Yield to the driver')
    git('push', '-q', 'origin', 'HEAD:refs/heads/sunnypilot')

  def release(self, files, number):
    tip = commit(files, f'sunnypilot v{number}', orphan=f'release-{number}')
    git('push', '-q', '-f', follow_sunnypilot.UPSTREAM_URL, 'HEAD:refs/heads/release-mici')
    return tip

  def run_command(self, command, **kwargs):
    with contextlib.redirect_stdout(io.StringIO()) as out:
      command(argparse.Namespace(**kwargs))
    return dict(line.split('=', 1) for line in out.getvalue().splitlines() if '=' in line)

  def prepare(self, files, number='2'):
    self.release(files, number)
    result = self.run_command(follow_sunnypilot.sync)
    if result['result'] == 'synced':
      git('push', '-q', 'origin', f"HEAD:refs/heads/{result['branch']}")
    return result

  def head(self, url, branch):
    return git('ls-remote', url, 'refs/heads/' + branch).split('\t')[0]

  def test_nothing_to_do_on_the_same_release(self):
    self.assertEqual(self.run_command(follow_sunnypilot.check)['new'], 'false')
    self.assertEqual(self.run_command(follow_sunnypilot.sync)['result'], 'current')

  def test_commits_move_to_a_new_release(self):
    result = self.prepare({CAR: 'new\nb\nc\nd\ne\nf\ng\n', 'panda/fw.signed': '2'})
    self.assertEqual((result['result'], result['version']), ('synced', '2'))
    self.assertEqual(Path(CAR).read_text(), 'new\nb\nc\nd\ne\nf\nours\n')
    self.assertEqual(Path('panda/fw.signed').read_text(), '2')
    self.assertEqual(len(follow_sunnypilot.series('HEAD')[1]), 2)
    self.assertEqual(self.run_command(follow_sunnypilot.check)['prepared'], 'true')

  def test_a_change_sunnypilot_took_over_is_dropped(self):
    self.prepare({CAR: 'a\nb\nc\nd\ne\nf\ng\n', 'radar.py': 'radar'})
    self.assertEqual(len(follow_sunnypilot.series('HEAD')[1]), 1)

  def test_conflict_names_the_file_and_changes_nothing(self):
    result = self.prepare({CAR: 'a\nb\nc\nd\ne\nf\ntheirs\n'})
    self.assertEqual((result['result'], result['conflicts']), ('conflict', CAR))
    self.assertEqual(git('rev-parse', 'HEAD'), self.ours)

  def test_changes_to_the_panda_are_refused(self):
    git('switch', '-q', '--detach', self.ours)
    commit({'panda/fw.signed': 'mine'}, 'Own firmware')
    git('push', '-q', 'origin', 'HEAD:refs/heads/sunnypilot')
    with self.assertRaises(SystemExit):
      self.prepare({CAR: 'a\nb\nc\nd\ne\nf\ng\n', 'panda/fw.signed': '1', 'other': '2'})
    with self.assertRaises(SystemExit):
      self.run_command(follow_sunnypilot.propose, commit=git('rev-parse', 'origin/sunnypilot'), message='m')

  def test_publish_keeps_both_histories(self):
    install = follow_sunnypilot.INSTALL_URL, follow_sunnypilot.INSTALL_BRANCH
    first = self.run_command(follow_sunnypilot.propose, commit=self.ours, message='first')['release']
    self.run_command(follow_sunnypilot.publish, approved=first, push=False)
    self.assertFalse(self.head(*install))
    self.run_command(follow_sunnypilot.publish, approved=first, push=True)
    self.assertEqual(self.head(*install), first)
    self.assertEqual(self.head('origin', 'sunnypilot'), self.ours)

    self.prepare({CAR: 'new\nb\nc\nd\ne\nf\ng\n'})
    source = git('rev-parse', 'HEAD')
    second = self.run_command(follow_sunnypilot.propose, commit=source, message='second')['release']
    self.run_command(follow_sunnypilot.publish, approved=second, push=True)
    self.assertEqual(self.head(*install), second)
    self.assertEqual(git('log', '-1', '--format=%P', second), first)
    self.assertEqual(git('rev-parse', second + '^{tree}'), git('rev-parse', source + '^{tree}'))
    self.assertEqual(git('log', '-1', '--format=%P', self.head('origin', 'sunnypilot')), f'{self.ours} {source}')
    self.assertEqual(self.run_command(follow_sunnypilot.check)['new'], 'false')

    # the next release starts from the published one
    self.prepare({CAR: 'newer\nb\nc\nd\ne\nf\ng\n'}, '3')
    self.assertEqual(Path(CAR).read_text(), 'newer\nb\nc\nd\ne\nf\nours\n')

  def test_only_a_proposed_commit_can_be_published(self):
    with self.assertRaises(SystemExit):
      self.run_command(follow_sunnypilot.propose, commit=self.old, message='m')
    for commit in (self.old, self.ours):
      with self.assertRaises(SystemExit):
        self.run_command(follow_sunnypilot.publish, approved=commit, push=True)

  def test_an_outdated_proposal_is_refused(self):
    old = self.run_command(follow_sunnypilot.propose, commit=self.ours, message='old')['release']
    new = self.run_command(follow_sunnypilot.propose, commit=self.ours, message='new')['release']
    self.run_command(follow_sunnypilot.publish, approved=new, push=True)
    with self.assertRaises(SystemExit):
      self.run_command(follow_sunnypilot.publish, approved=old, push=True)


if __name__ == '__main__':
  unittest.main()
