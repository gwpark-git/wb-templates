# Managed qualification

Use a disposable Linux environment capable of switching fixture UIDs, the public plugin checkout (`PLUGINS`), a tested Codex 0.175.0 executable (`NATIVE`), and the installed SDK interpreter (`PYTHON`). Install the SDK's main-tui extra to exercise the terminal. The fixtures use loopback and their own synthetic state. From this directory:

```sh
SESSION="$PLUGINS/wb-session-protocols/scripts/session_protocols.py"
AFFILIATIONS="$PLUGINS/wb-agent-profiles/scripts/affiliations.py"
"$PYTHON" sub_return_fixture.py --native "$NATIVE" --helper "$SESSION" --affiliations "$AFFILIATIONS"
"$PYTHON" visit_fixture.py --native "$NATIVE" --plugins "$PLUGINS"
"$PYTHON" tui_fixture.py --binary "$NATIVE" --helper "$SESSION" --dispatcher-scripts "$(dirname "$SESSION")" --restart-worker
```

Recover the original operation using the observed ID. Compare the parent receipt to its admitted input. After selective return verify the other visit and each source receipt independently. Each script prints JSON only after its assertions pass. The peer sends scripted answers, so these checks measure routing, scope and recovery.
