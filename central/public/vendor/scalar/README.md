# Scalar API Reference (vendored)

- Package: `@scalar/api-reference` **1.87.0** (npm), MIT licence (`LICENSE`; the bundled third-party notices are in
  `THIRD_PARTY_NOTICES`).
- File: `dist/browser/standalone.js` of the package, unchanged except for its last line (the `sourceMappingURL`
  comment is removed: the source map is not shipped).
- Why a single file and not an npm dependency: installing the package into the workspace fails with npm 12
  (`Cannot read properties of null (reading 'location')`, arborist, while placing Scalar's Vue dependencies), and the
  standalone build brings no dependency tree. Served by the central itself (no CDN), so the API page works offline.
- Used by `central/public/api-docs.html` (the app's `#/api` page shows it in a frame). The page turns off Scalar's
  telemetry, its AI agent and its developer tools; requests go straight to the central (no Scalar proxy).

To update: `npm pack @scalar/api-reference` in an empty folder, take `package/dist/browser/standalone.js` (drop the
last `sourceMappingURL` line), `LICENSE` and `THIRD_PARTY_NOTICES`, change the version above, then check the API page
(dark and light, a device's page, "Test request") and that the browser makes no request outside the central.
