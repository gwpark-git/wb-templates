"""Existing Profile metadata through the optional Client/local transport.

Requires separate wb-client and a real trusted operator policy. No example
policy, native bootstrap, request submission or automatic selection is added.
"""
import argparse
import json

from wb_client import Client
from wb_python import LocalTransport
from wb_python.endpoint import OperatorPolicy


def main():
    parser = argparse.ArgumentParser(description="Inspect permitted Profile names through the local Client")
    parser.add_argument("--policy", required=True, help="Existing private trusted operator policy")
    args = parser.parse_args()
    with Client(LocalTransport(OperatorPolicy.load(args.policy))) as client:
        print(json.dumps({"profiles": [profile.name for profile in client.profiles()],
                          "capabilities": client.capabilities()}, indent=2))


if __name__ == "__main__":
    main()
