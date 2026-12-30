# RAV4 radar filter

A small board that goes in the cable between a Toyota's front radar and the car. It lets openpilot-based software control speed while the radar stays connected. This folder has the build guide, the wiring and the firmware.

> [!CAUTION]
> **This changes the wiring of a safety system, and it has only had short tests.** The front radar feeds adaptive cruise and pre-collision braking. This adapter works in **one** car, a 2025 gasoline RAV4. We have driven it twice, about 1.2 miles in all, and openpilot controlled the car's speed through it for about 7.5 seconds. Braking for a car ahead, stopping, Toyota's own cruise and automatic emergency braking have **not** been tested with it installed.
>
> A wrong wire can destroy the radar. A failed board switches off cruise and pre-collision braking. While it is installed, drive as if the car has no automatic emergency braking. You build and use this at your own risk, with no warranty of any kind.

A printable copy is in [RAV4-Radar-Filter-Guide.pdf](RAV4-Radar-Filter-Guide.pdf).

## Before you start

### What has and hasn't been tested

| Part | State on December 30, 2026 |
|---|---|
| Board hardware | Bench test passed on one board |
| Wiring in this guide | Works in one 2025 gasoline RAV4 (front radar firmware `8821F0R03100`) |
| Parked, ignition on | One clean start of 129 seconds: every radar message we looked for reached the car, no new bus errors, no dash warning |
| Parked, with openpilot's speed control switched on | One start of 173 seconds: openpilot's `0x343` took over from the radar's without a gap, and the board held the radar's copy back |
| Radar plug pinout | Pins 1, 2, 3, 5, 6 and 8 come from Toyota's manual for the 2021 to 2025 gasoline RAV4. Pins 4 and 7 are unconfirmed |
| Voltages in steps 2 and 10 | Expected values. We have no recorded readings from our car |
| Driving | Two drives on December 29, 2026, about 1.2 miles in all, top speeds 41 and 48 mph: no dropouts after start-up and no new CAN errors |
| openpilot controlling speed through it | **Worked, but only briefly:** about 7.5 seconds at 38 to 40 mph, with very gentle speed changes. See [Driving](#driving-what-we-have-and-havent-tested) |
| Switching cruise on | The one time we did it, the car reported a **temporary cruise fault for 5 seconds**. It cleared by itself. We don't know the cause |
| Braking for a car ahead, stopping, Experimental Mode's slowing | **Not tested** |
| Driving with it on Toyota's own cruise | **Not tested** |
| Automatic emergency braking with it installed | **Not tested** |
| Long-term use: heat, cold, water, vibration | **Not tested** |
| Any other car, year, trim or hybrid | **Not tested** |

It took us four tries with the same board. The first had the power wires swapped, the second had the wrong resistor cut, and the third had a loose wire. The checks below are there to catch each of those before the car does.

### Don't build this if

- you can't lose the car, its cruise control or its emergency braking for a while
- the car is leased, under a warranty you rely on, or driven by people who won't know about the adapter
- you haven't used a multimeter for voltage, resistance and continuity before
- your car's plug doesn't match step 2 in every row
- you want something finished. This is an experiment

Changing a driver-assistance system can also affect insurance, inspection and what is legal where you live. Check that yourself.

### Stop rules

Stop, and go back to the original plug, if any of these happens:

- a meter reading is outside its range in this guide
- the bench test doesn't end in `BENCH PASS`
- a connector doesn't click in with light pressure
- a warning stays on the dash after the first start
- you are guessing which wire is which

## How it works

![The filter board sits between the car and the front radar](images/overview.svg)

The board passes every message both ways, with one exception. When openpilot sends its own cruise command (`0x343`), the board holds back the radar's copy of that command, and doesn't pass openpilot's copy to the radar. If openpilot's command stops for 150 ms, the radar's passes again.

The radar's pre-collision messages (`0x283`, `0x344`, `0x411`) are never held back by the filter's rules. That is how the code is written and how it behaves in simulation. It is not proof that emergency braking works in a car.

The radar gets its 12 V, ground and camera link straight from the car. Only its two car-bus wires go through the board. If the board fails or loses power, the car stops hearing the radar, and cruise and pre-collision braking switch off with a dash warning. The board isn't connected to the steering or to the brake pedal.

No factory wire is cut. Unplug the adapter, put the original plug back, and the wiring is stock again.

## Parts and tools

The links go to the products used in this build.

| Part | Qty | Notes |
|---|---|---|
| [Autosport Labs ESP32-CAN-X2](https://www.autosportlabs.com/product/esp32-can-x2-dual-can-bus-automotive-grade-development-board/), **Rev D** | 1 | With its two 4-pin pigtails, for X1 and X2. The firmware only fits this board |
| [Ballenger Motorsports 8-way receptacle pigtail](https://www.amazon.com/Ballenger-Motorsports-Receptacle-Compatible-90980-12519/dp/B09G3BSCS9), Toyota housing **90980-12519** | 1 | Car side: it takes the car's plug |
| [Ballenger Motorsports 8-way plug pigtail](https://www.amazon.com/Ballenger-Motorsports-Connector-Compatible-90980-12520/dp/B09G3BYX2C), Toyota housing **90980-12520** | 1 | Radar side: it plugs into the radar |
| Inline blade-fuse holder and a **2 A** fuse | 1 | Protects the wire that feeds the board |
| Joints for 7 two-wire and 2 three-wire connections | 9 | Ours are soldered. See the warning below |
| [Otdorpatio sealed box, 100 × 68 × 50 mm](https://www.amazon.com/Otdorpatio-Electrical-Waterproof-Electronic-100x68x50mm/dp/B0DX75SV6S), with cable glands | 1 | The board is 42 × 72 mm. Any sealed box this size or larger with two glands will do |

Tools: a multimeter, a USB-C **data** cable, wire strippers, a sharp hobby knife, tape and a pen for labels, cable ties, and a soldering iron in case you cut the wrong resistor.

> [!WARNING]
> **The wires on the board's own pigtails are thin.** Lever connectors (Wago 221) didn't grip ours on the bench, and in the car the red X1 wire came loose. We soldered the joints after that, before the two drives. If you use connectors, check that your wire is inside the size range printed on the connector and strip it to the length marked there. Solder joints or solder-seal sleeves hold thin wire better. Whatever you use, tug every single wire.

### The wire colors are not what you expect

**On the board's pigtails, black is 12 V and yellow is ground. Red is a data wire, not power.** Our first install had black and yellow swapped, and the board stayed dead.

| Board pin (X1 and X2) | Color on our pigtails | Signal |
|---|---|---|
| 1, the **right-hand** pin | **black** | **12 V** |
| 2 | red | CAN high |
| 3 | white | CAN low |
| 4, the left-hand pin | **yellow** | **ground** |

The board's maker warns that pigtail colors may not match its documents, so yours may differ from ours. Step 6 checks each wire with a meter. The meter wins over any color in this guide.

![The board from the parts side. X1, X2 and USB-C are along the top edge, and pin 1 is at the right of each plug](images/board.svg)

X1 goes to the **car**. X2, next to the USB-C port, goes to the **radar**.

## Step 1: Label the two Toyota pigtails

The wire side of a plug is the mirror image of its open end. The numbers never change: 1 always meets 1, and 8 always meets 8. Match numbers, never positions in a picture.

**Car side, 90980-12519**

![90980-12519 from the wire side and from the open end](images/plug-12519-car-side.svg)

**Radar side, 90980-12520**

![90980-12520 from the wire side and from the open end](images/plug-12520-radar-side.svg)

Hold each plug with its catch or latch on top. The colors in these two pictures mark the signal, not the wire. The wires on these pigtails come in any color, often all black.

1. Set the meter to beep. Touch one probe to a wire's bare end and the other to each contact until it beeps.
2. Find that contact's number on the **open end** picture and tag the wire: C1 to C8 on the car side, R1 to R8 on the radar side.
3. Check each tag against the **wire side** picture, and against any small numbers molded into the plastic. If they disagree, stop.

## Step 2: Check your own car's plug

Do this before you build anything. Other years, hybrids and trims may be wired differently, and a wrong assumption here can put 12 V into the radar's data pins.

**Getting to the radar.** It sits behind the Toyota emblem, and its plug is reached from above, behind the grille. We haven't documented the covers and clips. Work with the ignition off, the key away from the car, and a minute's wait before you touch a plug. Touch bare metal on the car first, and never touch the radar's pins. Don't loosen, lean on or move the radar or its bracket, because its aim is calibrated.

1. Unplug the car's plug from the radar. **Leave the radar unplugged for this whole step.**
2. Look into the car's plug and write down whether positions 4 and 7 have contacts.
3. Tape every loose end of the 12519 pigtail separately, then plug the car's plug into it.
4. Turn the ignition on with the engine off. Warnings on the dash are expected, because the radar is unplugged.
5. Set the meter to DC volts. Put the black probe on C1 and uncover **one** other wire at a time for the red probe. Compare:

| Wire | Expect | If not |
|---|---|---|
| C1 to bare metal on the car | 0 V, give or take 0.2 | C1 isn't ground. Stop |
| **C8**, ignition on | **+11 to +14.5 V** | Your car is wired differently. Stop |
| C8, ignition off | under 1 V | Stop |
| C2 and C3, ignition on | 1.5 to 3.5 V each | Near 12 V or 0 V: stop |
| C5 and C6, ignition on | under 5 V each | Near 12 V: stop |
| C4 and C7, if they have contacts | write it down | Near 12 V: stop |

6. Turn the ignition off and let the car go to sleep: key away, doors shut, about ten minutes. Then measure the resistance from C2 to C3. Toyota's range is **54 to 69 Ω**. If the number jumps around, the car is still awake and the reading means nothing.
   - **About 60 Ω:** the car has both of its own bus resistors. Carry on.
   - **About 120 Ω, or anything else steady:** stop. Step 5 would be wrong for your car.
7. Put the original plug back on the radar. Start the car and check that the warnings are gone.

Toyota's repair manual gives 11 to 14 V for C8 with the ignition on, under 1 V with it off, and the resistance range. We allow half a volt more. We read the voltage check on the hybrid's page. The other ranges are normal CAN bus levels, not Toyota figures.

## Step 3: Bench test the board

Test the board on a table, exactly as delivered. **Don't cut anything yet.**

![X1 red to X2 red, X1 white to X2 white, all other wires taped off](images/bench-test.svg)

1. Join X1 **red to** X2 **red**, and X1 **white to** X2 **white**. Tape the two black and two yellow ends, each on its own.
2. With USB unplugged, measure from the red joint to the white joint. **About 60 Ω** is right. About 120 Ω means a joint is open. Near 0 means they touch.
3. Install [arduino-cli](https://arduino.github.io/arduino-cli/) and the ESP32 platform. The platform takes about 6 GB of disk space.

   ```sh
   arduino-cli core update-index
   arduino-cli core install esp32:esp32@3.3.12
   ```

4. Plug in the USB cable and find the port: `ls /dev/cu.usbmodem*` on a Mac, `ls /dev/ttyACM*` on Linux. Then run the test from this folder:

   ```sh
   ./firmware/esp32-can-x2/bench.sh /dev/cu.usbmodemXXXX
   ```

If the upload can't connect, hold **Boot**, press **Reset**, release **Boot**, and run it again.

You need `PASS` on every line and **`BENCH PASS`** at the end, a few rounds in a row. Go by the printed text, not by the light.

| It says | Likely cause |
|---|---|
| `does not answer on SPI` | Board fault, or not a Rev D board. Stop |
| `did not join the bus` | CAN high and low are touching |
| `frame waiting HIGH`, frames missing | A joint is open, or red and white are crossed |
| Some frames wrong, bursts cut short | Stop. Don't use this board |

> [!IMPORTANT]
> The bench test doesn't check the power wires, and it passes even if red and white are swapped on **both** plugs. Step 6 catches that.

## Step 4: Flash the filter

```sh
./firmware/esp32-can-x2/build.sh /dev/cu.usbmodemXXXX
```

It must print `check_no_radio: PASS`. Then pull both pigtails off the board. The blue light should blink about **once a second**, which means the filter is running and waiting to hear the radar.

> [!WARNING]
> **The bench test replaces the filter.** If you ever run `bench.sh` again, run `build.sh` again before the board goes near the car. The bench program sends made-up messages and doesn't pass on the radar's.

Unplug USB. Never connect USB while the adapter is plugged into the car.

## Step 5: Cut TERM1, and only TERM1

A CAN bus needs exactly two 120 Ω resistors. The car's bus already has both of its own, so the board's resistor on the car side (TERM1) must go. The radar side becomes a new, short bus, so the board's resistor there (**TERM2**) **must stay**.

1. With nothing connected to the board but the two pigtails, measure red to white on each. **Both should read about 120 Ω.**
2. Turn the board over and find the two pairs of small pads marked TERM1 and TERM2. They are tiny and easy to mix up. Mark TERM1 with a pen.
3. Cut the thin copper trace between the two pads of **TERM1**.
4. Measure again:

| Red to white, board unpowered | Must read |
|---|---|
| **X1** (car) | Far above 120 Ω: thousands of ohms, megohms or `OL` |
| **X2** (radar) | **About 120 Ω** |

If it's the other way round, you cut the wrong one. We did that too. Bridge the cut pads with a blob of solder, check that X2 is back at about 120 Ω, then cut the other pair. Don't go on until both rows are right. Watch the unit on the meter: 0.12 kΩ is right, 0.12 MΩ is not.

## Step 6: Prove which board wire is which

Everything is unpowered: USB unplugged, no wires joined, both pigtails in the board. Set the meter to beep. The numbered holes run along both long edges of the board, as in the picture above. **SV2 hole 20** is the one next to the USB-C port, and **SV1 hole 1** is the one next to X1.

| Touch | Must beep with | Must **not** beep with |
|---|---|---|
| X1 **yellow** | SV2 hole **18** (ground) | SV2 hole 20 |
| X1 **black** | nothing: SV2 hole 20 may or may not beep | SV2 hole 18 |
| X1 **red** | SV1 hole **1** (CAN high) | SV1 hole 2 |
| X1 **white** | SV1 hole **2** (CAN low) | SV1 hole 1 |
| X2 **red** | SV1 hole **3** (CAN high) | SV1 hole 4 |
| X2 **white** | SV1 hole **4** (CAN low) | SV1 hole 3 |

- X1 black feeds the same 12 V input as SV2 hole 20, but there may be a diode in between. What matters is that yellow is ground and black isn't.
- **If your colors come out differently, go by the meter.** The wire that beeps to ground is pin 4. The wire at the other end of the plug is pin 1, 12 V. Relabel all four and use the pin numbers from here on.
- The hole functions come from the maker's header table. A few ohms instead of a clean 0 is fine.

## Step 7: Build the harness

![Harness wiring](images/harness-wiring.svg)

| # | Join | Signal |
|---|---|---|
| 1 | C8 + R8 + one lead of the fuse holder | 12 V |
| 2 | Other lead of the fuse holder + X1 pin 1 (**black**) | 12 V to the board |
| 3 | C1 + R1 + X1 pin 4 (**yellow**) | Ground |
| 4 | C3 + X1 pin 2 (**red**) | Car bus, CAN high |
| 5 | C2 + X1 pin 3 (**white**) | Car bus, CAN low |
| 6 | R3 + X2 pin 2 (**red**) | Radar side, CAN high |
| 7 | R2 + X2 pin 3 (**white**) | Radar side, CAN low |
| 8 | C5 + R5 | Camera link, straight through |
| 9 | C6 + R6 | Camera link, straight through |

- **The numbers don't match, and that's correct.** Radar pin **3** goes to board pin **2**, and radar pin **2** goes to board pin **3**.
- **X2 black and yellow** aren't used. Tape each one off on its own.
- **C4 and C7:** if your car's plug has contacts there, join C4 to R4 and C7 to R7 straight through. If not, tape those wires off. We didn't record which our car has.
- Twist C3 with C2, R3 with R2, C5 with C6, and R5 with R6, loosely along their length.
- Fit the 2 A fuse. The radar's own 12 V must not run through it.
- Tug every wire. A loose red wire on X1 cost us our third try.

## Step 8: Check the harness cold

Everything unpowered, both ends of the adapter free, fuse in. Touch the contacts in the two plugs, not the wires.

| Measure between | Expect |
|---|---|
| Car side 8 and radar side 8 | Beep |
| Car side 1 and radar side 1. Then 5 and 5, then 6 and 6 | Beep each |
| Car side 1 and board SV2 hole 18 | Beep |
| Car side 8 and board SV2 hole 18 | **No beep** |
| Car side 3 and board SV1 hole 1 | Beep |
| Car side 2 and board SV1 hole 2 | Beep |
| Radar side 3 and board SV1 hole 3 | Beep |
| Radar side 2 and board SV1 hole 4 | Beep |
| Car side 3 and radar side 3. Then 2 and 2 | No beep: the board sits between them |
| 8 and 1, on either plug | No beep |
| 8 and each of 2, 3, 5, 6. Then 1 and each of 2, 3, 5, 6 | No beep |
| 5 and 6. Then 2 and 3, on either plug | No beep |
| **Car side 2 to 3**, in ohms | Far above 120 Ω, or `OL` |
| **Radar side 2 to 3**, in ohms | **About 120 Ω** |

One wrong row means stop and find out why.

## Step 9: Box it and check again

![Box layout, glands pointing down](images/box.svg)

1. Fix the board to the floor of the box with foam tape. All joints and the fuse go inside.
2. Wrap each wire bundle with tape where it passes its gland, so that the gland closes on one round shape.
3. Tug every wire once more, then **repeat the whole table from step 8**. Packing the box can pull a wire loose. Reach the board's holes before you close the lid.

**Recommended: power it on the table first.** If you have a 12 V supply with a current limit or its own small fuse, feed the car-side plug: plus on 8, minus on 1, with the car and the radar nowhere near. Measure at the radar-side plug: 8 must read about +12 V against 1. A minus sign means reversed power. The board's orange light should be on, and the blue one should blink about once a second. We didn't do this, and it would have caught our swapped wires.

## Step 10: Powered check in the car, radar unplugged

This measures what the radar is about to get. **The radar stays unplugged.**

1. Ignition off, key away, wait a minute. Unplug the radar and plug the car's plug into the adapter's 12519.
2. Let the adapter's radar-side plug (12520) hang free, touching nothing.
3. Turn the ignition on, engine off. Black probe on radar-side **1**. Touch the red probe lightly to each contact and don't push it in. Don't let the probe bridge two contacts.

| Radar-side contact | Expect | If not |
|---|---|---|
| **8** | **+11 to +14.5 V** | Minus sign: power is reversed. Zero: open joint. Stop |
| 2 and 3 | 1.5 to 3.5 V each | Near 12 V: wiring fault. Stop |
| 5 and 6 | under 5 V each | Near 12 V: wiring fault. Stop |
| 4 and 7, if you joined them | the same as in step 2 | Stop |

The board's orange light should be on and the blue one should blink about once a second.

4. Ignition off, key away, wait a minute.

## Step 11: Connect the radar and start, parked

1. With the ignition off, touch bare metal, then plug the adapter into the radar. It goes on one way and clicks with light pressure.
2. Mount the box with the glands down, away from heat and moving parts, and where you can reach it. Leave slack, so that nothing pulls on the radar's plug.
3. Keep the car **parked**. Garage door open if the engine runs. Start it and give it two minutes.
4. After the normal start-up lamps go out, there must be **no radar, cruise or pre-collision warning**. Switch off and on three times. It must be clean every time.

If a warning stays, switch off and go to [Back to stock](#back-to-stock). Don't drive with a warning on: in our failed tries the car had no pre-collision system, and one of them put errors on the car's main data bus.

## Step 12: Read the log before you drive

A clean dash isn't enough. If you have a comma device, its full log (`rlog`) of the parked start shows what happened on the car bus (bus 0). This is what our working start looked like:

| Message on bus 0 | Our working start | Means |
|---|---|---|
| `0x2FF` | about 49 a second | The board is running and its car side works |
| `0x2FE` | 2 a second | The board's status report |
| `0x343`, `0x283`, `0x344` | all present, at the car's normal rates | The radar's messages reach the car |
| CAN error count | didn't rise | The car bus is healthy |

In a stock drive of the same car, `0x343` and `0x283` came about 33 times a second and `0x344` about 20. Compare with a log of your own car from before the install.

The status report can be decoded from the top folder of a RAV4Pilot checkout with its Python environment set up:

```sh
PYTHONPATH=. python3 tools/rav4pilot/radar-filter/firmware/tools/decode_diag.py --rlog <path to rlog>
```

- **Good:** `radar_side_up` true, `state` "no fault" from about 1.5 seconds on, reset reason "power on", `lost_to_car` 0.
- **Normal:** `lost_to_radar` counts up during the first moments. Ours lost 217 frames before the radar side joined. The counter stops at 255, so judge by `state`, not by this number.
- **Also normal:** `state` reads "no radar 0x343 passed on" while openpilot's speed control is switched on. The board is holding back the radar's copy, as it should.
- **Bad:** `state` stays on "a frame was lost", the uptime jumps back to 0, or the reset reason is "brownout" or a watchdog.

No comma log means no way to see any of this. Treat the install as unchecked.

## Driving: what we have and haven't tested

We drove it twice on December 29, 2026, in one 2025 gasoline RAV4 running RAV4Pilot with alpha longitudinal on. This is what the comma's logs show. It isn't a recommendation.

| | First drive | Second drive |
|---|---|---|
| Length | About 2.5 minutes, 0.6 miles | About 2.5 minutes, 0.6 miles |
| Top speed | 41 mph | 48 mph |
| openpilot controlling speed | About 7.5 seconds, at 38 to 40 mph | Never: cruise wasn't switched on |
| Lane centering | On for about the last 70 seconds | Off |
| Radar's `0x343` held back by the board | Yes | Yes |
| Dropouts after start-up, or new CAN errors | None | None |
| Collision warning or automatic braking | None in the log | None in the log |

- **Speed control:** openpilot asked for very gentle changes, and the car followed them closely. It ended when the driver pressed the brake.
- **A cruise fault we can't explain:** in the first drive, the car reported a temporary cruise fault (`TEMP_ACC_FAULTED`) for 5 seconds just as cruise was switched on. It cleared by itself, and cruise engaged a few seconds later. If yours doesn't clear, treat it as a warning and go back to stock.
- **Pre-collision messages:** the radar's `0x411` had the same values as in a drive before the board went in. That isn't a test of emergency braking.

**Not tested:** braking for a car ahead, stopping, Experimental Mode's slowing for lights and turns, Toyota's own cruise through the board, and automatic emergency braking.

If you decide to drive with it:

- **Start with openpilot's speed control off.** Choose a quiet road in daylight, and pull over and go back to stock at the first warning. Check the log again afterwards, because a parked test says nothing about vibration.
- **openpilot's speed control** needs software that recognizes the board by its `0x2FF` message. RAV4Pilot and StarPilot have code for this. In them it stays off until you turn on **alpha longitudinal**, whose own warning says it may disable automatic emergency braking.
- **Other software can do the opposite.** If it doesn't recognize the board, turning on alpha longitudinal may tell the radar to stop sending, which takes emergency braking away. Check what your software does before you touch that setting.
- **Never test emergency braking** by driving at anything.

## Back to stock

1. Ignition off, key away, wait a minute.
2. Unplug both ends of the adapter.
3. Push the car's original plug onto the radar until it clicks.
4. Start the car. The warnings should clear. On our car they did.
5. Turn alpha longitudinal off in your software before you drive, or it may switch the radar off now that the board is gone.

Keep a note in the car that says the adapter is fitted and how to remove it. Take it out before a service, a recall or a sale.

## The board's lights

| Orange | Blue | Means |
|---|---|---|
| Off | Off | No power |
| On | Blinks about once a second | The filter is running and hasn't heard the radar yet. Normal with the radar unplugged |
| On | **Off** | The board has heard the radar side and joined it. **On this board, dark is the running state** |
| On | Blinks fast, about 8 times a second | The board's radar-side chip doesn't answer. Board fault |

- The dark state was seen on the bench. We haven't watched the light in the car.
- **A dark blue light proves little.** It looks the same if the firmware isn't running, and it stays dark if the radar goes silent later. In our failed try with TERM2 cut, the board also reported the radar side as joined while nothing got through. Trust the log, not the light.

## Troubleshooting

These are our own failures, plus what the code says about the rest.

| What you see | What it was, or likely is | Do this |
|---|---|---|
| Warning at once. Nothing from the board on the bus (no `0x2FF` or `0x2FE`) and no radar messages | **Black and yellow swapped on X1**, so the board had no usable power. Beeping only the harness didn't catch it | Repeat step 6, then step 8 |
| Pre-collision warning, and a CAN or unknown-car error on the comma. `0x2FF` and `0x2FE` are fine, but no `0x343`, `0x283` or `0x344` | **TERM2 cut instead of TERM1**: the radar side had no resistor | Step 5. X2 must read about 120 Ω |
| Warning. The board has power, but there's no `0x2FF`, and CAN errors climb by several a second | **X1 red wire loose.** A swapped X1 red and white could look the same | Tug X1 red and white, then repeat step 8. Don't drive like this |
| Bench test: both chips pass, all frames missing | **Thin wires not gripped** by the lever connectors | Strip longer or solder. Look for about 60 Ω |
| Blue light goes dark right after flashing, on the bench | X1 and X2 are still joined together | Pull both pigtails off the board. It should blink |
| Warning right after a bench test | The bench program is still on the board | Run `build.sh` |
| 2 A fuse blows | Power reversed or shorted to the board | Stop. Repeat steps 6 and 8 |
| The warning stays with the original plug back on | A stored fault, a plug that isn't latched, or a damaged or moved radar | Check the latch and restart. If it stays, have the car checked and don't rely on emergency braking |

## Firmware

| Path | What it is |
|---|---|
| `firmware/core/` | The filter's rules, queues and status report. No hardware code |
| `firmware/esp32-can-x2/radar_filter_x2/` | The board layer and the driver for its second CAN chip |
| `firmware/esp32-can-x2/bench_test_x2/` | The bench test. Not for the car |
| `firmware/esp32-can-x2/build.sh`, `bench.sh` | Build and flash the filter, or the bench test |
| `firmware/esp32-can-x2/check_no_radio.sh` | Stops the build if radio, network or over-the-air update code is in the image |
| `firmware/test/run.sh` | Tests that need no board: `./firmware/test/run.sh` |
| `firmware/tools/decode_diag.py` | Decodes the status report |

- **Version 2** is the only version that has run in a car. The code here is the code that was flashed. Only comments and script messages have changed.
- **Tests.** The tests here cover the CAN chip driver, the status report and its decoder. The filter's rules were also replayed against private recordings of the car, which aren't published.
- **CAN IDs it sends to the car:** `0x2FF`, 50 times a second, the same announcement the smartDSU uses, and `0x2FE`, twice a second, its status report. `0x2FE` didn't appear in a recorded drive of our car or in opendbc's Toyota files. That can't prove that no Toyota uses it.
- **Start-up.** Nothing passes between the car and the radar while the board boots and until it has heard four frames from the radar. In our working start, the radar's messages were on the car bus 0.45 seconds into the log.
- **Ways in.** The firmware has no Wi-Fi or Bluetooth code and takes no commands over CAN. Anyone with a USB cable and the open box can reflash it.
- **Supply voltage.** The maker's page rates the board for 6 to 20 V, 40 V at most, but its table for X1 and X2 says 6 to 12 V. Ours ran from the car's supply without a restart.

## Sources and credits

- [Autosport Labs' ESP32-CAN-X2 page](https://wiki.autosportlabs.com/ESP32-CAN-X2): board pins, headers, resistors and lights.
- Toyota repair manual RM3510U: the radar plug's pin functions, the 12 V check and the bus resistance.
- [antiburen/toyota-tss2-mmwave-radar](https://github.com/antiburen/toyota-tss2-mmwave-radar) (MIT): the pinout of a related Toyota radar with the same plug. Its "official" numbers agree with ours on pins 1, 2, 3, 5, 6 and 8, and it lists 4 as an internal ground and 7 as unused. **Its "project" numbers are a mirror image**, so don't mix the two.
- [eFiniLan/radar_acc_filter](https://github.com/eFiniLan/radar_acc_filter): the same idea with a panda, including the 120 Ω resistor on the radar side.
- smartDSU by wocsor, and its version in [RetroPilot/ocelot](https://github.com/RetroPilot/ocelot): the idea of replacing `0x343` and the `0x2FF` announcement.
- [ds-sebastian/ars510-radar](https://github.com/ds-sebastian/ars510-radar) (MIT): research on this RAV4 radar.
- [commaai/opendbc](https://github.com/commaai/opendbc) (MIT): Toyota message definitions.

The firmware was written for this project and contains no code from those projects. No compiled firmware is published here. Building it downloads Espressif's Arduino core for the ESP32, which has its own licenses. This project isn't affiliated with or endorsed by Toyota, comma.ai, StarPilot, Autosport Labs or anyone else named here. Product names belong to their owners. This folder is under the [MIT license](LICENSE), without warranty of any kind.

## Checklist

Don't start a line until every line above it is done.

| | Check | Step |
|---|---|---|
| ☐ | All 16 Toyota pigtail wires tagged, and tags match the pictures | 1 |
| ☐ | **Your car:** C8 reads +11 to +14.5 V, C2 and C3 read 1.5 to 3.5 V, radar unplugged | 2 |
| ☐ | **Your car:** C2 to C3 reads 54 to 69 Ω, asleep | 2 |
| ☐ | Original plug back on, warnings gone | 2 |
| ☐ | `BENCH PASS`, several rounds | 3 |
| ☐ | Filter flashed **after** the last bench test, `check_no_radio: PASS`, blue light blinks once a second | 4 |
| ☐ | X1 red to white far above 120 Ω. X2 red to white about 120 Ω | 5 |
| ☐ | X1 yellow is ground, X1 black is not | 6 |
| ☐ | Red and white checked against SV1 on both plugs | 6 |
| ☐ | Nine joints made, every wire tugged, 2 A fuse in | 7 |
| ☐ | Cold check: every row right | 8 |
| ☐ | Boxed, every wire tugged, cold check repeated | 9 |
| ☐ | **Radar still unplugged:** radar-side 8 reads +11 to +14.5 V against 1, and nothing else is near 12 V | 10 |
| ☐ | Radar connected with the ignition off, both plugs latched, box tied down | 11 |
| ☐ | Parked: no warning over three starts | 11 |
| ☐ | Log: `0x2FF`, `0x2FE`, `0x343`, `0x283`, `0x344` present, error count flat, `state` "no fault" | 12 |
| ☐ | Everyone who drives the car knows it's fitted and how to go back to stock | |
