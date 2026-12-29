// Two-port bridge around the radar filter core: send queues, routing and fault reporting.
// No hardware dependencies. The board layer provides br_hw_send / br_hw_abort and calls the
// br_on_* functions and br_tick, all from the same interrupt priority so that none preempts another.
#ifndef BRIDGE_H
#define BRIDGE_H

#include "radar_filter.h"

#define BR_CAR 0U    // the port wired to the car
#define BR_RADAR 1U  // the port wired to the radar

// frames waiting for a free send mailbox, per port. The car bus peaks near 1,100 frames a second
#define BR_QUEUE_LEN 64U
// a port that completes no send for this long has nobody acknowledging: its waiting frames are discarded
#define BR_STALL_US 50000U

typedef struct {
  rf_frame_t buf[BR_QUEUE_LEN];
  uint16_t head;
  uint16_t count;
} br_queue_t;

typedef struct {
  rf_state_t rf;
  br_queue_t q[2];             // q[port]: frames waiting to be sent out of that port
  uint8_t inflight[2];         // frames handed to the hardware and not yet sent
  uint32_t last_progress_us[2];
  uint32_t lost[2];            // frames that could not be sent out of that port
  uint32_t overruns[2];        // receive overruns reported on that port
  uint16_t max_depth[2];

  // status report, off until br_diag_enable
  bool diag_on;
  uint8_t diag_page;
  uint8_t diag_counter;
  uint8_t fw_version;
  uint8_t reset_reason;
  uint8_t radar_link;          // board-defined: how far the radar side has come up
  uint8_t hb_state;            // STATE of the last heartbeat
  uint32_t last_diag_us;
  uint32_t last_second_us;
  uint32_t uptime_s;
  uint32_t acc_blocked;        // radar 0x343 frames replaced by openpilot's
} br_state_t;

// Status report: one 8-byte frame to the car side every BR_DIAG_PERIOD_US, three pages in turn.
// It is send-only: the board acts on nothing it receives except the rules in radar_filter.h.
// openpilot records every frame on the car bus, so the report ends up in the drive logs.
//   byte 0      page (high 4 bits), counter (low 4 bits)
//   page 0      1 firmware version, 2 reset reason, 3 flags (bit 0 radar side up, bit 1 openpilot's
//               0x343 in use, bits 4-6 heartbeat STATE), 4-5 seconds since power-up (big-endian,
//               stops at 65535), 6 radar_link
//   page 1      frames lost to the car, lost to the radar, receive overruns car, overruns radar,
//               deepest queue car, deepest queue radar (each one byte, stops at 255)
//   page 2      1-3 radar 0x343 frames replaced (big-endian, stops at 16777215), 4-6 zero
//   byte 7      Toyota checksum
#define BR_DIAG_ID 0x2FEU   // not sent by the car in the recorded drive, and in no Toyota DBC of opendbc
#define BR_DIAG_PERIOD_US 500000U
#define BR_DIAG_PAGES 3U

// Provided by the board layer. Starts sending f out of port; false when no mailbox is free.
// The hardware must send in the order given
bool br_hw_send(uint8_t port, const rf_frame_t *f);
// Provided by the board layer. Cancels every send in progress on port
void br_hw_abort(uint8_t port);

void br_init(br_state_t *b, uint32_t now_us);
void br_on_rx(br_state_t *b, uint8_t port, uint32_t now_us, const rf_frame_t *f);
void br_on_tx_done(br_state_t *b, uint8_t port, uint32_t now_us);
void br_on_rx_overrun(br_state_t *b, uint8_t port, uint32_t now_us);
// call every millisecond
void br_tick(br_state_t *b, uint32_t now_us);

// Turns the status report on
void br_diag_enable(br_state_t *b, uint32_t now_us, uint8_t fw_version, uint8_t reset_reason);
void br_diag_set_radar_link(br_state_t *b, uint8_t link);
// Fills out with the given page of the report as it stands
void br_diag_frame(const br_state_t *b, uint8_t page, bool op_control, rf_frame_t *out);

#endif
