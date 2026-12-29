#!/bin/sh
# Fails if the firmware image contains code that could turn on a radio, open a network, take an
# update over the air, or open a serial console. Symbols at fixed chip-ROM addresses (type A) do not
# count: they are in the chip whatever is flashed, and nothing in the image calls them.
#
#   ./check_no_radio.sh build/radar_filter_x2.ino.elf
set -e
ELF="$1"
# arduino-cli keeps its tools in ~/Library/Arduino15 on a Mac and ~/.arduino15 on Linux
NM=$(ls "$HOME"/Library/Arduino15/packages/esp32/tools/esp-x32/*/bin/xtensa-esp32s3-elf-nm \
        "$HOME"/.arduino15/packages/esp32/tools/esp-x32/*/bin/xtensa-esp32s3-elf-nm 2>/dev/null | head -1)
[ -x "$NM" ] || { echo "check_no_radio: nm for the ESP32-S3 not found"; exit 2; }
[ -f "$ELF" ] || { echo "check_no_radio: $ELF not found"; exit 2; }

FORBIDDEN='^(esp_wifi_init|esp_wifi_init_internal|esp_wifi_start|esp_wifi_set_mode|esp_bt_controller_init|esp_bt_controller_enable|esp_bluedroid_init|nimble_port_init|esp_phy_enable|esp_phy_load_cal_and_init|esp_now_init|esp_netif_init|tcpip_init|lwip_socket|httpd_start|mdns_init|esp_ota_begin|esp_ota_write|esp_https_ota|esp_console_init|esp_console_new_repl_uart|usb_serial_jtag_driver_install|tinyusb_driver_install|tud_init)$'

FOUND=$("$NM" "$ELF" | awk '$2 != "A" && NF == 3 { print $3 }' | grep -E "$FORBIDDEN" || true)
if [ -n "$FOUND" ]; then
  echo "check_no_radio: FAIL, the image contains:"
  echo "$FOUND"
  exit 1
fi
echo "check_no_radio: PASS ($(basename "$ELF") has no radio, network, over-the-air update or console code)"
