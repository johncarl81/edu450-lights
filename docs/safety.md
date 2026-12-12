# Safety

This board sits on a flying aircraft's main battery. Read this before you connect one.

- **Props off** for every installation step, test and firmware update with a battery connected. Motors can start
  from a wrong parameter or a bumped switch.
- **Fuse the J1 lead.** An inline 5 A blade fuse, as close to the battery tap as possible. The J1 lead comes straight
  off the pack; without the fuse a short in the lead or at the board's input has nothing but the battery's own limit.
- **Up to 6S (25.2 V) only.** The board is designed for 3S–6S LiPo. Its surge clamp starts conducting just above 6S;
  for 6S LiHV (26.1 V) see the TVS note in [`hardware/README.md`](../hardware/README.md).
- **Don't swap J1 and J2.** Battery on J1 (rear, 3.1 mm pitch, silk 6S IN 25V), never on J2 (front, 4.0 mm pitch,
  silk PI 5V OUT): the battery on J2 destroys the Pi and the board's logic. On both, + is the inboard pad.
- **Polarity.** J1 has reverse-polarity protection; J2 does not protect the Pi. Check J2's polarity with a meter
  before the Pi goes on it: 5 V on the GPIO header bypasses the Pi's own protection.
- **One supply for the Pi.** Never power the Pi from its USB-C while J2 is connected.
- **First power from a bench supply** with a current limit (12 V, 0.3 A), not a battery. Follow the
  [bring-up checklist](bring-up.md).
- **Heat.** The regulators are on the underside. Leave airflow under the board and don't wrap it.
- **LiPo handling** as usual: never leave a charging or connected pack unattended, and disconnect the battery before
  working on the wiring.
- **Not built yet.** At the time of writing no board has been made; everything is from the design and simulation.
  Treat the first boards as prototypes.

The design is shared as is, without warranty ([LICENSE.md](../LICENSE.md)). Building and flying it is at your own
risk.
