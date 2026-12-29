// Bench test of the ESP32-CAN-X2 hardware, run with CAN1 wired to CAN2 (high to high, low to low).
// Uses the same pins, bit timing and MCP2515 driver as the radar filter, without its rules:
// with the two ports joined, the filter would pass every frame round in a circle.
#include <stdarg.h>
#include <stdio.h>
#include <string.h>

#include "driver/gpio.h"
#include "driver/spi_master.h"
#include "driver/twai.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/task.h"

#include "mcp2515.h"

#define PIN_CAN1_RX GPIO_NUM_6
#define PIN_CAN1_TX GPIO_NUM_7
#define PIN_MCP_CS GPIO_NUM_10
#define PIN_MCP_MOSI GPIO_NUM_11
#define PIN_MCP_SCK GPIO_NUM_12
#define PIN_MCP_MISO GPIO_NUM_13
#define PIN_MCP_INT GPIO_NUM_3
#define MCP_SPI_HZ 8000000

#define SINGLE_FRAMES 500U
#define BURST_FRAMES 16U     // the car-side send queue holds 16
#define BURSTS 50U
#define FRAME_TIMEOUT_US 50000
#define GIVE_UP_AFTER 5U     // misses in a row before a step stops

void bench_log(const char *line);

static spi_device_handle_t g_spi;

#define RXQ 64U
static rf_frame_t g_rx[RXQ];
static volatile uint32_t g_rx_head;
static uint32_t g_rx_tail;
static bool g_tx_done;
static uint32_t g_overruns;

static void logf_(const char *fmt, ...) {
  char line[160];
  va_list ap;
  va_start(ap, fmt);
  (void)vsnprintf(line, sizeof(line), fmt, ap);
  va_end(ap);
  bench_log(line);
}

// ***** MCP2515 glue *****

void mcp_spi_xfer(const uint8_t *tx, uint8_t *rx, size_t len) {
  spi_transaction_t t;
  memset(&t, 0, sizeof(t));
  t.length = 8U * len;
  t.tx_buffer = tx;
  t.rx_buffer = rx;
  if (spi_device_polling_transmit(g_spi, &t) != ESP_OK) {
    memset(rx, 0, len);
  }
}

void mcp_delay_ms(uint32_t ms) {
  vTaskDelay(pdMS_TO_TICKS(ms));
}

void mcp_on_rx(const rf_frame_t *f) {
  g_rx[g_rx_head % RXQ] = *f;
  g_rx_head++;
}

void mcp_on_tx_done(void) {
  g_tx_done = true;
}

void mcp_on_overrun(void) {
  g_overruns++;
}

// ***** helpers *****

static int64_t now_us(void) {
  return esp_timer_get_time();
}

// A different frame for every n: standard and extended identifiers, every length
static void make_frame(uint32_t n, rf_frame_t *f) {
  memset(f, 0, sizeof(*f));
  f->extended = (n % 5U) == 4U;
  f->id = f->extended ? (0x18DA0000UL | (n * 2654435761UL & 0xFFFFU)) : ((n * 37U + 0x101U) & 0x7FFU);
  f->len = (uint8_t)((n % 4U == 3U) ? (n % 9U) : 8U);
  for (uint8_t i = 0U; i < f->len; i++) {
    f->data[i] = (uint8_t)(n * 7U + i * 31U + (n >> 3));
  }
}

static bool same(const rf_frame_t *a, const rf_frame_t *b) {
  return (a->id == b->id) && (a->extended == b->extended) && (a->rtr == b->rtr) && (a->len == b->len) &&
         (memcmp(a->data, b->data, a->len) == 0);
}

static void to_twai(const rf_frame_t *f, twai_message_t *m) {
  memset(m, 0, sizeof(*m));
  m->identifier = f->id;
  m->extd = f->extended ? 1U : 0U;
  m->data_length_code = f->len;
  memcpy(m->data, f->data, 8U);
}

static void from_twai(const twai_message_t *m, rf_frame_t *f) {
  memset(f, 0, sizeof(*f));
  f->id = m->identifier;
  f->extended = m->extd != 0U;
  f->rtr = m->rtr != 0U;
  f->len = (uint8_t)((m->data_length_code > 8U) ? 8U : m->data_length_code);
  memcpy(f->data, m->data, f->len);
}

// Waits for the next frame received by the MCP2515, polling it as fast as SPI allows
static bool mcp_next(rf_frame_t *out, int64_t timeout_us) {
  const int64_t until = now_us() + timeout_us;
  for (;;) {
    if (g_rx_tail != g_rx_head) {
      *out = g_rx[g_rx_tail % RXQ];
      g_rx_tail++;
      return true;
    }
    if (now_us() > until) {
      return false;
    }
    mcp_service();
  }
}

static void drain(void) {
  twai_message_t m;
  while (twai_receive(&m, 0) == ESP_OK) {
  }
  for (int i = 0; i < 4; i++) {
    mcp_service();
  }
  g_rx_tail = g_rx_head;
  g_tx_done = false;
}

// Puts the car-side controller back on the bus after a failed step
static void twai_restart(void) {
  twai_status_info_t st;
  if ((twai_get_status_info(&st) == ESP_OK) && (st.state == TWAI_STATE_BUS_OFF)) {
    (void)twai_initiate_recovery();
    vTaskDelay(pdMS_TO_TICKS(300));
  }
  (void)twai_stop();
  (void)twai_start();
}

// ***** steps *****

static bool step_can1_to_can2(void) {
  uint32_t bad = 0U, missing = 0U, row = 0U;
  int64_t worst = 0;
  for (uint32_t n = 0U; n < SINGLE_FRAMES; n++) {
    rf_frame_t want, got;
    twai_message_t m;
    make_frame(n, &want);
    to_twai(&want, &m);
    const int64_t t0 = now_us();
    if ((twai_transmit(&m, pdMS_TO_TICKS(20)) != ESP_OK) || !mcp_next(&got, FRAME_TIMEOUT_US)) {
      missing++;
      if (++row >= GIVE_UP_AFTER) {
        break;
      }
      twai_restart();
      continue;
    }
    row = 0U;
    const int64_t dt = now_us() - t0;
    worst = (dt > worst) ? dt : worst;
    bad += same(&want, &got) ? 0U : 1U;
  }
  const bool ok = (bad == 0U) && (missing == 0U);
  logf_("%s  CAN1 -> CAN2: %u frames, %u missing, %u wrong, slowest %lld us",
        ok ? "PASS" : "FAIL", (unsigned)SINGLE_FRAMES, (unsigned)missing, (unsigned)bad, (long long)worst);
  return ok;
}

static bool step_can2_to_can1(void) {
  uint32_t bad = 0U, missing = 0U, unsent = 0U, row = 0U;
  for (uint32_t n = 0U; n < SINGLE_FRAMES; n++) {
    rf_frame_t want, got;
    twai_message_t m;
    make_frame(n + 1000U, &want);
    g_tx_done = false;
    if (!mcp_send(&want)) {
      unsent++;
      mcp_abort();
      continue;
    }
    if (twai_receive(&m, pdMS_TO_TICKS(50)) != ESP_OK) {
      missing++;
      mcp_abort();
      if (++row >= GIVE_UP_AFTER) {
        break;
      }
      continue;
    }
    row = 0U;
    from_twai(&m, &got);
    bad += same(&want, &got) ? 0U : 1U;
    // the chip must also report that the frame went out
    const int64_t until = now_us() + FRAME_TIMEOUT_US;
    while (!g_tx_done && (now_us() < until)) {
      mcp_service();
    }
    if (!g_tx_done) {
      unsent++;
      mcp_abort();
    }
  }
  const bool ok = (bad == 0U) && (missing == 0U) && (unsent == 0U);
  logf_("%s  CAN2 -> CAN1: %u frames, %u missing, %u wrong, %u without a sent report",
        ok ? "PASS" : "FAIL", (unsigned)SINGLE_FRAMES, (unsigned)missing, (unsigned)bad, (unsigned)unsent);
  return ok;
}

// The car side can hand the radar side frames back to back. The MCP2515 holds only two
static bool step_burst(void) {
  uint32_t bad = 0U, missing = 0U;
  const uint32_t overruns0 = g_overruns;
  for (uint32_t b = 0U; (b < BURSTS) && (missing < GIVE_UP_AFTER); b++) {
    for (uint32_t i = 0U; i < BURST_FRAMES; i++) {
      rf_frame_t f;
      twai_message_t m;
      make_frame(5000U + b * BURST_FRAMES + i, &f);
      to_twai(&f, &m);
      // filling the queue faster than the wire empties it: service the receiver while waiting
      while (twai_transmit(&m, 0) != ESP_OK) {
        mcp_service();
      }
    }
    for (uint32_t i = 0U; i < BURST_FRAMES; i++) {
      rf_frame_t want, got;
      make_frame(5000U + b * BURST_FRAMES + i, &want);
      if (!mcp_next(&got, FRAME_TIMEOUT_US)) {
        missing++;
        break;
      }
      bad += same(&want, &got) ? 0U : 1U;
    }
    drain();
  }
  const uint32_t overruns = g_overruns - overruns0;
  const bool ok = (bad == 0U) && (missing == 0U) && (overruns == 0U);
  logf_("%s  bursts CAN1 -> CAN2: %u x %u frames, %u bursts cut short, %u out of order or wrong, %u overruns",
        ok ? "PASS" : "FAIL", (unsigned)BURSTS, (unsigned)BURST_FRAMES, (unsigned)missing, (unsigned)bad,
        (unsigned)overruns);
  return ok;
}

// ***** entry points *****

void bench_setup(void) {
  twai_general_config_t g = TWAI_GENERAL_CONFIG_DEFAULT(PIN_CAN1_TX, PIN_CAN1_RX, TWAI_MODE_NORMAL);
  g.rx_queue_len = 128;
  g.tx_queue_len = 16;
  g.alerts_enabled = TWAI_ALERT_NONE;
  twai_timing_config_t t = TWAI_TIMING_CONFIG_500KBITS();
  twai_filter_config_t f = TWAI_FILTER_CONFIG_ACCEPT_ALL();
  ESP_ERROR_CHECK(twai_driver_install(&g, &t, &f));
  ESP_ERROR_CHECK(twai_start());

  spi_bus_config_t bus = {
    .mosi_io_num = PIN_MCP_MOSI, .miso_io_num = PIN_MCP_MISO, .sclk_io_num = PIN_MCP_SCK,
    .quadwp_io_num = -1, .quadhd_io_num = -1,
  };
  ESP_ERROR_CHECK(spi_bus_initialize(SPI2_HOST, &bus, SPI_DMA_DISABLED));
  spi_device_interface_config_t dev = {
    .clock_speed_hz = MCP_SPI_HZ, .mode = 0, .spics_io_num = PIN_MCP_CS, .queue_size = 1,
  };
  ESP_ERROR_CHECK(spi_bus_add_device(SPI2_HOST, &dev, &g_spi));
  ESP_ERROR_CHECK(spi_device_acquire_bus(g_spi, portMAX_DELAY));

  gpio_config_t irq = {.pin_bit_mask = 1ULL << PIN_MCP_INT, .mode = GPIO_MODE_INPUT, .pull_up_en = GPIO_PULLUP_ENABLE};
  (void)gpio_config(&irq);
}

bool bench_run(void) {
  bench_log("");
  bench_log("ESP32-CAN-X2 bench test (CAN1 wired to CAN2)");
  twai_restart();

  if (!mcp_init()) {
    bench_log("FAIL  radar-side chip (MCP2515) does not answer on SPI");
    bench_log("BENCH FAIL");
    return false;
  }
  bench_log("PASS  radar-side chip answers on SPI");

  // the interrupt line: high while idle, low once a frame is waiting
  const bool int_idle = gpio_get_level(PIN_MCP_INT) == 1;

  mcp_request_normal();
  bool normal = false;
  for (int i = 0; (i < 100) && !normal; i++) {
    vTaskDelay(1);
    normal = mcp_is_normal();
  }
  if (!normal) {
    bench_log("FAIL  radar-side chip did not join the bus (CAN2 high or low stuck?)");
    bench_log("BENCH FAIL");
    return false;
  }
  bench_log("PASS  radar-side chip joined the bus");
  drain();

  // one frame, left unread, to see the interrupt line go low
  rf_frame_t probe;
  twai_message_t pm;
  make_frame(9999U, &probe);
  to_twai(&probe, &pm);
  (void)twai_transmit(&pm, pdMS_TO_TICKS(20));
  vTaskDelay(pdMS_TO_TICKS(5));
  const bool int_low = gpio_get_level(PIN_MCP_INT) == 0;
  const bool int_ok = int_idle && int_low;
  logf_("%s  interrupt line (idle %s, frame waiting %s)", int_ok ? "PASS" : "FAIL",
        int_idle ? "high" : "LOW", int_low ? "low" : "HIGH");
  if (!int_low) {
    bench_log("      no frame crossed from CAN1 to CAN2: check the two wires between X1 and X2");
  }
  drain();

  bool ok = int_ok;
  ok = step_can1_to_can2() && ok;
  drain();
  ok = step_can2_to_can1() && ok;
  drain();
  ok = step_burst() && ok;
  drain();

  bench_log(ok ? "BENCH PASS" : "BENCH FAIL");
  return ok;
}
