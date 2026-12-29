#!/usr/bin/env python3
"""Decodes the radar filter's status report (CAN id 0x2FE on the car bus).

  decode_diag.py 00020301001E01xx ...      decode frames given as hex
  decode_diag.py --rlog <file or route>    read them from an openpilot log (needs openpilot's tools)

Layout: see core/bridge.h.
"""
import sys

DIAG_ID = 0x2FE
STATES = {0: "no fault", 2: "a frame was lost", 4: "starting up", 5: "no radar 0x343 passed on"}
RESETS = {1: "power on", 3: "software", 4: "crash", 5: "interrupt watchdog", 6: "task watchdog",
          7: "other watchdog", 9: "brownout", 11: "USB"}


def checksum(dat):
  return (len(dat) + (DIAG_ID >> 8) + (DIAG_ID & 0xFF) + sum(dat[:-1])) & 0xFF


def decode(dat):
  if len(dat) != 8 or checksum(dat) != dat[7]:
    return None
  page, counter = dat[0] >> 4, dat[0] & 0xF
  if page == 0:
    return {"page": 0, "counter": counter, "fw_version": dat[1],
            "reset_reason": RESETS.get(dat[2], str(dat[2])),
            "radar_side_up": bool(dat[3] & 1), "openpilot_acc": bool(dat[3] & 2),
            "state": STATES.get((dat[3] >> 4) & 7, str((dat[3] >> 4) & 7)),
            "uptime_s": (dat[4] << 8) | dat[5]}
  if page == 1:
    return {"page": 1, "counter": counter, "lost_to_car": dat[1], "lost_to_radar": dat[2],
            "overruns_car": dat[3], "overruns_radar": dat[4], "max_queue_car": dat[5], "max_queue_radar": dat[6]}
  if page == 2:
    return {"page": 2, "counter": counter, "radar_acc_replaced": (dat[1] << 16) | (dat[2] << 8) | dat[3]}
  return None


def from_rlog(path):
  from openpilot.tools.lib.logreader import LogReader
  for msg in LogReader(path):
    if msg.which() == "can":
      for c in msg.can:
        if c.src == 0 and c.address == DIAG_ID:
          yield msg.logMonoTime, bytes(c.dat)


def main():
  if len(sys.argv) >= 3 and sys.argv[1] == "--rlog":
    last = {}
    for t, dat in from_rlog(sys.argv[2]):
      d = decode(dat)
      if d is None:
        print(f"{t / 1e9:.1f}  bad frame {dat.hex()}")
        continue
      shown = {k: v for k, v in d.items() if k not in ("counter", "uptime_s")}
      if last.get(d["page"]) != shown:
        last[d["page"]] = shown
        print(f"{t / 1e9:.1f}  {d}")
    return
  for h in sys.argv[1:]:
    print(decode(bytes.fromhex(h)) or f"bad frame {h}")


if __name__ == "__main__":
  if len(sys.argv) == 2 and sys.argv[1] == "--selftest":
    f = bytearray([0x03, 7, 3, 0x51, 0x00, 0x1E, 1, 0]); f[7] = checksum(f)
    d = decode(bytes(f))
    assert d["fw_version"] == 7 and d["radar_side_up"] and not d["openpilot_acc"] and d["uptime_s"] == 30
    assert d["state"] == STATES[5] and d["reset_reason"] == "software"
    f[1] ^= 1
    assert decode(bytes(f)) is None
    g = bytearray([0x25, 0, 0x01, 0x02, 0, 0, 0, 0]); g[7] = checksum(g)
    assert decode(bytes(g))["radar_acc_replaced"] == 258
    print("PASS  status report decoder")
  else:
    main()
