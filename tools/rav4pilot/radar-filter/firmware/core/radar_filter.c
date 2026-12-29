#include "radar_filter.h"

#include <string.h>

// All times are wrapping 32-bit microsecond counters, compared by difference

static bool is_acc_control(const rf_frame_t *f) {
  return !f->extended && !f->rtr && (f->id == RF_ACC_CONTROL_ID) && (f->len == 8U);
}

uint8_t rf_toyota_checksum(uint32_t addr, const uint8_t *dat, uint8_t len) {
  uint32_t sum = (uint32_t)len + ((addr >> 8U) & 0xFFU) + (addr & 0xFFU);
  for (uint8_t i = 0U; i < (uint8_t)(len - 1U); i++) {
    sum += dat[i];
  }
  return (uint8_t)(sum & 0xFFU);
}

void rf_reset(rf_state_t *s) {
  memset(s, 0, sizeof(*s));
}

static void start(rf_state_t *s, uint32_t now_us) {
  if (!s->started) {
    s->started = true;
    s->start_us = now_us;
    // first heartbeat goes out on the first tick
    s->last_heartbeat_us = now_us - RF_HEARTBEAT_PERIOD_US;
  }
}

bool rf_op_control(const rf_state_t *s, uint32_t now_us) {
  return s->op_seen && ((uint32_t)(now_us - s->last_op_acc_us) < RF_OP_TIMEOUT_US);
}

bool rf_on_car_frame(rf_state_t *s, uint32_t now_us, const rf_frame_t *f) {
  start(s, now_us);
  if (is_acc_control(f)) {
    // the radar is the only other sender of 0x343 and it is behind this board, so this is openpilot's
    s->op_seen = true;
    s->last_op_acc_us = now_us;
    return false;
  }
  return true;
}

bool rf_on_radar_frame(rf_state_t *s, uint32_t now_us, const rf_frame_t *f) {
  start(s, now_us);
  if (is_acc_control(f)) {
    // the follow-distance button reaches the car only in this frame, so report it in the heartbeat
    if (f->data[7] == rf_toyota_checksum(f->id, f->data, f->len)) {
      s->distance_button = ((f->data[2] >> 4U) & 1U) != 0U;
    }
    if (rf_op_control(s, now_us)) {
      return false;
    }
    s->radar_acc_seen = true;
    s->last_radar_acc_us = now_us;
  }
  return true;
}

void rf_note_drop(rf_state_t *s, uint32_t now_us) {
  s->drop_seen = true;
  s->last_drop_us = now_us;
}

static uint8_t current_state(rf_state_t *s, uint32_t now_us) {
  // stop the flags before the clock wraps far enough to make an old event look recent
  if (s->drop_seen && ((uint32_t)(now_us - s->last_drop_us) >= RF_DROP_HOLD_US)) {
    s->drop_seen = false;
  }
  if (s->op_seen && ((uint32_t)(now_us - s->last_op_acc_us) >= RF_OP_TIMEOUT_US)) {
    s->op_seen = false;
  }
  if (s->radar_acc_seen && ((uint32_t)(now_us - s->last_radar_acc_us) >= RF_RADAR_ACC_TIMEOUT_US)) {
    s->radar_acc_seen = false;
  }

  if (s->drop_seen) {
    return RF_STATE_FAULT_SEND;
  }
  if (s->radar_acc_seen) {
    return RF_STATE_NO_FAULT;
  }
  if ((uint32_t)(now_us - s->start_us) < RF_STARTUP_US) {
    return RF_STATE_FAULT_STARTUP;
  }
  return RF_STATE_FAULT_TIMEOUT;
}

bool rf_tick(rf_state_t *s, uint32_t now_us, rf_frame_t *hb) {
  start(s, now_us);
  uint8_t state = current_state(s, now_us);
  // a late tick sends one heartbeat and carries on from now
  if ((uint32_t)(now_us - s->last_heartbeat_us) < RF_HEARTBEAT_PERIOD_US) {
    return false;
  }
  s->last_heartbeat_us = now_us;

  memset(hb, 0, sizeof(*hb));
  hb->id = RF_HEARTBEAT_ID;
  hb->len = RF_HEARTBEAT_LEN;
  hb->data[0] = (uint8_t)((s->distance_button ? 1U : 0U) << 7U);
  hb->data[1] = (uint8_t)RF_MARKER;
  hb->data[2] = (uint8_t)(((state & 0xFU) << 4U) | (s->counter & 0xFU));
  hb->data[3] = rf_toyota_checksum(RF_HEARTBEAT_ID, hb->data, RF_HEARTBEAT_LEN);
  s->counter = (uint8_t)((s->counter + 1U) & 0xFU);
  return true;
}
