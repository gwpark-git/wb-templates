"""Inspect the actual model-facing tool inventory on the pinned code-mode visitor route."""
import argparse
from contextlib import closing, nullcontext
from http.server import ThreadingHTTPServer
import json
from pathlib import Path
import re
import tempfile
import threading
import time

from native_fixture import Provider, digest, key
from wb_python._visit_native import VisitNative
from wb_python._visit_tools import VisitTools


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--native", type=Path, required=True)
    parser.add_argument("--bundle", type=Path, required=True, help="Reviewed directory containing codex and codex-code-mode-host")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as td, ThreadingHTTPServer(("127.0.0.1", 0), Provider) as provider:
        root = Path(td)
        home, cwd = root / "home", root / "visitor"
        home.mkdir(mode=0o700)
        cwd.mkdir(mode=0o700)
        cfg = home / "config.toml"
        cfg.write_text(f'''model="gpt-6.2-sol"
model_provider="fixture"
[model_providers.fixture]
name="Loopback visitor fixture"
base_url="http://127.0.0.1:{provider.server_port}/v1"
wire_api="responses"
supports_websockets=false
''')
        fake_secret = "fixture-only-confidential-sentinel"
        with cfg.open("a") as out:
            out.write('experimental_bearer_token="' + fake_secret + '"\n')
        native, bundle = args.native.resolve(), args.bundle.resolve()
        route = dict(executable=str(native), sha256=digest(native), home=str(home), config_sha256=digest(cfg),
                     tool_bundle=dict(executable=str(bundle / "codex"), code_mode_host_sha256=digest(bundle / "codex-code-mode-host")))
        provider.calls = []
        server_thread = threading.Thread(target=provider.serve_forever, daemon=True)
        server_thread.start()
        try:
            with closing(VisitNative(route, cwd)) as client:
                client.tools = VisitTools(["calculate", "artifact"], cwd, nullcontext)
                worker = client.open({"model": "gpt-6.2-sol", "provider": "fixture", "effort": "xhigh"}, None)
                op = key()
                prompt = "Return the synthetic sample count."
                turn = client.send(worker, op, prompt)
                for _ in range(80):
                    if client.result(worker, op, prompt, turn_id=turn):
                        break
                    time.sleep(.15)
                else:
                    raise AssertionError("Native fixture did not finish")
        finally:
            provider.shutdown()
            server_thread.join()
        [request] = provider.calls
        assert fake_secret not in json.dumps(request)
        model_tools = [t for item in request["input"] if item.get("type") == "additional_tools" for t in item["tools"]]
        assert [ns["name"] for ns in model_tools] == ["functions"], model_tools
        direct = {t["name"]: t for t in model_tools[0]["tools"]}
        assert set(direct) == {"exec", "wait", "request_user_input"}, direct
        nested = set(re.findall(r"declare const tools: \{ (\w+)\(", direct["exec"]["description"]))
        assert nested == {"wb_visit_artifact", "wb_visit_calculate", "list_mcp_resource_templates",
                          "list_mcp_resources", "read_mcp_resource"}, nested
        assert "no file system, no network" in direct["exec"]["description"]
        assert worker["cwd"] == str(cwd)
        print(json.dumps({"direct": sorted(direct), "nested": sorted(nested), "mode": "native V8 code mode",
                          "model": worker["settings"]["model"], "provider_credential_in_request_body": False}))


if __name__ == "__main__":
    main()
