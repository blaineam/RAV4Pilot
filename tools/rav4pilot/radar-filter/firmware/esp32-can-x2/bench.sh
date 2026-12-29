#!/bin/sh
# Builds the bench test for the Autosport Labs ESP32-CAN-X2 (not the radar filter).
#
#   ./bench.sh                        build into ./build-bench
#   ./bench.sh <port>                 build, flash over USB, then show the test's report
#
# This REPLACES the radar filter on the board. Run build.sh again before the board goes in a car.
set -e
cd "$(dirname "$0")"
# the report goes out over the board's own USB port
FQBN=esp32:esp32:esp32s3:CDCOnBoot=cdc
STAGE="${TMPDIR:-/tmp}/bench_test_x2_stage/bench_test_x2"

rm -rf "$STAGE"
mkdir -p "$STAGE" build-bench
cp bench_test_x2/* radar_filter_x2/mcp2515.c radar_filter_x2/mcp2515.h ../core/radar_filter.h "$STAGE/"

arduino-cli compile --fqbn "$FQBN" --warnings all --output-dir build-bench "$STAGE"
if [ -n "$1" ]; then
  arduino-cli upload --fqbn "$FQBN" --port "$1" --input-dir build-bench
  echo "The board now holds the BENCH TEST, not the filter. Run build.sh before it goes in a car."
  echo "Report follows. Ctrl-C to stop."
  sleep 3
  arduino-cli monitor --port "$1" --config baudrate=115200
fi
