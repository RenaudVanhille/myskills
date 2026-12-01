# /// script
# requires-python = ">=3.10"
# ///
"""Relais TCP du dev Kubernetes : 127.0.0.1:PORT du pod du hub vers le GitLab simulé du cluster.

Le navigateur et le hub doivent joindre GitLab à la même adresse (gitlab.localhost:8929) : le
navigateur y arrive par « kubectl port-forward » sur le pod du hub, le hub par un alias d'hôte vers
127.0.0.1, et ce relais renvoie les deux vers le service du GitLab simulé. Bibliothèque standard.

    python relais_tcp.py 8929 simules:8929
"""

import socket
import sys
import threading


def pipe(source: socket.socket, target: socket.socket) -> None:
    try:
        while data := source.recv(65536):
            target.sendall(data)
    except OSError:
        pass
    finally:
        for s in (source, target):
            try:
                s.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass


def main() -> int:
    port, target = int(sys.argv[1]), sys.argv[2]
    host, _, target_port = target.rpartition(":")
    server = socket.create_server(("0.0.0.0", port), reuse_port=False)
    print(f"relais :{port} -> {target}", flush=True)
    while True:
        client, _ = server.accept()
        try:
            upstream = socket.create_connection((host, int(target_port)), timeout=10)
            upstream.settimeout(None)
        except OSError:
            client.close()
            continue
        threading.Thread(target=pipe, args=(client, upstream), daemon=True).start()
        threading.Thread(target=pipe, args=(upstream, client), daemon=True).start()


if __name__ == "__main__":
    raise SystemExit(main())
