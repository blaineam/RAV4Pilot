# RAV4Pilot on sunnypilot

This is [sunnypilot](https://github.com/sunnypilot/sunnypilot) for the comma four, with a few changes for a 2025 gasoline RAV4 whose front radar has a [CAN filter](https://github.com/blaineam/RAV4Pilot/tree/stable/tools/rav4pilot/radar-filter). sunnypilot's own release branch is the base, and its panda firmware and safety code are untouched.

RAV4Pilot isn't affiliated with or endorsed by sunnypilot or comma.ai. Please don't ask them for help with it.

## What is different from sunnypilot

| Change | Where it comes from |
|---|---|
| The front radar's own cruise target is the lead car openpilot follows | ds-sebastian, [sunnypilot/opendbc#563](https://github.com/sunnypilot/opendbc/pull/563) |
| The follow-distance button works through the radar filter | ds-sebastian, [sunnypilot/opendbc#533](https://github.com/sunnypilot/opendbc/pull/533) |
| Steering gives way gradually as you push the wheel, and lets go while you turn it fast | ds-sebastian, [toyota-rav4-openpilot-research](https://github.com/ds-sebastian/toyota-rav4-openpilot-research), adapted to sunnypilot's limits |
| If the filter isn't heard at startup, the radar stays on and the car keeps Toyota's cruise for that drive. sunnypilot would silence the radar, which turns off Toyota's emergency braking | RAV4Pilot |

No steering, braking or acceleration limit is raised above sunnypilot's. The faster steering limits of the StarPilot version need their own panda firmware and aren't here.

## What to know before driving

- **Experimental.** It has been tested in software. See the [RAV4Pilot README](https://github.com/blaineam/RAV4Pilot/blob/stable/tools/rav4pilot/README.md) for what has been driven.
- **Emergency braking.** With the filter, the radar's pre-collision messages still reach the car. Nobody has recorded Toyota's automatic braking working while openpilot controls the speed, so drive as if the car doesn't have it.
- **Two senders.** If openpilot's cruise command stops for more than 150 ms, the filter hands cruise back to the radar. The panda then blocks openpilot until the car is restarted. This is on purpose.

## License

sunnypilot and openpilot keep their licenses: see [LICENSE](LICENSE) and [LICENSE.md](LICENSE.md). ds-sebastian's work is MIT licensed, and the commits name its authors.

This project uses software from Haibin Wen and SUNNYPILOT LLC and is licensed under a custom license requiring permission for use. This software is licensed under a custom license requiring permission for use.

ds-sebastian's license, as it came with [ars510-radar](https://github.com/ds-sebastian/ars510-radar) and [toyota-rav4-openpilot-research](https://github.com/ds-sebastian/toyota-rav4-openpilot-research):

> Copyright (c) 2026 Toyota openpilot research contributors
>
> Copyright (c) 2026 ARS510 radar contributors
>
> Permission is hereby granted, free of charge, to any person obtaining a copy
> of this software and associated documentation files (the "Software"), to deal
> in the Software without restriction, including without limitation the rights
> to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
> copies of the Software, and to permit persons to whom the Software is
> furnished to do so, subject to the following conditions:
>
> The above copyright notice and this permission notice shall be included in all
> copies or substantial portions of the Software.
>
> THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
> IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
> FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
> AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
> LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
> OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
> SOFTWARE.
