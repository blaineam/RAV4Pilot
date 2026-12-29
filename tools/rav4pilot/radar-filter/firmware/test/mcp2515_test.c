// Host test for the MCP2515 driver against a model of the chip's SPI interface.
// The model is written from the datasheet by the same author as the driver, so it checks the
// driver's logic, not the author's reading of the datasheet.
#include <assert.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "mcp2515.h"

// ***** chip model *****

static uint8_t reg[128];
static int rx_overflowed;         // frames the model had to drop
static void (*after_xfer)(void);  // lets a test make things happen between SPI transactions

static void set_mode(uint8_t req) {
  reg[0x0E] = (uint8_t)((reg[0x0E] & 0x1F) | (req & 0xE0));
}

static void model_reset(void) {
  memset(reg, 0, sizeof(reg));
  reg[0x0F] = 0x87;
  reg[0x0E] = 0x80;
}

static bool model_int_low(void) {
  return (reg[0x2C] & reg[0x2B]) != 0;
}

static void encode(uint8_t *b, const rf_frame_t *f, bool rx) {
  memset(b, 0, 13);
  if (f->extended) {
    b[0] = (uint8_t)(f->id >> 21);
    b[1] = (uint8_t)((((f->id >> 18) & 7) << 5) | 0x08 | ((f->id >> 16) & 3));
    b[2] = (uint8_t)(f->id >> 8);
    b[3] = (uint8_t)f->id;
    b[4] = (uint8_t)(f->len | (f->rtr ? 0x40 : 0));
  } else {
    b[0] = (uint8_t)(f->id >> 3);
    b[1] = (uint8_t)((f->id & 7) << 5);
    b[4] = f->len;
    if (f->rtr) {
      if (rx) b[1] |= 0x10; else b[4] |= 0x40;
    }
  }
  memcpy(&b[5], f->data, 8);
}

static void decode_tx(rf_frame_t *f, const uint8_t *b) {
  memset(f, 0, sizeof(*f));
  f->extended = (b[1] & 0x08) != 0;
  if (f->extended) {
    f->id = ((uint32_t)b[0] << 21) | ((uint32_t)(b[1] >> 5) << 18) | ((uint32_t)(b[1] & 3) << 16) | ((uint32_t)b[2] << 8) | b[3];
  } else {
    f->id = ((uint32_t)b[0] << 3) | (b[1] >> 5);
  }
  f->rtr = (b[4] & 0x40) != 0;
  f->len = b[4] & 0x0F;
  memcpy(f->data, &b[5], 8);
}

// a frame arrives from the bus
static void model_rx(const rf_frame_t *f) {
  uint8_t mode = reg[0x0E] & 0xE0;
  assert(mode == 0x00 || mode == 0x60);
  if (!(reg[0x2C] & 0x01)) {
    encode(&reg[0x61], f, true);
    reg[0x2C] |= 0x01;
  } else if ((reg[0x60] & 0x04) && !(reg[0x2C] & 0x02)) {
    encode(&reg[0x71], f, true);
    reg[0x2C] |= 0x02;
  } else {
    reg[0x2D] |= (reg[0x60] & 0x04) ? 0x80 : 0x40;
    reg[0x2C] |= 0x20;
    rx_overflowed++;
  }
}

// the frame in send buffer 0 goes out. Returns false when nothing was waiting
static bool model_tx_complete(rf_frame_t *f) {
  if (!(reg[0x30] & 0x08) || (reg[0x0E] & 0xE0) != 0x00) {
    return false;
  }
  decode_tx(f, &reg[0x31]);
  reg[0x30] &= (uint8_t)~0x08;
  reg[0x2C] |= 0x04;
  return true;
}

void mcp_spi_xfer(const uint8_t *tx, uint8_t *rx, size_t len) {
  memset(rx, 0, len);
  uint8_t cmd = tx[0];
  if (cmd == 0xC0) {
    assert(len == 1);
    model_reset();
  } else if (cmd == 0x03) {
    for (size_t i = 2; i < len; i++) rx[i] = reg[(tx[1] + i - 2) & 0x7F];
  } else if (cmd == 0x02) {
    for (size_t i = 2; i < len; i++) {
      uint8_t a = (uint8_t)((tx[1] + i - 2) & 0x7F);
      bool config_only = (a >= 0x28 && a <= 0x2A) || (a >= 0x20 && a <= 0x27);
      assert(!config_only || (reg[0x0E] & 0xE0) == 0x80);  // these only take a write in configuration mode
      if (a == 0x0F) { reg[a] = tx[i]; set_mode(tx[i]); }
      else if (a != 0x0E) reg[a] = tx[i];
    }
  } else if (cmd == 0x05) {
    assert(len == 4);
    uint8_t a = tx[1];
    // only some registers accept this instruction
    assert(a == 0x0F || a == 0x2B || a == 0x2C || a == 0x2D || a == 0x30 || a == 0x60 || a == 0x70 || (a >= 0x28 && a <= 0x2A));
    reg[a] = (uint8_t)((reg[a] & ~tx[2]) | (tx[3] & tx[2]));
    if (a == 0x0F) set_mode(reg[a]);
  } else if (cmd == 0x40) {
    assert(len == 14);
    assert(!(reg[0x30] & 0x08));  // must not load a buffer that is being sent
    memcpy(&reg[0x31], &tx[1], 13);
  } else if (cmd == 0x81) {
    assert(len == 1);
    reg[0x30] |= 0x08;
  } else if (cmd == 0x90 || cmd == 0x94) {
    assert(len == 14);
    uint8_t base = (cmd == 0x90) ? 0x61 : 0x71;
    uint8_t flag = (cmd == 0x90) ? 0x01 : 0x02;
    assert(reg[0x2C] & flag);  // the driver must not read an empty buffer
    memcpy(&rx[1], &reg[base], 13);
    reg[0x2C] &= (uint8_t)~flag;
  } else {
    assert(!"unknown SPI instruction");
  }
  if (after_xfer) after_xfer();
}

void mcp_delay_ms(uint32_t ms) { (void)ms; }

// ***** events from the driver *****

static rf_frame_t got[1000000];
static int n_got, n_tx_done, n_overrun;
static bool send_on_done;
static rf_frame_t next_tx;

void mcp_on_rx(const rf_frame_t *f) { assert(n_got < 1000000); got[n_got++] = *f; }
void mcp_on_overrun(void) { n_overrun++; }
void mcp_on_tx_done(void) {
  n_tx_done++;
  if (send_on_done) {  // the bridge sends the next frame from inside this event
    assert(mcp_send(&next_tx));
    send_on_done = false;
  }
}

static rf_frame_t frame(uint32_t id, bool ext, bool rtr, uint8_t len, uint8_t seed) {
  rf_frame_t f;
  memset(&f, 0, sizeof(f));
  f.id = id; f.extended = ext; f.rtr = rtr; f.len = len;
  for (int i = 0; i < 8; i++) f.data[i] = (uint8_t)(seed + i * 17);
  return f;
}

static bool same(const rf_frame_t *a, const rf_frame_t *b) {
  return a->id == b->id && a->extended == b->extended && a->rtr == b->rtr && a->len == b->len &&
         (a->rtr || memcmp(a->data, b->data, a->len) == 0);
}

// ***** tests *****

static void test_init(void) {
  assert(mcp_init());
  assert(reg[0x2A] == 0x40 && reg[0x29] == 0xB4 && reg[0x28] == 0x02);
  // check the bit timing the way the datasheet defines it: 16 MHz, 500 kbit/s
  int brp = (reg[0x2A] & 0x3F) + 1, sjw = (reg[0x2A] >> 6) + 1;
  int prop = (reg[0x29] & 7) + 1, ps1 = ((reg[0x29] >> 3) & 7) + 1, ps2 = (reg[0x28] & 7) + 1;
  assert(reg[0x29] & 0x80);
  int quanta = 1 + prop + ps1 + ps2;
  assert(16000000 / (2 * brp) / quanta == 500000 && 16000000 % (2 * brp * quanta) == 0);
  assert(ps2 >= 2 && prop + ps1 >= ps2 && ps2 > sjw);
  for (int a = 0x20; a <= 0x27; a++) assert(reg[a] == 0);
  assert((reg[0x60] & 0x64) == 0x04 && (reg[0x70] & 0x60) == 0);
  assert(reg[0x2B] == 0x27);
  assert((reg[0x0E] & 0xE0) == 0x60 && !mcp_is_normal());
  mcp_request_normal();
  assert(mcp_is_normal());
  printf("PASS init: 500 kbit/s, sample point %d %%, listen-only first, then normal\n", 100 * (1 + prop + ps1) / quanta);
}

static void test_formats(void) {
  rf_frame_t cases[] = {
    frame(0x343, false, false, 8, 1), frame(0x7FF, false, false, 0, 2), frame(0x000, false, false, 1, 3),
    frame(0x2FF, false, false, 4, 4), frame(0x123, false, true, 3, 5), frame(0x1FFFFFFF, true, false, 8, 6),
    frame(0x18DAF110, true, false, 5, 7), frame(0x00000001, true, true, 2, 8), frame(0x15555555, true, false, 8, 9),
  };
  int n = (int)(sizeof(cases) / sizeof(cases[0]));
  for (int i = 0; i < n; i++) {
    n_got = 0;
    model_rx(&cases[i]);
    assert(model_int_low());
    mcp_service();
    assert(!model_int_low() && n_got == 1 && same(&got[0], &cases[i]));

    rf_frame_t out;
    assert(mcp_send(&cases[i]));
    assert(!mcp_send(&cases[i]));  // one at a time
    assert(model_tx_complete(&out) && same(&out, &cases[i]));
    int before = n_tx_done;
    mcp_service();
    assert(n_tx_done == before + 1 && !model_int_low());
  }
  printf("PASS frame formats: %d standard, extended and remote frames, received and sent\n", n);
}

static void test_tx_chain_and_abort(void) {
  rf_frame_t a = frame(0x100, false, false, 8, 1), b = frame(0x101, false, false, 8, 2), out;
  int before = n_tx_done;
  assert(mcp_send(&a));
  next_tx = b;
  send_on_done = true;
  assert(model_tx_complete(&out) && same(&out, &a));
  mcp_service();
  assert(n_tx_done == before + 1);
  assert(model_tx_complete(&out) && same(&out, &b));
  mcp_service();
  assert(n_tx_done == before + 2);

  assert(mcp_send(&a));
  mcp_abort();
  assert(!model_tx_complete(&out));  // nothing left to send
  assert(mcp_send(&b));              // and the buffer is free again
  assert(model_tx_complete(&out) && same(&out, &b));
  mcp_service();
  assert(n_tx_done == before + 3);
  printf("PASS send: next frame sent from the completion event; cancel frees the buffer\n");
}

// frames arrive at any SPI transaction boundary, at most one per boundary: on the wire two frames
// are at least 100 microseconds apart, longer than one transaction
static uint32_t rng = 12345;
static uint32_t rnd(void) { rng = rng * 1664525u + 1013904223u; return rng >> 8; }
static uint32_t seq, burst_pct;
static void random_arrival(void) {
  if (rnd() % 100 < burst_pct) {
    rf_frame_t f = frame(seq & 0x7FF, false, false, 8, (uint8_t)seq);
    f.data[0] = (uint8_t)(seq >> 16); f.data[1] = (uint8_t)(seq >> 8); f.data[2] = (uint8_t)seq;
    int before = rx_overflowed;
    model_rx(&f);
    if (rx_overflowed == before) seq++;  // a dropped frame is retried as the same number
  }
}

static void test_rx_order(uint32_t pct) {
  burst_pct = pct; seq = 0; n_got = 0; n_overrun = 0; rx_overflowed = 0;
  after_xfer = random_arrival;
  for (int i = 0; i < 20000; i++) {
    random_arrival();
    if (model_int_low()) mcp_service();
  }
  after_xfer = NULL;
  while (model_int_low()) mcp_service();
  assert((uint32_t)n_got == seq);
  for (int i = 0; i < n_got; i++) {
    uint32_t s = ((uint32_t)got[i].data[0] << 16) | ((uint32_t)got[i].data[1] << 8) | got[i].data[2];
    assert(s == (uint32_t)i);  // every accepted frame delivered once, in arrival order
  }
  assert((rx_overflowed > 0) == (n_overrun > 0));
  printf("PASS receive order, arrival chance %u %% per SPI transaction: %d frames in order, %d dropped by the chip, %d overruns reported\n",
         pct, n_got, rx_overflowed, n_overrun);
}

int main(void) {
  test_init();
  test_formats();
  test_tx_chain_and_abort();
  test_rx_order(5);
  test_rx_order(30);
  test_rx_order(70);
  return 0;
}
