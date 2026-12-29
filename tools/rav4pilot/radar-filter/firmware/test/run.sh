#!/bin/sh
# Tests that need no board and no car: the MCP2515 driver against a model of the chip, the status
# report of the bridge, and the report's decoder. Needs a C compiler and Python 3.
set -e
cd "$(dirname "$0")/.."
OUT=$(mktemp -d)
trap 'rm -rf "$OUT"' EXIT
CFLAGS="-std=c11 -Wall -Wextra -Werror -O1 -fsanitize=address,undefined"
cc $CFLAGS -Icore -Iesp32-can-x2/radar_filter_x2 \
  test/mcp2515_test.c esp32-can-x2/radar_filter_x2/mcp2515.c -o "$OUT/mcp2515_test"
"$OUT/mcp2515_test"
cc $CFLAGS -Icore test/diag_test.c core/bridge.c core/radar_filter.c -o "$OUT/diag_test"
"$OUT/diag_test"
python3 tools/decode_diag.py --selftest
