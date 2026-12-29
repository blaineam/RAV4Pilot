#include "mcp2515.h"

#include <string.h>

// SPI instructions
#define CMD_RESET 0xC0U
#define CMD_READ 0x03U
#define CMD_WRITE 0x02U
#define CMD_BIT_MODIFY 0x05U
#define CMD_LOAD_TXB0 0x40U
#define CMD_RTS_TXB0 0x81U
#define CMD_READ_RXB0 0x90U
#define CMD_READ_RXB1 0x94U

// registers
#define REG_RXM0SIDH 0x20U
#define REG_CNF3 0x28U
#define REG_CANINTE 0x2BU
#define REG_CANINTF 0x2CU
#define REG_EFLG 0x2DU
#define REG_CANSTAT 0x0EU
#define REG_CANCTRL 0x0FU
#define REG_TXB0CTRL 0x30U
#define REG_RXB0CTRL 0x60U
#define REG_RXB1CTRL 0x70U

#define MODE_MASK 0xE0U
#define MODE_NORMAL 0x00U
#define MODE_LISTEN 0x60U
#define MODE_CONFIG 0x80U

#define INT_RX0 0x01U
#define INT_RX1 0x02U
#define INT_TX0 0x04U
#define INT_ERR 0x20U

#define EFLG_RX_OVERRUN 0xC0U  // RX0OVR | RX1OVR
#define TXB_TXREQ 0x08U
#define RXB0_ROLLOVER 0x04U

// 16 MHz crystal, 500 kbit/s: 125 ns quanta, 16 per bit (1 sync + 5 propagation + 7 + 3),
// sample point 81 %, resynchronisation jump 2
#define CNF1_VALUE 0x40U
#define CNF2_VALUE 0xB4U
#define CNF3_VALUE 0x02U

static bool g_tx_busy;

static uint8_t read_reg(uint8_t reg) {
  uint8_t tx[3] = {CMD_READ, reg, 0U};
  uint8_t rx[3];
  mcp_spi_xfer(tx, rx, sizeof(tx));
  return rx[2];
}

static void write_reg(uint8_t reg, uint8_t value) {
  uint8_t tx[3] = {CMD_WRITE, reg, value};
  uint8_t rx[3];
  mcp_spi_xfer(tx, rx, sizeof(tx));
}

static void bit_modify(uint8_t reg, uint8_t mask, uint8_t value) {
  uint8_t tx[4] = {CMD_BIT_MODIFY, reg, mask, value};
  uint8_t rx[4];
  mcp_spi_xfer(tx, rx, sizeof(tx));
}

bool mcp_init(void) {
  uint8_t cmd = CMD_RESET;
  uint8_t dummy;
  mcp_spi_xfer(&cmd, &dummy, 1U);
  mcp_delay_ms(10U);
  g_tx_busy = false;

  // after a reset the chip is in configuration mode. Anything else means it is not answering
  if ((read_reg(REG_CANSTAT) & MODE_MASK) != MODE_CONFIG) {
    return false;
  }

  // CNF3, CNF2, CNF1 sit next to each other
  uint8_t cnf[5] = {CMD_WRITE, REG_CNF3, CNF3_VALUE, CNF2_VALUE, CNF1_VALUE};
  uint8_t rx[10];
  mcp_spi_xfer(cnf, rx, sizeof(cnf));
  if (read_reg(REG_CNF3 + 1U) != CNF2_VALUE) {
    return false;
  }

  // both masks zero: every frame matches. A frame that finds buffer 0 full goes to buffer 1
  uint8_t masks[10] = {CMD_WRITE, REG_RXM0SIDH, 0U, 0U, 0U, 0U, 0U, 0U, 0U, 0U};
  mcp_spi_xfer(masks, rx, sizeof(masks));
  write_reg(REG_RXB0CTRL, RXB0_ROLLOVER);
  write_reg(REG_RXB1CTRL, 0U);

  write_reg(REG_CANINTF, 0U);
  write_reg(REG_CANINTE, INT_RX0 | INT_RX1 | INT_TX0 | INT_ERR);

  // listen-only, clock output off
  write_reg(REG_CANCTRL, MODE_LISTEN);
  return true;
}

void mcp_request_normal(void) {
  bit_modify(REG_CANCTRL, MODE_MASK, MODE_NORMAL);
}

bool mcp_is_normal(void) {
  return (read_reg(REG_CANSTAT) & MODE_MASK) == MODE_NORMAL;
}

bool mcp_send(const rf_frame_t *f) {
  if (g_tx_busy) {
    return false;
  }

  uint8_t tx[14];
  uint8_t rx[14];
  tx[0] = CMD_LOAD_TXB0;
  if (f->extended) {
    tx[1] = (uint8_t)(f->id >> 21);
    tx[2] = (uint8_t)(((f->id >> 13) & 0xE0U) | 0x08U | ((f->id >> 16) & 0x03U));
    tx[3] = (uint8_t)(f->id >> 8);
    tx[4] = (uint8_t)f->id;
  } else {
    tx[1] = (uint8_t)(f->id >> 3);
    tx[2] = (uint8_t)((f->id & 0x07U) << 5);
    tx[3] = 0U;
    tx[4] = 0U;
  }
  tx[5] = (uint8_t)((f->len & 0x0FU) | (f->rtr ? 0x40U : 0U));
  memcpy(&tx[6], f->data, 8U);
  mcp_spi_xfer(tx, rx, sizeof(tx));

  uint8_t rts = CMD_RTS_TXB0;
  mcp_spi_xfer(&rts, rx, 1U);
  g_tx_busy = true;
  return true;
}

void mcp_abort(void) {
  bit_modify(REG_TXB0CTRL, TXB_TXREQ, 0U);
  g_tx_busy = false;
}

// Reading a receive buffer with this instruction also clears its interrupt flag
static void read_rx(uint8_t cmd) {
  uint8_t tx[14] = {cmd};
  uint8_t rx[14];
  mcp_spi_xfer(tx, rx, sizeof(tx));

  const uint8_t sidh = rx[1];
  const uint8_t sidl = rx[2];
  const uint8_t dlc = rx[5];
  rf_frame_t f;
  f.extended = (sidl & 0x08U) != 0U;
  if (f.extended) {
    f.id = ((uint32_t)sidh << 21) | ((uint32_t)(sidl & 0xE0U) << 13) | ((uint32_t)(sidl & 0x03U) << 16) |
           ((uint32_t)rx[3] << 8) | rx[4];
    f.rtr = (dlc & 0x40U) != 0U;
  } else {
    f.id = ((uint32_t)sidh << 3) | (sidl >> 5);
    f.rtr = (sidl & 0x10U) != 0U;
  }
  f.len = (uint8_t)(((dlc & 0x0FU) > 8U) ? 8U : (dlc & 0x0FU));
  memcpy(f.data, &rx[6], 8U);
  mcp_on_rx(&f);
}

void mcp_service(void) {
  // bounded, so that a stuck flag cannot hold the caller forever
  for (uint8_t pass = 0U; pass < 16U; pass++) {
    uint8_t tx[4] = {CMD_READ, REG_CANINTF, 0U, 0U};
    uint8_t rx[4];
    mcp_spi_xfer(tx, rx, sizeof(tx));
    uint8_t flags = rx[2];
    const uint8_t eflg = rx[3];
    if ((flags & (INT_RX0 | INT_RX1 | INT_TX0 | INT_ERR)) == 0U) {
      break;
    }

    // Order of arrival: a frame lands in buffer 1 only while buffer 0 is full. So buffer 0 is read
    // first, and buffer 1 is checked again right after, before buffer 0 can be read a second time
    if ((flags & INT_RX0) != 0U) {
      read_rx(CMD_READ_RXB0);
      flags = (uint8_t)((flags & ~(INT_RX0 | INT_RX1)) | (read_reg(REG_CANINTF) & INT_RX1));
    }
    if ((flags & INT_RX1) != 0U) {
      read_rx(CMD_READ_RXB1);
    }

    if ((flags & INT_ERR) != 0U) {
      if ((eflg & EFLG_RX_OVERRUN) != 0U) {
        bit_modify(REG_EFLG, EFLG_RX_OVERRUN, 0U);
        mcp_on_overrun();
      }
      bit_modify(REG_CANINTF, INT_ERR, 0U);
    }

    if ((flags & INT_TX0) != 0U) {
      bit_modify(REG_CANINTF, INT_TX0, 0U);
      if (g_tx_busy) {
        g_tx_busy = false;
        mcp_on_tx_done();
      }
    }
  }
}
