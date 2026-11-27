# Repository maintenance

- Read README.md and run `python -m pytest -q` before changing an MCP tool. Use the existing Python environment on the FEKO host.
- Keep MCP tool names and parameter meanings compatible with existing clients. Update tests and documented input constraints when introducing a validation rule.
- Keep solver setup, PRE and Lua generation, and ASCII parsing in their respective modules. Keep engineering approval, numerical baselines, and end-to-end workflow policy in FEKO Copilot.
- Before marking a FEKO-facing change verified, run the native smoke test on a licensed installation and record the FEKO version and completed checks. An offline test does not establish solver compatibility.
- For CAN changes, verify named conductor continuity, port polarity, circuit loads and probe reference in the native PRE. Reopen each saved CFX in a fresh CADFEKO process. Report preprocessing and finished solver output as separate checks.
- Use isolated disposable directories for native tests. Keep project binaries, licence settings, machine paths, customer data, and generated solver outputs out of commits.
- Use Git branches for changes. Review the diff and run tests before pushing. Consult the README for the server entry point and acceptance commands.
