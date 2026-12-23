"""Relais HTTP en flux et signature des requêtes entre le hub et la porte d'une session.

Le hub signe chaque requête relayée avec la clé de la session (HMAC-SHA256 de l'heure, de la
méthode et du chemin) ; la porte de la session (session_gate.py) refuse toute requête sans
signature valide et récente. Une session voisine, qui ne connaît pas la clé, est refusée.
Bibliothèque standard seulement.
"""

import base64
import hashlib
import hmac
import http.client
import time
from urllib.parse import urlparse

HEADER = "X-Myskills-Signature"
SEALED = "v1"  # version du chiffrement du jeton (seal)
WINDOW = 60  # secondes d'écart admises entre le hub et la session
HOP = {"connection", "keep-alive", "proxy-authenticate", "proxy-authorization", "te", "trailer",
       "transfer-encoding", "upgrade", "host", "cookie", "authorization", "content-length", HEADER.lower()}


def _mac(key: bytes, stamp: str, method: str, path: str) -> str:
    message = f"{stamp}\n{method.upper()}\n{path}".encode()
    return base64.urlsafe_b64encode(hmac.new(key, message, hashlib.sha256).digest()).rstrip(b"=").decode()


def sign(key: bytes, method: str, path: str, now: float | None = None) -> str:
    stamp = str(int(now if now is not None else time.time()))
    return f"{stamp}.{_mac(key, stamp, method, path)}"


def _stream(key: bytes, nonce: bytes, size: int) -> bytes:
    """Flux pseudo-aléatoire : HMAC-SHA256 en mode compteur, clé propre au chiffrement dérivée de la clé de la session."""
    sub = hmac.new(key, b"myskills-jeton", hashlib.sha256).digest()
    blocks = (hmac.new(sub, nonce + n.to_bytes(4, "big"), hashlib.sha256).digest() for n in range((size + 31) // 32))
    return b"".join(blocks)[:size]


def _tag(key: bytes, nonce: bytes, sealed: bytes) -> bytes:
    """Contrôle du jeton chiffré (clé distincte) : une autre clé de session est refusée nettement."""
    sub = hmac.new(key, b"myskills-jeton-controle", hashlib.sha256).digest()
    return hmac.new(sub, nonce + sealed, hashlib.sha256).digest()[:16]


def seal(key: bytes, text: str) -> str:
    """Jeton de l'utilisateur chiffré pour la porte de la session (clé de la session) : il ne passe plus en clair sur
    le réseau entre le hub et la session (HTTP interne). Chiffré puis contrôlé (HMAC, clés dérivées distinctes) ;
    l'appel lui-même est signé, empreinte du corps comprise (/_gate/synchro?h=)."""
    import secrets
    data, nonce = text.encode("utf-8"), secrets.token_bytes(16)
    sealed = bytes(a ^ b for a, b in zip(data, _stream(key, nonce, len(data))))
    encode = lambda raw: base64.urlsafe_b64encode(raw).rstrip(b"=").decode()  # noqa: E731
    return f"{SEALED}.{encode(nonce)}.{encode(sealed)}.{encode(_tag(key, nonce, sealed))}"


def unseal(key: bytes, value: str) -> str:
    """Jeton déchiffré (seal) ; ValueError si la valeur n'en est pas un."""
    parts = str(value).split(".")
    if len(parts) != 4 or parts[0] != SEALED:
        raise ValueError("jeton chiffré illisible")
    decode = lambda text: base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))  # noqa: E731
    nonce, sealed, tag = decode(parts[1]), decode(parts[2]), decode(parts[3])
    if len(nonce) != 16 or not hmac.compare_digest(tag, _tag(key, nonce, sealed)):
        raise ValueError("jeton chiffré illisible (autre clé de session ?)")
    return bytes(a ^ b for a, b in zip(sealed, _stream(key, nonce, len(sealed)))).decode("utf-8")


def verify(key: bytes, value: str | None, method: str, path: str, now: float | None = None) -> bool:
    """Signature du hub valide pour cette méthode et ce chemin, datée de moins de WINDOW secondes."""
    if not key or not value or value.count(".") != 1:
        return False
    stamp, mac = value.split(".")
    if not stamp.isdigit() or abs((now if now is not None else time.time()) - int(stamp)) > WINDOW:
        return False
    return hmac.compare_digest(mac, _mac(key, stamp, method, path))


class Body:
    """Corps de requête lu en flux, borné à Content-Length (la connexion du navigateur reste ouverte)."""

    def __init__(self, stream, length: int):
        self.stream, self.left = stream, length

    def read(self, size: int = -1) -> bytes:
        size = self.left if size is None or size < 0 else min(size, self.left)
        data = self.stream.read(size) if size else b""
        self.left -= len(data)
        return data


def forward(handler, upstream: str, headers: dict, keep_cookie=lambda name: True,
            keep_set_cookie=lambda value: True, timeout: float = 3600, extra=()) -> None:
    """Relaie la requête de handler (BaseHTTPRequestHandler) vers upstream, réponse en flux (SSE compris).

    headers : en-têtes ajoutés (Authorization, signature...) ; keep_cookie filtre les cookies envoyés,
    keep_set_cookie ceux renvoyés au navigateur ; extra : en-têtes (nom, valeur) ajoutés à la réponse. Corps de requête à longueur connue seulement.
    """
    target = urlparse(upstream)
    if handler.headers.get("Transfer-Encoding"):
        return _plain(handler, 411, "corps de requête à longueur connue attendu\n")
    length = int(handler.headers.get("Content-Length") or 0)
    body = Body(handler.rfile, length) if length else None  # en flux : un dépôt de document ne tient pas en mémoire
    # En-têtes posés par l'appelant (signature, rôle...) : ceux du navigateur du même nom sont retirés, quelle que
    # soit leur casse, pour qu'il ne puisse ni les doubler ni les imiter.
    ours = {k.lower() for k in headers}
    sent = {k: v for k, v in handler.headers.items() if k.lower() not in HOP and k.lower() not in ours}
    cookies = [c.strip() for c in (handler.headers.get("Cookie") or "").split(";")
               if c.strip() and keep_cookie(c.strip().split("=", 1)[0])]
    if cookies:
        sent["Cookie"] = "; ".join(cookies)
    sent.update(headers)
    if length:
        sent["Content-Length"] = str(length)
    conn = http.client.HTTPConnection(target.hostname, target.port or 80, timeout=timeout)
    try:
        conn.request(handler.command, (target.path.rstrip("/") + handler.path) or "/", body=body, headers=sent)
        response = conn.getresponse()
    except OSError as error:
        conn.close()
        if body is not None and body.left:
            handler.close_connection = True  # corps non lu : la connexion du navigateur ne peut pas resservir
        if hasattr(handler, "unreachable"):  # page d'attente du hub
            return handler.unreachable(error)
        return _plain(handler, 502, f"session injoignable : {type(error).__name__}\n")
    handler.send_response(response.status)
    for key, value in response.getheaders():
        low = key.lower()
        if low == "set-cookie":
            if keep_set_cookie(value):
                handler.send_header(key, value)
        elif low not in HOP:
            handler.send_header(key, value)
    for key, value in extra:
        handler.send_header(key, value)
    if response.getheader("Content-Length") and response.getheader("Transfer-Encoding") is None:
        handler.send_header("Content-Length", response.getheader("Content-Length"))
    else:
        handler.send_header("Connection", "close")
        handler.close_connection = True
    handler.end_headers()
    try:
        while chunk := response.read1(65536):
            handler.wfile.write(chunk)
            handler.wfile.flush()
    except OSError:
        handler.close_connection = True
    conn.close()


def _plain(handler, code: int, text: str) -> None:
    body = text.encode("utf-8")
    handler.send_response(code)
    handler.send_header("Content-Type", "text/plain; charset=utf-8")
    handler.send_header("Content-Length", str(len(body)))
    handler.end_headers()
    handler.wfile.write(body)
