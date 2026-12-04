# /// script
# requires-python = ">=3.10"
# ///
"""Relais de sortie des sessions : seul chemin vers Internet, par nom de domaine et par mission.

Les sessions n'ont ni DNS ni sortie directe (NetworkPolicy, NSG) ; leurs outils passent par ce relais (HTTPS_PROXY,
tunnel CONNECT). Pour chaque connexion, le relais :

    1. lit le jeton de la session (Proxy-Authorization, signé par le hub avec EGRESS_SECRET) : session, mission,
       portée (porte ou agent) et domaines permis ; sans jeton valide : 407 ;
    2. refuse un port hors egress.ports (443), une adresse IP écrite en clair, un nom hors des domaines du jeton ;
    3. résout le nom lui-même (egress.hosts d'abord) et refuse une adresse non publique (privée, boucle locale,
       métadonnées du cloud 169.254.169.254...) sauf celles de egress.hosts, fixées par l'administrateur ;
    4. lit le début du TLS (ClientHello) et coupe si le nom annoncé (SNI) n'est pas celui demandé, ou s'il est
       chiffré (ECH) : un client ne peut pas annoncer un domaine permis et en joindre un autre derrière ;
    5. relaie les octets sans les déchiffrer, et journalise session, mission, portée, domaine et volumes, jamais
       le contenu.

Configuration : la section egress de hub.json (même fichier et même schéma que hub_server.py). Secret :
EGRESS_SECRET (egress.secret_env), 32 caractères au moins, distinct de HUB_SECRET. Bibliothèque standard seule.

    uv run egress_proxy.py check --config hub.json
    uv run egress_proxy.py serve --config hub.json --host 0.0.0.0 --port 3128
"""

import argparse
import base64
import ipaddress
import json
import os
import select
import signal
import socket
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE / "lib"))
sys.path.insert(1, str(HERE.parents[3] / "shared" / "scripts"))
import egress  # noqa: E402
from spec_schema import print_schema, read_spec, schema_option  # noqa: E402

HUB = HERE / "hub_server.py"  # même configuration, même schéma
MAX_HELLO = 3 * 16389
IDLE_SECONDS = 600
CONNECT_SECONDS = 10


def log(event: str, **fields) -> None:
    print(json.dumps({"t": int(time.time()), "evenement": event, **fields}, ensure_ascii=False), file=sys.stderr, flush=True)


def public(address: str) -> bool:
    ip = ipaddress.ip_address(address)
    if ip.version == 6 and ip.ipv4_mapped:
        ip = ip.ipv4_mapped
    return ip.is_global and not ip.is_multicast


def server_name(handshake: bytes) -> tuple[str | None, bool]:
    """(nom annoncé dans le ClientHello TLS, ECH présent) ; (None, False) si ce n'est pas un ClientHello lisible."""
    try:
        if len(handshake) < 4 or handshake[0] != 0x01:
            return None, False
        body, i = handshake[4:4 + int.from_bytes(handshake[1:4], "big")], 2 + 32  # version, aléa
        i += 1 + body[i]                                   # identifiant de session
        i += 2 + int.from_bytes(body[i:i + 2], "big")      # suites
        i += 1 + body[i]                                   # compression
        end = i + 2 + int.from_bytes(body[i:i + 2], "big")
        i += 2
        name, ech = None, False
        while i + 4 <= end:
            kind, length = int.from_bytes(body[i:i + 2], "big"), int.from_bytes(body[i + 2:i + 4], "big")
            data = body[i + 4:i + 4 + length]
            if kind == 0 and len(data) > 5 and data[2] == 0:
                name = data[5:5 + int.from_bytes(data[3:5], "big")].decode("ascii").lower().rstrip(".")
            elif kind == 0xFE0D:
                ech = True
            i += 4 + length
        return name, ech
    except (IndexError, UnicodeDecodeError):
        return None, False


def recv_exact(sock: socket.socket, size: int) -> bytes:
    data = b""
    while len(data) < size:
        chunk = sock.recv(size - len(data))
        if not chunk:
            break
        data += chunk
    return data


def read_hello(sock: socket.socket) -> tuple[bytes, bytes]:
    """(octets reçus, message ClientHello) : enregistrements TLS du client lus jusqu'au ClientHello complet, qui
    peut être fragmenté sur plusieurs enregistrements. Message vide si ce n'est pas du TLS."""
    raw, handshake = b"", b""
    while len(raw) < MAX_HELLO:
        header = recv_exact(sock, 5)
        raw += header
        if len(header) < 5 or header[0] != 0x16:
            return raw, b""
        record = recv_exact(sock, int.from_bytes(header[3:5], "big"))
        raw += record
        handshake += record
        if len(record) < int.from_bytes(header[3:5], "big"):
            return raw, b""
        if len(handshake) >= 4 and len(handshake) >= 4 + int.from_bytes(handshake[1:4], "big"):
            return raw, handshake
    return raw, b""


class Proxy(BaseHTTPRequestHandler):
    rules: dict = {}
    secret: bytes = b""
    slots: threading.BoundedSemaphore
    protocol_version = "HTTP/1.1"
    timeout = 30

    def log_message(self, *args):
        pass

    def refuse(self, code: int, reason: str, **fields) -> None:
        log("sortie_refusee", code=code, raison=reason, **fields)
        self.send_response(code)
        if code == 407:
            self.send_header("Proxy-Authenticate", 'Basic realm="myskills"')
        self.send_header("Content-Length", "0")
        self.send_header("Connection", "close")
        self.end_headers()
        self.close_connection = True

    def token(self) -> dict | None:
        value = self.headers.get("Proxy-Authorization", "")
        if not value.lower().startswith("basic "):
            return None
        try:
            _, _, password = base64.b64decode(value[6:].strip()).decode("utf-8").partition(":")
        except (ValueError, UnicodeDecodeError):
            return None
        return egress.read(self.secret, password)

    def resolve(self, host: str, port: int) -> tuple[str | None, str]:
        """(adresse à joindre, motif de refus)."""
        fixed = self.rules.get("hosts", {})
        if host in fixed:
            return fixed[host], ""
        try:
            found = {info[4][0] for info in socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)}
        except OSError:
            return None, "nom inconnu"
        if not found:
            return None, "nom inconnu"
        if not all(public(a) for a in found):  # une seule adresse interne suffit : rebinding DNS
            return None, "adresse non publique"
        return sorted(found)[0], ""

    def do_CONNECT(self):
        host, _, port_text = self.path.rpartition(":")
        host = host.strip("[]").lower().rstrip(".")
        data = self.token()
        who = {"session": data["s"], "mission": data["m"], "portee": data["p"]} if data else {}
        if data is None:
            return self.refuse(407, "jeton absent ou invalide", domaine=host[:100])
        if not port_text.isdigit() or int(port_text) not in self.rules.get("ports", [443]):
            return self.refuse(403, "port refusé", domaine=host[:100], port=port_text[:6], **who)
        if egress.is_ip(host):
            return self.refuse(403, "adresse IP en clair", domaine=host[:100], **who)
        if not egress.matches(host, data["d"]):
            return self.refuse(403, "domaine hors de la liste", domaine=host[:100], **who)
        port = int(port_text)
        address, reason = self.resolve(host, port)
        if address is None:
            return self.refuse(403, reason, domaine=host, **who)
        if not self.slots.acquire(blocking=False):
            return self.refuse(503, "trop de connexions", domaine=host, **who)
        try:
            self.tunnel(host, address, port, who)
        finally:
            self.slots.release()

    def tunnel(self, host: str, address: str, port: int, who: dict) -> None:
        try:
            upstream = socket.create_connection((address, port), timeout=CONNECT_SECONDS)
        except OSError as error:
            return self.refuse(502, f"injoignable ({type(error).__name__})", domaine=host, **who)
        self.close_connection = True
        start, sent, received = time.monotonic(), 0, 0
        client = self.connection
        try:
            self.wfile.write(b"HTTP/1.1 200 Connection established\r\n\r\n")
            self.wfile.flush()
            client.settimeout(30)
            hello, handshake = read_hello(client)
            name, ech = server_name(handshake)
            if name != host or ech:
                log("sortie_refusee", code=0, raison="ECH" if ech else "nom TLS différent du nom demandé",
                    domaine=host, nom_tls=(name or "")[:100], **who)
                return
            upstream.sendall(hello)
            sent = len(hello)
            client.settimeout(None)
            upstream.settimeout(None)
            pair = {client: upstream, upstream: client}
            while True:
                ready, _, _ = select.select(list(pair), [], [], IDLE_SECONDS)
                if not ready:
                    break
                done = False
                for source in ready:
                    chunk = source.recv(65536)
                    if not chunk:
                        done = True
                        break
                    pair[source].sendall(chunk)
                    if source is client:
                        sent += len(chunk)
                    else:
                        received += len(chunk)
                if done:
                    break
        except OSError:
            pass
        finally:
            upstream.close()
            log("sortie", domaine=host, octets_envoyes=sent, octets_recus=received,
                secondes=round(time.monotonic() - start, 1), **who)

    def other(self):
        self.refuse(405, "seul CONNECT est relayé (HTTPS)", methode=self.command[:10])

    do_GET = do_POST = do_PUT = do_DELETE = do_HEAD = do_PATCH = do_OPTIONS = other


def report(command: str, **fields) -> dict:
    return {"command": command, "listening": None, "errors": [], "warnings": [], **fields}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("command", nargs="?", choices=["serve", "check"])
    parser.add_argument("--config", type=Path, help="configuration du hub (hub.json, section egress), schéma : --schema")
    parser.add_argument("--host", help="adresse d'écoute (défaut : 127.0.0.1)")
    parser.add_argument("--port", type=int, default=3128, help="port (défaut : 3128)")
    schema_option(parser)
    args = parser.parse_args()
    if args.schema:
        print_schema(HUB)
        return 0
    if not args.command or not args.config:
        parser.error("commande et --config attendus")
    config, errors = read_spec(args.config, HUB)
    warnings: list[str] = []
    if config is not None and not errors:
        if not egress.enabled(config):
            errors.append("egress : section absente de la configuration (sorties par domaine désactivées)")
        else:
            errors, warnings = egress.problems(config)
            name = config["egress"].get("secret_env", egress.SECRET_ENV)
            if args.command == "serve" and len(egress.secret_of(config)) < 32:
                errors.append(f"variable {name} : clé de 32 caractères au moins attendue (distincte de HUB_SECRET)")
    if errors or config is None:
        print(json.dumps(report(args.command, errors=errors, warnings=warnings), ensure_ascii=False))
        return 1
    if args.command == "check":
        print(json.dumps(report("check", warnings=warnings), ensure_ascii=False))
        return 0
    for warning in warnings:
        log("avertissement", message=warning)
    rules = config["egress"]
    handler = type("BoundProxy", (Proxy,), {"rules": rules, "secret": egress.secret_of(config),
                                            "slots": threading.BoundedSemaphore(rules.get("max_connections", 200))})
    server = ThreadingHTTPServer((args.host or "127.0.0.1", args.port), handler)
    server.daemon_threads = True
    signal.signal(signal.SIGTERM, lambda *_: threading.Thread(target=server.shutdown).start())
    listening = f"{args.host or '127.0.0.1'}:{server.server_port}"
    log("pret", ecoute=listening, ports=rules.get("ports", [443]))
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    print(json.dumps(report("serve", listening=listening, warnings=warnings), ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
