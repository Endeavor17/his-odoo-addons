# The mascot's character files

Five files, used as they are by `static/src/mascot/ring.scss`. To replace the character, keep the same five names:

- `ring.svg`, `ring-button.svg`: the ring, square, black on transparent (black = ink), centred in the box.
  `ring-button.svg` is a bolder cut for the 48 to 56 px buttons.
- `splash.svg`, `splash-button.svg`: the splash, same square box, black on transparent, drawn at the lower right
  of the box, on the ring. The stylesheet turns it around the centre.
- `zellij.svg`: one seamless tile, twice as wide as high. It is the colour of the ink.

The ring and the splash are masks over the same drifting tile: only their shape matters, not their colour.
Source and design notes: `docs/superpowers/specs/2026-12-18-his-mascot-assets/`.
