// Radar filter board layer for the Autosport Labs ESP32-CAN-X2.
//
//   CAN1, the ESP32's own controller (receive GPIO6, send GPIO7)  -> the car
//   CAN2, the MCP2515 on SPI (16 MHz crystal)                     -> the radar
//
// The car side carries about ten times the traffic of the radar side, so it gets the controller with
// the deep receive queue. Both run at 500 kbit/s.
//
// The radar side only listens until it has received valid frames. A wrong assumption about that
// chip's crystal would therefore send nothing to the radar.
//
// Security: the firmware has no way in other than a USB cable. It starts no radio (the build fails
// if any Wi-Fi, Bluetooth, network or update-over-the-air code is linked in), opens no serial
// console, and treats no CAN frame as a command: frames are only passed on or dropped by the rules
// in radar_filter.h. The status report on the car side is send-only.
//
// Three tasks share one lock, and every call into the bridge is made while holding it.
#include <string.h>

#include "driver/gpio.h"
#include "driver/spi_master.h"
#include "driver/twai.h"
#include "esp_system.h"
#include "esp_task_wdt.h"
#include "esp_timer.h"
#include "freertos/FreeRTOS.h"
#include "freertos/semphr.h"
#include "freertos/task.h"

#include "bridge.h"
#include "mcp2515.h"

#define PIN_CAN1_RX GPIO_NUM_6
#define PIN_CAN1_TX GPIO_NUM_7
#define PIN_MCP_CS GPIO_NUM_10
#define PIN_MCP_MOSI GPIO_NUM_11
#define PIN_MCP_SCK GPIO_NUM_12
#define PIN_MCP_MISO GPIO_NUM_13
#define PIN_MCP_INT GPIO_NUM_3
#define PIN_LED GPIO_NUM_2

#define MCP_SPI_HZ 8000000   // the chip allows 10 MHz
#define HEARD_FRAMES 4U      // valid frames to receive from the radar before the radar side may send
#define TASK_PRIORITY (configMAX_PRIORITIES - 3)
#define TASK_STACK 4096
#define TASK_CORE 1
#define WATCHDOG_MS 500
#define FW_VERSION 2U          // reported in the status frame

enum { RADAR_NO_CHIP, RADAR_LISTEN, RADAR_GOING_NORMAL, RADAR_UP };

static SemaphoreHandle_t g_lock;
static br_state_t g_bridge;
static spi_device_handle_t g_spi;
static TaskHandle_t g_mcp_task;

static uint8_t g_radar = RADAR_NO_CHIP;
static uint8_t g_heard;
static uint32_t g_car_pending;  // frames handed to the car-side driver and not yet sent
static uint32_t g_car_lost;

static uint32_t now_us(void) {
  return (uint32_t)esp_timer_get_time();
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
  if (g_radar == RADAR_UP) {
    br_on_rx(&g_bridge, BR_RADAR, now_us(), f);
  } else if (g_radar == RADAR_LISTEN) {
    // an unacknowledged radar repeats one frame over and over. These are not passed on
    g_heard++;
    if (g_heard >= HEARD_FRAMES) {
      mcp_request_normal();
      g_radar = RADAR_GOING_NORMAL;
    }
  }
}

void mcp_on_tx_done(void) {
  br_on_tx_done(&g_bridge, BR_RADAR, now_us());
}

void mcp_on_overrun(void) {
  if (g_radar == RADAR_UP) {
    br_on_rx_overrun(&g_bridge, BR_RADAR, now_us());
  }
}

// ***** hardware calls from the bridge *****

bool br_hw_send(uint8_t port, const rf_frame_t *f) {
  if (port == BR_RADAR) {
    return (g_radar == RADAR_UP) && mcp_send(f);
  }

  twai_message_t m;
  memset(&m, 0, sizeof(m));
  m.identifier = f->id;
  m.extd = f->extended ? 1U : 0U;
  m.rtr = f->rtr ? 1U : 0U;
  m.data_length_code = f->len;
  memcpy(m.data, f->data, 8U);
  if (twai_transmit(&m, 0) != ESP_OK) {
    return false;
  }
  g_car_pending++;
  return true;
}

void br_hw_abort(uint8_t port) {
  if (port == BR_RADAR) {
    if (g_radar == RADAR_UP) {
      mcp_abort();
    }
  } else {
    // stopping drops the queued frames and the one on the wire
    (void)twai_stop();
    (void)twai_start();
    g_car_pending = 0U;
  }
}

// ***** car side *****

// call with the lock held
static void car_poll(void) {
  twai_status_info_t st;
  if (twai_get_status_info(&st) != ESP_OK) {
    return;
  }
  if (st.state == TWAI_STATE_BUS_OFF) {
    (void)twai_initiate_recovery();
    g_car_pending = 0U;
    return;
  }
  if (st.state == TWAI_STATE_STOPPED) {
    (void)twai_start();
    g_car_pending = 0U;
    return;
  }
  if (st.state != TWAI_STATE_RUNNING) {
    return;
  }

  uint32_t lost = st.rx_missed_count + st.rx_overrun_count;
  if (lost != g_car_lost) {
    g_car_lost = lost;
    br_on_rx_overrun(&g_bridge, BR_CAR, now_us());
  }

  if (st.msgs_to_tx < g_car_pending) {
    // settle the count first: each completion may send again and raise it
    uint32_t done = g_car_pending - st.msgs_to_tx;
    g_car_pending = st.msgs_to_tx;
    while (done-- > 0U) {
      br_on_tx_done(&g_bridge, BR_CAR, now_us());
    }
  }
}

static void car_rx_task(void *arg) {
  (void)arg;
  for (;;) {
    twai_message_t m;
    if (twai_receive(&m, portMAX_DELAY) != ESP_OK) {
      vTaskDelay(1);
      continue;
    }
    xSemaphoreTake(g_lock, portMAX_DELAY);
    do {
      rf_frame_t f;
      f.id = m.identifier;
      f.extended = m.extd != 0U;
      f.rtr = m.rtr != 0U;
      f.len = (uint8_t)((m.data_length_code > 8U) ? 8U : m.data_length_code);
      memcpy(f.data, m.data, 8U);
      br_on_rx(&g_bridge, BR_CAR, now_us(), &f);
    } while (twai_receive(&m, 0) == ESP_OK);
    car_poll();
    xSemaphoreGive(g_lock);
  }
}

// ***** radar side *****

static void IRAM_ATTR mcp_isr(void *arg) {
  (void)arg;
  BaseType_t woken = pdFALSE;
  vTaskNotifyGiveFromISR(g_mcp_task, &woken);
  portYIELD_FROM_ISR(woken);
}

static void mcp_task(void *arg) {
  (void)arg;
  for (;;) {
    // the interrupt wakes this at once. The one-tick timeout covers an edge missed while busy
    (void)ulTaskNotifyTake(pdTRUE, 1);
    if (gpio_get_level(PIN_MCP_INT) == 0) {
      xSemaphoreTake(g_lock, portMAX_DELAY);
      mcp_service();
      xSemaphoreGive(g_lock);
    }
  }
}

// ***** every millisecond *****

static void tick_task(void *arg) {
  (void)arg;
  (void)esp_task_wdt_add(NULL);
  TickType_t last = xTaskGetTickCount();
  uint32_t ticks = 0U;
  for (;;) {
    vTaskDelayUntil(&last, 1);
    ticks++;

    xSemaphoreTake(g_lock, portMAX_DELAY);
    car_poll();
    if ((g_radar == RADAR_GOING_NORMAL) && mcp_is_normal()) {
      g_radar = RADAR_UP;
    }
    br_diag_set_radar_link(&g_bridge, (g_radar == RADAR_UP) ? 1U : 0U);
    br_tick(&g_bridge, now_us());
    uint8_t radar = g_radar;
    xSemaphoreGive(g_lock);

    // light pin: held high once the radar side has joined, slow blink while waiting to hear the radar,
    // fast blink when the radar-side chip does not answer. On the board tried, high turned the blue
    // light OFF, so "both sides joined" looks dark. It stays that way even if the radar goes silent later
    uint32_t blink = (radar == RADAR_NO_CHIP) ? 0x40U : 0x200U;
    gpio_set_level(PIN_LED, ((radar == RADAR_UP) || ((ticks & blink) != 0U)) ? 1 : 0);
    // a task stuck with the lock stops this loop, and the watchdog restarts the board
    (void)esp_task_wdt_reset();
  }
}

// ***** start-up *****

void rfx2_start(void) {
  gpio_config_t led = {.pin_bit_mask = 1ULL << PIN_LED, .mode = GPIO_MODE_OUTPUT};
  (void)gpio_config(&led);

  esp_task_wdt_config_t wdt = {.timeout_ms = WATCHDOG_MS, .idle_core_mask = 0U, .trigger_panic = true};
  (void)esp_task_wdt_reconfigure(&wdt);

  g_lock = xSemaphoreCreateMutex();
  br_init(&g_bridge, now_us());
  br_diag_enable(&g_bridge, now_us(), FW_VERSION, (uint8_t)esp_reset_reason());

  // car side: takes part in the bus from the start
  twai_general_config_t g = TWAI_GENERAL_CONFIG_DEFAULT(PIN_CAN1_TX, PIN_CAN1_RX, TWAI_MODE_NORMAL);
  g.rx_queue_len = 128;
  g.tx_queue_len = 16;
  g.alerts_enabled = TWAI_ALERT_NONE;
  twai_timing_config_t t = TWAI_TIMING_CONFIG_500KBITS();
  twai_filter_config_t f = TWAI_FILTER_CONFIG_ACCEPT_ALL();
  ESP_ERROR_CHECK(twai_driver_install(&g, &t, &f));
  ESP_ERROR_CHECK(twai_start());

  // radar side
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

  // The car side and the heartbeat run from here on. Until the radar-side chip is set up, nothing
  // else uses the SPI bus, so it is safe to set it up from this task. Keep trying if it does not answer
  xTaskCreatePinnedToCore(car_rx_task, "car_rx", TASK_STACK, NULL, TASK_PRIORITY, NULL, TASK_CORE);
  xTaskCreatePinnedToCore(tick_task, "tick", TASK_STACK, NULL, TASK_PRIORITY, NULL, TASK_CORE);
  while (!mcp_init()) {
    vTaskDelay(pdMS_TO_TICKS(100));
  }

  xTaskCreatePinnedToCore(mcp_task, "mcp", TASK_STACK, NULL, TASK_PRIORITY, &g_mcp_task, TASK_CORE);
  gpio_config_t irq = {
    .pin_bit_mask = 1ULL << PIN_MCP_INT, .mode = GPIO_MODE_INPUT,
    .pull_up_en = GPIO_PULLUP_ENABLE, .intr_type = GPIO_INTR_NEGEDGE,
  };
  (void)gpio_config(&irq);
  (void)gpio_install_isr_service(0);
  ESP_ERROR_CHECK(gpio_isr_handler_add(PIN_MCP_INT, mcp_isr, NULL));

  xSemaphoreTake(g_lock, portMAX_DELAY);
  g_radar = RADAR_LISTEN;
  xSemaphoreGive(g_lock);
}
