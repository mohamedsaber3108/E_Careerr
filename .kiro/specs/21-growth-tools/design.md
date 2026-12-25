# Design
**Public tools** live under `/tools/*` with one shared shell: input, result, one next step. Each has a server limit per IP and day, a bot check that needs no third party, a small-output model route, and falls back to rules when the budget is used up. Costs are logged under feature `public_tools` with a daily hard stop in the existing budget system.

**Scam check.** Rules first (asks for money, asks for ID photos before an interview, personal mail domain for a large company, pay far above the range, link does not match the employer), then a model only for wording. Company matching uses the existing resolver. Screenshots use the existing document reader. Text is not stored unless the person reports it.

**Files (R2).** Private storage, 1-hour deletion task, test that proves the object is gone.

**Cards.** Render on the server with Satori and resvg (both MPL-2.0; use as unmodified packages) or an existing server renderer if one is already in the repo; check first. Arabic shaping must be tested with long names.

**Telegram.** grammY is TypeScript; the backend is Python, so use plain Bot API calls from Celery instead of adding a second runtime. The bot token is set by the owner in the secret store. Account linking by one-time code.

**Switches.** One per tool, all OFF.
