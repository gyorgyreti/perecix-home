# Notices

Perecix Home is MIT-licensed (see `LICENSE`). Parts that come from other projects:

- **The assistant's sentences** (`server/assist/sentences/`): ideas and some phrasings from the Home Assistant
  "intents" project's sentences, https://github.com/OHF-Voice/intents, licensed under CC-BY-4.0
  (https://creativecommons.org/licenses/by/4.0/). Written anew for Perecix Home; changed and extended.
- **Packages** installed with the central (not part of this repository): hassil (Apache-2.0), PyYAML (MIT),
  unicode-rbnf (MIT), websockets (BSD-3-Clause), cryptography (Apache-2.0 / BSD); each under its own licence.
- **The GitHub Copilot plugin** (`plugins/copilot`, a plugin package of the release, not part of this repository's
  code): microsoft-copilot-sdk (MIT) and its packages (pydantic, httpx and theirs: MIT / BSD / Apache-2.0), and the
  GitHub Copilot runtime (from https://github.com/github/copilot-cli releases), its pinned archive unmodified, under
  the "GitHub Copilot CLI License" (its text: `plugins/copilot/LICENSE.md`, accepted by the admin who turns the plugin
  on). Its use needs the user's own GitHub account and Copilot plan under GitHub's terms.
