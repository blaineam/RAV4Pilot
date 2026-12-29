// Radar filter for the Autosport Labs ESP32-CAN-X2. All the work is in board.c.
extern "C" void rfx2_start(void);

void setup() {
  rfx2_start();
}

void loop() {
  vTaskDelay(portMAX_DELAY);
}
