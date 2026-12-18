# driver.js (vendored, do not edit)

- Package: `driver.js` **1.14.0** from npm (`npm pack driver.js@1`), 2026-12-18.
- Tarball sha256: `e4f1149ac943492ab6666bf1068fd67c8249112d8187cfeea20fad72b3b19ac7`
- Files copied unchanged from `package/dist/`: `driver.js.iife.js`, saved as `driver.js.iife.min.js` so the repo eslint skips it (sha256 `9ef0eb2b57694145f881c225e61c988df73c03da36f3b2b176de744c17cf1e0d`),
  `driver.css` (sha256 `9b47907a54c7629054ff09e5fbb7bcd139d672f69efd39df47862f337a3f9a9e`); `LICENSE` from `package/license`.
- Licence: MIT, Copyright (c) Kamran Ahmed.
- Not in any asset bundle: `static/src/tour/tour.js` loads both files with `loadJS` / `loadCSS` only when a tour
  starts, so a normal page load fetches nothing from here. The script defines `window.driver.js.driver`.
- Checked when vendored: no network call, no `eval`, no storage access.
- To upgrade: same command, replace the two files, update the hashes above, rerun the tour checks of the plan.
