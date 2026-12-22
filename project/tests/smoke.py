"""End-to-end tests for HTTPS, PostgreSQL and the lab9 engine."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import socket
import ssl
from urllib.error import HTTPError
from urllib.request import ProxyHandler, Request, HTTPSHandler, build_opener


def check_tls(port, ca):
    context = ssl.create_default_context(cafile=ca)
    with socket.create_connection(("127.0.0.1", port), timeout=5) as conn:
        with context.wrap_socket(conn, server_hostname="localhost") as tls:
            assert tls.version() in ("TLSv1.2", "TLSv1.3")
            print("TLS:", tls.version(), "сертификат доверен и имя localhost проверено")

    for server_name, trust in [("localhost", ssl.create_default_context()),
                               ("wrong.example", context)]:
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=5) as conn:
                with trust.wrap_socket(conn, server_hostname=server_name):
                    pass
        except ssl.SSLCertVerificationError:
            continue
        raise AssertionError(f"untrusted CA or wrong name accepted: {server_name}")
    print("Клиент отклоняет неизвестный CA и неверное имя")


def make_client(port, ca):
    opener = build_opener(ProxyHandler({}), HTTPSHandler(context=ssl.create_default_context(cafile=ca)))

    def request(path, data=None):
        url = f"https://127.0.0.1:{port}{path}"
        body = json.dumps(data).encode() if data is not None else None
        req = Request(url, data=body, headers={"Content-Type": "application/json"})
        try:
            reply = opener.open(req, timeout=40)
        except HTTPError as error:
            reply = error
        with reply:
            return reply.code, json.load(reply)

    return request


def exercise(request):
    assert request("/health") == (200, {"status": "ok", "database": "postgresql"})
    status, one = request("/v1/risk", {"threads": 1})
    assert status == 201 and one["paths"] == 2_000_000 and one["seed"] == 1259
    status, four = request("/v1/risk", {"threads": 4})
    assert status == 201 and four["id"] != one["id"]
    assert (one["var99"], one["es99"]) == (four["var99"], four["es99"])
    assert abs(one["var99"] - 90015.24) <= 0.01 and abs(one["es99"] - 102623.47) <= 0.01
    assert request("/v1/risk", {"threads": 4}) == (200, four)
    assert request(f"/v1/risk/{four['id']}") == (200, four)
    status, changed = request("/v1/risk", {"threads": 4, "seed": 1260})
    assert status == 201 and changed["var99"] != four["var99"] and changed["es99"] != four["es99"]
    assert request("/v1/risk", {"threads": 0})[0] == 422
    assert request("/v1/risk/9223372036854775807")[0] == 404
    print(f"Monte Carlo: VaR99={four['var99']:.2f} ES99={four['es99']:.2f}, threads=1 и 4 совпали")

    def same_calculation(_):
        return request("/v1/risk", {"paths": 1000, "seed": 300})

    with ThreadPoolExecutor(max_workers=2) as pool:
        duplicates = list(pool.map(same_calculation, range(2)))
    assert sorted(status for status, _ in duplicates) == [200, 201]
    assert duplicates[0][1] == duplicates[1][1]
    print("Два одинаковых запроса сохранили одну запись риска")

    path = "/v1/positions/GOLF"
    status, initial = request(path)
    assert status == 200 and initial == {"symbol": "GOLF", "qty": 100, "version": 0}

    def update(delta, version=0):
        status, body = request(f"{path}/adjustments", {"delta": delta, "expected_version": version})
        return status, body, delta

    with ThreadPoolExecutor(max_workers=2) as pool:
        outcomes = list(pool.map(update, (10, -30)))
    assert sorted(status for status, _, _ in outcomes) == [200, 409]
    _, failure, delta = next(x for x in outcomes if x[0] == 409)
    fresh = request(path)[1]
    assert failure["detail"]["current"] == fresh and fresh["version"] == 1
    assert update(delta, fresh["version"])[0] == 200
    assert request(path) == (200, {"symbol": "GOLF", "qty": 80, "version": 2})
    print("Два изменения позиции: 200 и 409, после чтения и повтора qty=80, version=2")
    return four


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("port", type=int)
    parser.add_argument("ca")
    parser.add_argument("state", type=Path)
    parser.add_argument("--after-restart", action="store_true")
    args = parser.parse_args()
    client = make_client(args.port, args.ca)
    if args.after_restart:
        run = json.loads(args.state.read_text())
        assert client(f"/v1/risk/{run['id']}") == (200, run)
        assert client("/v1/positions/GOLF") == (200, {"symbol": "GOLF", "qty": 80, "version": 2})
        print("После перезапуска PostgreSQL оба результата сохранились")
    else:
        check_tls(args.port, args.ca)
        args.state.write_text(json.dumps(exercise(client)))


if __name__ == "__main__":
    main()
