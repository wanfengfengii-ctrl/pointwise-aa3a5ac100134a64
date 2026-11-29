import argparse
import tempfile
import threading
from contextlib import ExitStack
from pathlib import Path

from dispatch.http import DeskHandler, serve_desk
from entry.http import serve_gate
from wire import encode, fields


class ReadyDesk(DeskHandler):
    def route(self, method, path, data):
        if (method, path) == ("GET", "/health"):
            fields(data)
            return 200, {"status": "ready"}
        return super().route(method, path, data)


def url(server):
    return f"http://127.0.0.1:{server.server_port}"


def main():
    parser = argparse.ArgumentParser(description="Run the desk with two gate stations")
    parser.add_argument("--host", choices=("127.0.0.1",), required=True)
    parser.add_argument("--port", type=int, required=True)
    parser.add_argument("--data-dir", type=Path)
    args = parser.parse_args()

    with ExitStack() as stack:
        root = args.data_dir
        if root is None:
            root = Path(stack.enter_context(tempfile.TemporaryDirectory(prefix="xiqiao-")))
        else:
            root.mkdir(parents=True, exist_ok=True)
        gates = {gate: stack.enter_context(serve_gate(root / f"{gate}.sqlite", gate))
                 for gate in ("A", "B")}
        addresses = {gate: url(station) for gate, station in gates.items()}
        desk = stack.enter_context(serve_desk(root / "desk.sqlite", addresses, args.port))
        desk.RequestHandlerClass = ReadyDesk
        for station in gates.values():
            station.desk_url = url(desk)
            thread = threading.Thread(target=station.serve_forever, daemon=True)
            thread.start()
            stack.callback(thread.join)
            stack.callback(station.shutdown)
        print(encode({"desk": url(desk), "gates": addresses}), flush=True)
        try:
            desk.serve_forever()
        except KeyboardInterrupt:
            pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
