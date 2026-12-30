# The firm | Research bridge

Only bridge.json on main is deployed automatically. Changing bridge.py, other files, or the older mission feed cannot upgrade the controller. The controller and service definitions are installed separately by a server administrator. Keep main write access restricted. This public feed uses GitHub HTTPS, repository and author ID checks, a pinned initial source digest, and increasing version numbers. Author metadata and checksums are not independent digital signatures. Treat every repository writer as trusted. Never put secrets or personal data in modules.

## Release workflow

Use Python 3.11+ on a development machine. Review the previous bridge.json, implement a deterministic plan(history) returning a dictionary of long weights totaling at most one, and run python3 package.py module.py N. Increment N above every attempted release, including failures. Review and test the candidate in an isolated environment before publishing only bridge.json on main from the owner account. Leave mission.json alone. The initial v1 has to be seen before publishing v2. The supplied test_bridge.py checks the pinned first release. Run it against the initial bridge.json.

History supplies 200 closes for each allowed ETF. The worker is offline and has no broker access. The controller validates 401 allocations from two runs over 600 sessions with 400 next-open rebalance steps. It reports hypothetical closing values and drawdown using 3 and 10 basis points per side. Unguarded Python could inspect all public input prices in the worker. Review research logic for lookahead and selection bias. Passing checks means operational acceptance only. No broker orders or automatic promotion to existing strategies.

## Operations

Requires the existing firm OS daily snapshot and Discord configuration on Ubuntu. New systemd services use the firm-bridge prefix. The controller checks main approximately every 15 minutes and rescans active modules when the source day changes. The feed exporter checks the snapshot every ten minutes. Missing, stale or frozen inputs delay activation. A timed-out or invalid candidate retains the prior version. Failure of the active module during a new replay restores the previous version if available and freezes processing.

Owner DMs support !bridge, !bridge history, !bridge check, !bridge freeze, !bridge resume and !bridge rollback confirm. Rollback freezes the bridge. Resume retains the restored module until a higher version arrives. Use journalctl -u firm-bridge.service and systemctl status firm-bridge-feed.service firm-bridge-lab.service for diagnostics. To disable all bridge work use systemctl disable --now firm-bridge.service firm-bridge-lab.timer firm-bridge-feed.timer and stop any running bridge lab and feed oneshots. No other services need to change.
