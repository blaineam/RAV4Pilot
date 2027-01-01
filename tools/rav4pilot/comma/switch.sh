#!/usr/bin/env bash
# Moves a comma between RAV4Pilot on StarPilot and RAV4Pilot on sunnypilot, over SSH.
#
#   scp switch.sh comma@<comma>:/data/switch.sh
#   ssh comma@<comma> bash /data/switch.sh status
#   ssh comma@<comma> bash /data/switch.sh prepare <commit>   downloads that exact commit and its OS; what runs now stays as it is
#   ssh comma@<comma> bash /data/switch.sh install <commit>   keeps the old install, its settings and its OS, switches and reboots
#   ssh comma@<comma> bash /data/switch.sh back               puts the old install, settings and OS back and reboots
#
# status watches the comma for 15 seconds and fails when something keeps crashing.
# Every command but status refuses to run unless the car is off. Nothing is deleted: what is replaced moves to $KEEP.
set -euo pipefail

DATA="${SWITCH_DATA:-/data}"
OS_VERSION_FILE="${SWITCH_VERSION_FILE:-/VERSION}"
URL="${SWITCH_URL:-https://github.com/blaineam/openpilot}"
BRANCH=rav4pilot-sunnypilot
LIVE="$DATA/openpilot"
NEXT="$DATA/rav4pilot-next"
KEEP="$DATA/rav4pilot-switch"
ASIDE="$KEEP/starpilot-format"
MANAGER="${SWITCH_MANAGER:-(^|[ /])manager\.py$}"
MANIFEST=openpilot/common/hardware/comma/agnos.json
AGNOS=openpilot/common/hardware/comma/agnos.py
[ -d /usr/local/venv/bin ] && export PATH="/usr/local/venv/bin:$PATH"

say() { echo "switch: $*"; }
die() { echo "switch: STOPPED: $*" >&2; exit 1; }
param() { cat "$DATA/params/d/$1" 2>/dev/null || true; }
head_of() { git -C "$1" rev-parse HEAD; }
wanted_os() {
  local version; version=$(unset AGNOS_VERSION; set +eu; cd "$1" && source ./launch_env.sh >/dev/null && echo "$AGNOS_VERSION")
  [ -n "$version" ] || die "can't tell which OS $1 wants"
  echo "$version"
}
slot() { abctl --boot_slot | tr -d '[:space:]'; }

parked() {
  [ "$(param IsOffroad)" = 1 ] || die "the comma says the car is on, or openpilot isn't running. Turn the car off, wait a minute, try again."
  [ "$(param IsEngaged)" != 1 ] || die "openpilot says it is engaged."
}

commit_arg() {
  [[ "${1:-}" =~ ^[0-9a-f]{40}$ ]] || die "give the full 40-character commit that was approved."
}

check_next() {
  [ -d "$NEXT/.git" ] || die "nothing is prepared; run: prepare $1"
  [ "$(head_of "$NEXT")" = "$1" ] || die "what is prepared is $(head_of "$NEXT"), not $1"
  [ -z "$(git -C "$NEXT" status --porcelain)" ] || die "the prepared files don't match the commit"
  [ -f "$NEXT/prebuilt" ] || die "the prepared version isn't a built release"
}

save_settings() {  # $1: folder. The settings live behind a link, so copy what is in it.
  mkdir -p "$1"; chmod 700 "$1"
  cp -a "$DATA/params/d/." "$1/"
}

wrapped_settings() {  # StarPilot wraps what it learned about the car in its own format. sunnypilot crashes on it.
  local file
  for file in "$DATA"/params/d/*; do
    [ -f "$file" ] && [ "$(head -c 7 "$file" | tr -d '\0')" = SPCACHE ] && echo "$file"
  done
  return 0
}

stop_openpilot() {  # it would otherwise write settings until the reboot, in its own format
  local pids; pids=$(pgrep -f "$MANAGER" || true)
  trap '[ $? = 0 ] || echo "switch: it stopped partway, with openpilot stopped. Run status, then reboot the comma." >&2' EXIT
  [ -n "$pids" ] || return 0
  say "stopping openpilot"
  kill -TERM $pids 2>/dev/null || true
  for _ in $(seq "${SWITCH_STOP:-40}"); do
    pgrep -f "$MANAGER" >/dev/null || return 0
    sleep 1
  done
  return 1
}

watch_processes() {  # fails if openpilot's processes are missing, dead or keep restarting
  (cd "$LIVE" && PYTHONPATH="$LIVE" python3 - "${SWITCH_WATCH:-15}" "$MANAGER") <<'PY'
import os, re, sys, time
seconds, manager = float(sys.argv[1]), re.compile(sys.argv[2])
try:
  from openpilot.cereal import messaging
  sm = messaging.SubMaster(["managerState"])
except Exception:
  sm = None

def leaders():
  """The oldest process of each name: forks are younger, a restarted process has a new one."""
  found = {}
  for pid in filter(str.isdigit, os.listdir("/proc")):
    if int(pid) == os.getpid():
      continue
    try:
      with open(f"/proc/{pid}/cmdline", "rb") as f:
        args = f.read().rstrip(b"\0").split(b"\0")
      with open(f"/proc/{pid}/stat") as f:
        started = int(f.read().rsplit(")", 1)[1].split()[19])
    except (OSError, IndexError):
      continue
    name = args[0].decode(errors="replace").strip()
    if manager.search(b" ".join(args).decode(errors="replace")):
      name = "manager"
    elif not name.startswith(("./", "openpilot.")):
      continue
    found[name] = min(found.get(name, (started, pid)), (started, pid))
  return found

seen, dead, end = {}, {}, time.monotonic() + seconds
while time.monotonic() < end:
  for name, leader in leaders().items():
    seen.setdefault(name, set()).add(leader)
  if sm is not None:
    sm.update(0)
    if sm.updated["managerState"]:
      dead = {p.name: p.exitCode for p in sm["managerState"].processes if p.shouldBeRunning and not p.running}
  time.sleep(0.2)
problems = [f"{name} restarted {len(pids) - 1} times" for name, pids in seen.items() if len(pids) > 1]
problems += [f"{name} isn't running" for name in ("manager", "./pandad") if name not in seen]
problems += [f"{name} has crashed (exit {code})" for name, code in dead.items()]
if problems:
  sys.exit(f"switch: NOT HEALTHY in {seconds:.0f} seconds: " + ", ".join(problems))
print(f"switch: {len(seen)} processes ran for {seconds:.0f} seconds without a restart" + ("" if sm is not None else "; couldn't ask openpilot itself"))
PY
}

status() {
  local healthy=0 wrapped
  say "installed: $(git -C "$LIVE" rev-parse --abbrev-ref HEAD) $(head_of "$LIVE") from $(git -C "$LIVE" config remote.origin.url)"
  say "message:   $(git -C "$LIVE" log -1 --format=%s)"
  say "changed files: $(git -C "$LIVE" status --porcelain --untracked-files=no | wc -l)"
  say "OS: $(cat "$OS_VERSION_FILE") in slot $(slot), this version wants $(wanted_os "$LIVE")"
  say "car off: $(param IsOffroad), openpilot longitudinal (alpha): $(param AlphaLongitudinalEnabled), free space: $(df -h --output=avail "$DATA" | tail -1 | tr -d ' ')"
  [ -d "$NEXT/.git" ] && say "prepared:  $(head_of "$NEXT")"
  [ -d "$KEEP/previous/.git" ] && say "way back:  $(git -C "$KEEP/previous" rev-parse --abbrev-ref HEAD) $(head_of "$KEEP/previous")"
  (cd "$LIVE" && PYTHONPATH="$LIVE" python3 - "$DATA/params/d" 2>/dev/null) <<'PY' || say "no readable car record; it is written once the car has been on"
import sys
from pathlib import Path
from openpilot.cereal import messaging
from opendbc.car.structs import car
from opendbc.car.toyota.values import ToyotaFlags
d = Path(sys.argv[1])
CP = messaging.log_from_bytes((d / "CarParamsPersistent").read_bytes(), car.CarParams)
print(f"switch: last car: {CP.carFingerprint}, openpilot does gas and brakes: {CP.openpilotLongitudinalControl}, front radar read: {not CP.radarUnavailable}, "
      f"radar silenced: {bool(CP.flags & ToyotaFlags.DISABLE_RADAR)}, panda: {[(str(c.safetyModel), c.safetyParam) for c in CP.safetyConfigs]}")
for fw in CP.carFw:
  if str(fw.ecu) in ("eps", "fwdRadar", "fwdCamera"):
    print(f"switch:   {fw.ecu} {bytes(fw.fwVersion)[:24]}")
if (d / "CarParamsSPPersistent").is_file():
  from openpilot.cereal import custom
  CP_SP = messaging.log_from_bytes((d / "CarParamsSPPersistent").read_bytes(), custom.CarParamsSP)
  print(f"switch: radar filter heard: {bool(CP_SP.flags & 1)}")
PY
  wrapped=$(wrapped_settings | xargs -r -n1 basename | tr '\n' ' ')
  if [ -n "$wrapped" ] && [ "$(git -C "$LIVE" rev-parse --abbrev-ref HEAD)" = "$BRANCH" ]; then
    say "NOT HEALTHY: settings in StarPilot's format, which sunnypilot can't read: $wrapped"; healthy=1
  fi
  watch_processes || healthy=1
  return "$healthy"
}

prepare() {
  commit_arg "${1:-}"; parked
  local free; free=$(df --output=avail -k "$DATA" | tail -1)
  [ "$free" -gt 4000000 ] || die "only $((free / 1000000)) GB free; it needs 4."
  mkdir -p "$KEEP"
  rm -f "$KEEP/ready"
  if [ ! -d "$NEXT/.git" ] || [ "$(head_of "$NEXT" 2>/dev/null)" != "$1" ]; then
    [ ! -e "$NEXT" ] || mv "$NEXT" "$KEEP/unused-$(date +%s)"
    say "downloading $1"
    git clone --quiet --depth 1 --branch "$BRANCH" "$URL" "$NEXT"
  fi
  check_next "$1"
  git -C "$NEXT" fsck --no-dangling --connectivity-only >/dev/null || die "the download is damaged"
  git -C "$NEXT" remote set-branches --add origin "$BRANCH"
  say "the files match $1"
  parked
  local want; want=$(wanted_os "$NEXT")
  if [ "$(cat "$OS_VERSION_FILE")" != "$want" ]; then
    say "downloading OS $want to the slot that isn't in use"
    (cd "$NEXT" && PYTHONPATH="$NEXT" python3 "$AGNOS" "$MANIFEST")
  fi
  echo "$1" > "$KEEP/ready"
  say "ready. Nothing has changed on what the comma runs. Next: install $1"
}

replace() {  # $1: folder that goes in, $2: folder that the one in use goes to
  rm -f "$1/.overlay_init" "$LIVE/.overlay_init"  # the launcher would otherwise put a leftover update over it
  mv "$LIVE" "$2"
  mv "$1" "$LIVE" || { mv "$2" "$LIVE"; die "couldn't move the new version in; the old one is back"; }
}

reboot_now() {
  sync
  say "$1 is in place. Rebooting."
  sudo reboot
}

install() {
  commit_arg "${1:-}"; parked; check_next "$1"
  [ "$(cat "$KEEP/ready" 2>/dev/null)" = "$1" ] || die "preparing $1 didn't finish; run: prepare $1"
  [ "$(head_of "$LIVE")" != "$1" ] || die "$1 is installed already"
  [ ! -e "$KEEP/previous" ] || die "$KEEP/previous still holds an older install; this has run before. Use back, or move it away."
  local os want; os=$(cat "$OS_VERSION_FILE"); want=$(wanted_os "$NEXT")
  save_settings "$KEEP/previous-settings"
  slot > "$KEEP/previous-slot"
  echo "$os" > "$KEEP/previous-os"
  say "kept the settings, $(ls "$KEEP/previous-settings" | wc -l) of them"
  if [ "$os" != "$want" ]; then
    (cd "$NEXT" && PYTHONPATH="$NEXT" python3 "$AGNOS" --swap "$MANIFEST")
  fi
  stop_openpilot || die "openpilot doesn't stop"
  save_settings "$KEEP/previous-settings"  # once more, now that nothing writes them
  mkdir -p "$ASIDE"; chmod 700 "$ASIDE"
  local file
  while read -r file; do
    mv -f "$file" "$ASIDE/"
    say "set aside $(basename "$file"): only StarPilot can read it"
  done < <(wrapped_settings)
  replace "$NEXT" "$KEEP/previous"
  reboot_now "$1"
}

back() {
  [ -d "$KEEP/previous/.git" ] || die "there is no older install in $KEEP"
  # If openpilot isn't running at all, its flag is missing, and going back is the way out.
  [ "$(param IsOffroad)" = 0 ] && die "the comma says the car is on. Turn it off first."
  local old_os want mount; old_os=$(cat "$KEEP/previous-os"); want=$(wanted_os "$KEEP/previous")
  if [ "$(cat "$OS_VERSION_FILE")" != "$old_os" ]; then
    # The old OS is still in the other slot, unless an update has replaced it since.
    mount=$(mktemp -d); local found=none
    local device; device="/dev/disk/by-partlabel/system$(cat "$KEEP/previous-slot")"
    if sudo mount -o ro,noload "$device" "$mount" 2>/dev/null || sudo mount -o ro "$device" "$mount" 2>/dev/null; then
      found=$(cat "$mount/VERSION" 2>/dev/null || echo none)
      sudo umount "$mount"
    fi
    if [ "$found" = "$old_os" ] && [ "$(slot)" != "$(cat "$KEEP/previous-slot")" ]; then
      say "going back to OS $old_os in slot $(cat "$KEEP/previous-slot")"
      abctl --set_active "$([ "$(cat "$KEEP/previous-slot")" = _a ] && echo 0 || echo 1)"
    else
      say "OS $want isn't on the comma any more; it has to be downloaded"
      (cd "$KEEP/previous" && PYTHONPATH="$KEEP/previous" python3 "$AGNOS" --swap "$MANIFEST")
    fi
  fi
  stop_openpilot || say "openpilot doesn't stop; going on without waiting for it"
  local stamp; stamp=$(date +%s)
  save_settings "$KEEP/sunnypilot-settings-$stamp"
  replace "$KEEP/previous" "$KEEP/sunnypilot-$stamp"
  find "$DATA/params/d/" -mindepth 1 -maxdepth 1 -type f -delete
  cp -a "$KEEP/previous-settings/." "$DATA/params/d/"
  [ ! -d "$ASIDE" ] || cp -an "$ASIDE/." "$DATA/params/d/"  # previous-settings has these too, so this only fills gaps
  reboot_now "$(git -C "$LIVE" rev-parse --abbrev-ref HEAD) $(head_of "$LIVE")"
}

case "${1:-}" in
  status|prepare|install|back) "$@" ;;
  *) sed -n '2,11p' "$0"; exit 2 ;;
esac
