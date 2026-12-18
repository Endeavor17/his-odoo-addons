# his_mascot: character assets (direction given by the user on 2026-12-18)

An ink ring, hollow in the middle. Only the ink carries the zellij, which drifts inside the stroke. A splash of ink
travels along the ring; the ring itself never turns.

- `ring.svg`: the ink ring, used as a CSS mask (black = ink), centred in a 400 x 400 box. Generated from scratch,
  not traced from anything.
- `splash.svg`: the splash, same box, sitting on the ring at the lower right; it is rotated around the centre.
- `ring-button.svg`, `splash-button.svg`: bolder cuts of both for 48 to 56 px.
- `zellij.svg`: one seamless tile (160 x 80), star and cross, navy `#003874`, teal `#00ACC0`, sky, ochre, ice.
- `mascot.css`: the masking and the five states (`idle` is the base class `.m`; `waving`, `pointing`, `thinking`,
  `shocked`), with the reduced-motion rule. It animates two registered custom properties (`@property`).

Canvas: https://claude.ai/artifact/JZFf4Sm7q4SidLSjyEbcXK (page "Zellij ring").
