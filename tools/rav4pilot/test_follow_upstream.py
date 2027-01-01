"""python3 -m unittest discover -s tools/rav4pilot"""
import argparse
import os
from pathlib import Path
import struct
import subprocess
import tempfile
import unittest

import follow_upstream

GOOD = struct.pack('<f', 2.68986) + b'ToyotaLkaSteering'
FIRMWARE = 'panda/board/obj/panda.bin.signed'
PARAMS = 'openpilot/common/libparams_c.so'


def git(*args):
  return subprocess.run(['git', *args], capture_output=True, text=True, check=True).stdout.strip()


def write(files):
  for name, data in files.items():
    Path(name).parent.mkdir(parents=True, exist_ok=True)
    Path(name).write_bytes(data)
  git('add', '-f', *files)
  git('commit', '-q', '-m', 'change')
  return git('rev-parse', 'HEAD')


class VerifyTest(unittest.TestCase):
  def setUp(self):
    self.addCleanup(os.chdir, os.getcwd())
    repo = tempfile.TemporaryDirectory()
    self.addCleanup(repo.cleanup)
    os.chdir(repo.name)
    git('init', '-q')
    git('config', 'user.name', 't')
    git('config', 'user.email', 't@example.com')
    self.tip = write({FIRMWARE: b'old', PARAMS: b'old', 'code.py': b'1'})

  def verify(self, *commits):
    new = [write(files) for files in commits][-1]
    git('checkout', '-q', '--detach', self.tip)
    follow_upstream.verify(argparse.Namespace(commit=new))

  def test_rebuilt_files_pass(self):
    self.verify({FIRMWARE: GOOD, PARAMS: GOOD})

  def test_source_changes_are_refused(self):
    with self.assertRaises(SystemExit):
      self.verify({FIRMWARE: GOOD, PARAMS: GOOD, 'code.py': b'2'})

  def test_extra_commits_are_refused(self):
    with self.assertRaises(SystemExit):
      self.verify({FIRMWARE: GOOD, PARAMS: GOOD}, {FIRMWARE: GOOD + b'2'})

  def test_firmware_without_the_limits_is_refused(self):
    with self.assertRaises(SystemExit):
      self.verify({FIRMWARE: b'other', PARAMS: GOOD})


if __name__ == '__main__':
  unittest.main()
