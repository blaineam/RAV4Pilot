#include "bridge.h"

#include <string.h>

static bool busy(const br_state_t *b, uint8_t port) {
  return (b->inflight[port] > 0U) || (b->q[port].count > 0U);
}

static void drain(br_state_t *b, uint8_t port) {
  br_queue_t *q = &b->q[port];
  while ((q->count > 0U) && br_hw_send(port, &q->buf[q->head])) {
    q->head = (uint16_t)((q->head + 1U) % BR_QUEUE_LEN);
    q->count--;
    b->inflight[port]++;
  }
}

static void send(br_state_t *b, uint8_t port, uint32_t now_us, const rf_frame_t *f) {
  br_queue_t *q = &b->q[port];
  if (!busy(b, port)) {
    b->last_progress_us[port] = now_us;
  }
  if (q->count >= BR_QUEUE_LEN) {
    b->lost[port]++;
    rf_note_drop(&b->rf, now_us);
    return;
  }
  q->buf[(q->head + q->count) % BR_QUEUE_LEN] = *f;
  q->count++;
  if (q->count > b->max_depth[port]) {
    b->max_depth[port] = q->count;
  }
  drain(b, port);
}

void br_init(br_state_t *b, uint32_t now_us) {
  memset(b, 0, sizeof(*b));
  rf_reset(&b->rf);
  b->last_progress_us[BR_CAR] = now_us;
  b->last_progress_us[BR_RADAR] = now_us;
}

void br_on_rx(br_state_t *b, uint8_t port, uint32_t now_us, const rf_frame_t *f) {
  if (port == BR_CAR) {
    if (rf_on_car_frame(&b->rf, now_us, f)) {
      send(b, BR_RADAR, now_us, f);
    }
  } else {
    if (rf_on_radar_frame(&b->rf, now_us, f)) {
      send(b, BR_CAR, now_us, f);
    } else if ((f->id == RF_ACC_CONTROL_ID) && !f->extended && (b->acc_blocked < 0xFFFFFFU)) {
      b->acc_blocked++;
    }
  }
}

void br_on_tx_done(br_state_t *b, uint8_t port, uint32_t now_us) {
  if (b->inflight[port] > 0U) {
    b->inflight[port]--;
  }
  b->last_progress_us[port] = now_us;
  drain(b, port);
}

void br_on_rx_overrun(br_state_t *b, uint8_t port, uint32_t now_us) {
  b->overruns[port]++;
  rf_note_drop(&b->rf, now_us);
}

void br_tick(br_state_t *b, uint32_t now_us) {
  for (uint8_t port = 0U; port < 2U; port++) {
    if (!busy(b, port)) {
      // keep the stamp fresh so that a wrapped clock never makes an idle port look stalled
      b->last_progress_us[port] = now_us;
    } else if ((uint32_t)(now_us - b->last_progress_us[port]) >= BR_STALL_US) {
      // nobody is acknowledging on this port. Old frames must not go out late when it comes back
      b->lost[port] += (uint32_t)b->q[port].count + b->inflight[port];
      br_hw_abort(port);
      b->q[port].count = 0U;
      b->inflight[port] = 0U;
      b->last_progress_us[port] = now_us;
      rf_note_drop(&b->rf, now_us);
    }
  }

  rf_frame_t hb;
  if (rf_tick(&b->rf, now_us, &hb)) {
    b->hb_state = (uint8_t)(hb.data[2] >> 4U);
    send(b, BR_CAR, now_us, &hb);
  }

  if (b->diag_on) {
    while ((uint32_t)(now_us - b->last_second_us) >= 1000000U) {
      b->last_second_us += 1000000U;
      if (b->uptime_s < 0xFFFFU) {
        b->uptime_s++;
      }
    }
    if ((uint32_t)(now_us - b->last_diag_us) >= BR_DIAG_PERIOD_US) {
      b->last_diag_us = now_us;
      rf_frame_t d;
      br_diag_frame(b, b->diag_page, rf_op_control(&b->rf, now_us), &d);
      b->diag_page = (uint8_t)((b->diag_page + 1U) % BR_DIAG_PAGES);
      b->diag_counter = (uint8_t)((b->diag_counter + 1U) & 0x0FU);
      send(b, BR_CAR, now_us, &d);
    }
  }
}

void br_diag_enable(br_state_t *b, uint32_t now_us, uint8_t fw_version, uint8_t reset_reason) {
  b->diag_on = true;
  b->fw_version = fw_version;
  b->reset_reason = reset_reason;
  b->last_diag_us = now_us;
  b->last_second_us = now_us;
}

void br_diag_set_radar_link(br_state_t *b, uint8_t link) {
  b->radar_link = link;
}

static uint8_t sat8(uint32_t v) {
  return (uint8_t)((v > 0xFFU) ? 0xFFU : v);
}

void br_diag_frame(const br_state_t *b, uint8_t page, bool op_control, rf_frame_t *out) {
  memset(out, 0, sizeof(*out));
  out->id = BR_DIAG_ID;
  out->len = 8U;
  uint8_t *d = out->data;
  d[0] = (uint8_t)((page << 4U) | (b->diag_counter & 0x0FU));
  if (page == 0U) {
    d[1] = b->fw_version;
    d[2] = b->reset_reason;
    d[3] = (uint8_t)(((b->radar_link != 0U) ? 0x01U : 0U) | (op_control ? 0x02U : 0U) | ((b->hb_state & 0x07U) << 4U));
    d[4] = (uint8_t)(b->uptime_s >> 8U);
    d[5] = (uint8_t)b->uptime_s;
    d[6] = b->radar_link;
  } else if (page == 1U) {
    d[1] = sat8(b->lost[BR_CAR]);
    d[2] = sat8(b->lost[BR_RADAR]);
    d[3] = sat8(b->overruns[BR_CAR]);
    d[4] = sat8(b->overruns[BR_RADAR]);
    d[5] = sat8(b->max_depth[BR_CAR]);
    d[6] = sat8(b->max_depth[BR_RADAR]);
  } else {
    d[1] = (uint8_t)(b->acc_blocked >> 16U);
    d[2] = (uint8_t)(b->acc_blocked >> 8U);
    d[3] = (uint8_t)b->acc_blocked;
  }
  d[7] = rf_toyota_checksum(BR_DIAG_ID, d, 8U);
}
