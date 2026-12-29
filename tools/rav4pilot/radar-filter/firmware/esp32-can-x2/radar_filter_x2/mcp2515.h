// Minimal MCP2515 driver for the radar filter: 500 kbit/s with a 16 MHz crystal, receive everything,
// send one frame at a time so that frames leave in the order given.
// No hardware dependencies: the board provides the SPI transfer and receives the events.
#ifndef MCP2515_H
#define MCP2515_H

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#include "radar_filter.h"

// ***** provided by the board *****

// One SPI transaction with chip select held for all len bytes. rx receives what the chip sent
void mcp_spi_xfer(const uint8_t *tx, uint8_t *rx, size_t len);
void mcp_delay_ms(uint32_t ms);
// Events, called from inside mcp_service
void mcp_on_rx(const rf_frame_t *f);
void mcp_on_tx_done(void);
void mcp_on_overrun(void);

// ***** driver *****

// Resets and configures the chip and leaves it listen-only. False when the chip does not answer
bool mcp_init(void);
// Asks the chip to take part in the bus. It does once the bus has been idle for a moment
void mcp_request_normal(void);
bool mcp_is_normal(void);
// Starts sending f. False while the previous frame is still going out
bool mcp_send(const rf_frame_t *f);
// Cancels the frame being sent
void mcp_abort(void);
// Handles everything the chip has pending. Call when its interrupt line is low
void mcp_service(void);

#endif
