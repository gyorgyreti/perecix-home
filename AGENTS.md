# Perecix maintainer guidance

This file only shows the way. For maintainer work read these two files of the private `perecix-internal` repository first, in this order:

1. `../perecix-internal/kozos/szabalyok.md`: the owner's standing rules, and which guide wins if two of them disagree
2. `../perecix-internal/kozos/ai-kiadasi-folyamat.md`: how development and releases go

Then read this repository's `CLAUDE.md`: its rules on versions, tests, real devices and signing stay in force. Only the owner approves a Perecix Home release and signs it. Releases go only through the Perecix Deploy MCP or its page, not by hand-made tags, workflow dispatches or release scripts.

## If the private repository is not there

- On a new computer, an authorized maintainer reads the two files on GitHub ([rules](https://github.com/gyorgyreti/perecix-internal/blob/main/kozos/szabalyok.md), [releases](https://github.com/gyorgyreti/perecix-internal/blob/main/kozos/ai-kiadasi-folyamat.md)), or, with the owner's permission, clones it next to this repository: `git clone https://github.com/gyorgyreti/perecix-internal.git perecix-internal`. Never overwrite an existing folder.
- Without access, contribute by the public documentation and do not start a release. Never ask for or show credentials, and do not work around a missing permission.
