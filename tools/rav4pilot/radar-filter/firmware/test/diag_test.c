// Tests the status report frames of the bridge (core/bridge.c).
#include <assert.h>
#include <stdio.h>
#include <string.h>

#include "bridge.h"

static rf_frame_t g_car[4096];
static unsigned g_car_n;
static bool g_car_alive = true;

bool br_hw_send(uint8_t port, const rf_frame_t *f) {
  if (port == BR_CAR) {
    if (!g_car_alive) {
      return true;  // accepted, never completes
    }
    assert(g_car_n < 4096U);
    g_car[g_car_n++] = *f;
  }
  return true;
}
void br_hw_abort(uint8_t port) { (void)port; }

static unsigned count_id(uint32_t id) {
  unsigned n = 0;
  for (unsigned i = 0; i < g_car_n; i++) {
    n += (g_car[i].id == id) ? 1U : 0U;
  }
  return n;
}

static const rf_frame_t *last_page(uint8_t page) {
  for (unsigned i = g_car_n; i > 0U; i--) {
    if ((g_car[i - 1U].id == BR_DIAG_ID) && ((g_car[i - 1U].data[0] >> 4) == page)) {
      return &g_car[i - 1U];
    }
  }
  return NULL;
}

// runs ms milliseconds, completing every send at once
static uint32_t run(br_state_t *b, uint32_t now, uint32_t ms) {
  for (uint32_t i = 0; i < ms; i++) {
    now += 1000U;
    br_tick(b, now);
    while (b->inflight[BR_CAR] > 0U && g_car_alive) {
      br_on_tx_done(b, BR_CAR, now);
    }
    while (b->inflight[BR_RADAR] > 0U) {
      br_on_tx_done(b, BR_RADAR, now);
    }
  }
  return now;
}

int main(void) {
  static br_state_t b;
  uint32_t now = 0xFFF00000U;  // close to the wrap of the clock

  // off by default: nothing but heartbeats
  br_init(&b, now);
  now = run(&b, now, 3000U);
  assert(count_id(BR_DIAG_ID) == 0U);
  assert(count_id(RF_HEARTBEAT_ID) > 100U);
  printf("PASS  status report is off until enabled\n");

  // on: one frame every 500 ms, pages in turn, checksum right, across the clock wrap
  g_car_n = 0U;
  br_init(&b, now);
  br_diag_enable(&b, now, 7U, 3U);
  br_diag_set_radar_link(&b, 1U);
  now = run(&b, now, 30000U);
  assert(count_id(BR_DIAG_ID) == 60U);
  uint8_t want_page = 0U, want_counter = 0U;
  for (unsigned i = 0; i < g_car_n; i++) {
    const rf_frame_t *f = &g_car[i];
    if (f->id != BR_DIAG_ID) {
      continue;
    }
    assert(f->len == 8U && !f->extended && !f->rtr);
    assert((f->data[0] >> 4) == want_page);
    assert((f->data[0] & 0x0FU) == want_counter);
    assert(f->data[7] == rf_toyota_checksum(BR_DIAG_ID, f->data, 8U));
    want_page = (uint8_t)((want_page + 1U) % BR_DIAG_PAGES);
    want_counter = (uint8_t)((want_counter + 1U) & 0x0FU);
  }
  const rf_frame_t *p0 = last_page(0U);
  assert(p0 != NULL && p0->data[1] == 7U && p0->data[2] == 3U && p0->data[6] == 1U);
  assert((p0->data[3] & 0x01U) == 0x01U);           // radar side up
  assert((p0->data[3] & 0x02U) == 0U);              // openpilot not in control
  assert(((p0->data[3] >> 4) & 0x07U) == RF_STATE_FAULT_TIMEOUT);  // no radar 0x343 in this test
  const unsigned up = ((unsigned)p0->data[4] << 8) | p0->data[5];
  assert(up >= 28U && up <= 30U);
  printf("PASS  60 reports in 30 s, pages in turn, checksums right, uptime %u s\n", up);

  // counters: openpilot takes over, the radar's 0x343 is counted as replaced
  rf_frame_t acc;
  memset(&acc, 0, sizeof(acc));
  acc.id = RF_ACC_CONTROL_ID;
  acc.len = 8U;
  acc.data[7] = rf_toyota_checksum(acc.id, acc.data, 8U);
  for (unsigned i = 0; i < 100U; i++) {
    br_on_rx(&b, BR_CAR, now, &acc);    // openpilot's
    br_on_rx(&b, BR_RADAR, now, &acc);  // the radar's
    now = run(&b, now, 30U);
  }
  now = run(&b, now, 100U);
  const rf_frame_t *p2 = last_page(2U);
  const unsigned blocked = ((unsigned)p2->data[1] << 16) | ((unsigned)p2->data[2] << 8) | p2->data[3];
  assert(blocked >= 99U && blocked <= 100U);
  p0 = last_page(0U);
  assert((p0->data[3] & 0x02U) == 0x02U);
  printf("PASS  replaced radar 0x343 frames are counted (%u) and openpilot control is flagged\n", blocked);

  // lost frames show up, and stop at 255
  g_car_alive = false;
  rf_frame_t other;
  memset(&other, 0, sizeof(other));
  other.id = 0x283U;
  other.len = 8U;
  for (unsigned i = 0; i < 400U; i++) {
    br_on_rx(&b, BR_RADAR, now, &other);
    now = run(&b, now, 1U);
  }
  g_car_alive = true;
  b.inflight[BR_CAR] = 0U;
  now = run(&b, now, 2000U);
  const rf_frame_t *p1 = last_page(1U);
  assert(p1->data[1] == 0xFFU);
  assert(((last_page(0U)->data[3] >> 4) & 0x07U) != RF_STATE_NO_FAULT);
  printf("PASS  frames lost to the car are reported (count stops at 255)\n");
  return 0;
}
