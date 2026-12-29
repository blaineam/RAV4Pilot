// Bench test for the Autosport Labs ESP32-CAN-X2. This is NOT the radar filter.
// It checks the board's own hardware with CAN1 wired to CAN2: both controllers, both transceivers,
// the pins and the bit timing the radar filter relies on. All the work is in bench.c.
extern "C" void bench_setup(void);
extern "C" bool bench_run(void);
extern "C" void bench_log(const char *line);

void bench_log(const char *line) {
  Serial.println(line);
}

void setup() {
  Serial.begin(115200);
  pinMode(2, OUTPUT);
  delay(2000);  // time for the computer to open the port
  bench_setup();
}

void loop() {
  const bool ok = bench_run();
  // light pin: held high = pass, fast blink = fail. Go by the printed report. Then the test runs again
  for (int i = 0; i < 40; i++) {
    digitalWrite(2, (ok || (i & 1)) ? HIGH : LOW);
    delay(100);
  }
}
