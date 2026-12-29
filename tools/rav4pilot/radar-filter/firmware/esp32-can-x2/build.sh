#!/bin/sh
# Builds the radar filter for the Autosport Labs ESP32-CAN-X2.
# Needs arduino-cli with the esp32:esp32 platform (built with 3.3.12).
#
#   ./build.sh            build into ./build
#   ./build.sh <port>     build, then flash over USB. The port is like /dev/cu.usbmodem1101 on a Mac
#                         and /dev/ttyACM0 on Linux
set -e
cd "$(dirname "$0")"
FQBN=esp32:esp32:esp32s3
STAGE="${TMPDIR:-/tmp}/radar_filter_x2_stage/radar_filter_x2"

# arduino-cli only compiles files inside the sketch folder, so the shared sources are copied next to it
rm -rf "$STAGE"
mkdir -p "$STAGE" build
cp radar_filter_x2/* ../core/radar_filter.c ../core/radar_filter.h ../core/bridge.c ../core/bridge.h "$STAGE/"

arduino-cli compile --fqbn "$FQBN" --warnings all --output-dir build "$STAGE"
# nothing gets flashed unless the image is free of radio and network code
./check_no_radio.sh build/radar_filter_x2.ino.elf
if [ -n "$1" ]; then
  arduino-cli upload --fqbn "$FQBN" --port "$1" --input-dir build
  echo "The RADAR FILTER is on the board. With nothing on the CAN ports its blue light blinks about once a second."
fi
