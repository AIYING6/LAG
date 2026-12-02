"""Listen for CommunicationCoordinator UDP JSON snapshots (lab use only)."""

import argparse
import json
import socket


def main() -> None:
    parser = argparse.ArgumentParser(description="Listen for LAG comm UDP snapshots")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=17777)
    args = parser.parse_args()

    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.bind((args.host, args.port))
    print(f"Listening on udp://{args.host}:{args.port}")

    while True:
        data, addr = sock.recvfrom(65535)
        payload = json.loads(data.decode("utf-8"))
        step = payload.get("step_index", payload.get("step"))
        schema = payload.get("schema_version", "legacy")
        agents = list((payload.get("comm_network") or {}).keys())
        field_count = len(payload)
        print(f"[step {step}] schema={schema} fields={field_count} agents={agents}")


if __name__ == "__main__":
    main()
