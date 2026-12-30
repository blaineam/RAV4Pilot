// Radar CAN filter core for Toyotas whose front radar sends the cruise command (0x343).
// Tried on one car only: a 2025 gasoline RAV4, parked and in two short drives.
//
// The board sits between the front radar and the car. It forwards every frame
// in both directions unchanged, with one exception: while openpilot sends its
// own ACC_CONTROL (0x343) on the car side, the radar's 0x343 is dropped, and
// openpilot's 0x343 is not passed on to the radar. Everything else from the
// radar, including the pre-collision messages (0x283, 0x344, 0x411), always
// passes. The board announces itself with the smartDSU heartbeat (0x2FF) so
// that forks which know it leave the radar enabled.
//
// This file has no hardware dependencies. The board layer calls it with
// received frames and a microsecond clock, and sends what it returns.
#ifndef RADAR_FILTER_H
#define RADAR_FILTER_H

#include <stdbool.h>
#include <stdint.h>

#define RF_ACC_CONTROL_ID 0x343U
#define RF_HEARTBEAT_ID 0x2FFU
#define RF_HEARTBEAT_LEN 4U

// openpilot sends 0x343 every 30 ms. The radar's 0x343 passes again this long after the last one
#define RF_OP_TIMEOUT_US 150000U
// heartbeat period, 50 Hz like the smartDSU
#define RF_HEARTBEAT_PERIOD_US 20000U
// STATE reads FAULT_TIMEOUT this long after the last radar 0x343 was passed to the car
#define RF_RADAR_ACC_TIMEOUT_US 500000U
// STATE reads FAULT_STARTUP for this long after power-up
#define RF_STARTUP_US 100000U
// STATE reads FAULT_SEND for this long after the board layer reports a lost frame
#define RF_DROP_HOLD_US 1000000U

// STATE values, as defined for the SDSU message in opendbc
#define RF_STATE_NO_FAULT 0U
#define RF_STATE_FAULT_SEND 2U
#define RF_STATE_FAULT_STARTUP 4U
#define RF_STATE_FAULT_TIMEOUT 5U

// heartbeat byte 1: bit 2 = the radar's ACC_TYPE / PERMIT_BRAKING bits are passed unchanged,
// bits 3-7 = firmware marker. 30 marks this firmware
#define RF_MARKER ((30U << 3) | (1U << 2))

typedef struct {
  uint32_t id;
  bool extended;
  bool rtr;
  uint8_t len;
  uint8_t data[8];
} rf_frame_t;

typedef struct {
  uint32_t start_us;
  uint32_t last_op_acc_us;
  uint32_t last_radar_acc_us;
  uint32_t last_heartbeat_us;
  uint32_t last_drop_us;
  bool started;
  bool op_seen;
  bool radar_acc_seen;
  bool drop_seen;
  bool distance_button;
  uint8_t counter;
} rf_state_t;

void rf_reset(rf_state_t *s);

// A frame arrived from the car. Returns true if it must be sent to the radar
bool rf_on_car_frame(rf_state_t *s, uint32_t now_us, const rf_frame_t *f);

// A frame arrived from the radar. Returns true if it must be sent to the car
bool rf_on_radar_frame(rf_state_t *s, uint32_t now_us, const rf_frame_t *f);

// Call at least every millisecond. Returns true when a heartbeat is due and fills hb, to be sent to the car
bool rf_tick(rf_state_t *s, uint32_t now_us, rf_frame_t *hb);

// The board layer lost a frame (receive overrun or full send queue)
void rf_note_drop(rf_state_t *s, uint32_t now_us);

// True while openpilot's 0x343 is replacing the radar's
bool rf_op_control(const rf_state_t *s, uint32_t now_us);

uint8_t rf_toyota_checksum(uint32_t addr, const uint8_t *dat, uint8_t len);

#endif
