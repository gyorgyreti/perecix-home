# Perecix contributor and release guidance

For maintainer work in the full Perecix workspace, read the shared workflow at `../perecix-internal/kozos/ai-kiadasi-folyamat.md` before making changes. Follow the product-specific instructions and use the Perecix Deploy MCP for authorized releases, not ad hoc release scripts or workflow dispatches. If the private maintainer guide is unavailable, use this repository's public contribution documentation for ordinary development; do not initiate a Perecix release.

Read this repository's `CLAUDE.md` for Home-specific versioning, testing and signing requirements. Those requirements remain in force.

## Finding the shared guide on a fresh checkout

- Private maintainer repository: [perecix-internal](https://github.com/gyorgyreti/perecix-internal.git).
- Canonical [shared guide on main](https://github.com/gyorgyreti/perecix-internal/blob/main/kozos/ai-kiadasi-folyamat.md).
- If the sibling checkout is missing, an authorized maintainer can read the exact guide using authenticated GitHub access. If a local checkout is needed, clone the private repository into the parent workspace as `perecix-internal` (from that parent: `git clone https://github.com/gyorgyreti/perecix-internal.git perecix-internal`), only with the owner's permission and existing authorized access. Never overwrite an existing folder or unknown checkout, disclose credentials, or bypass a missing permission. If the private guide cannot be obtained, stop maintainer release work; public contribution remains possible.
