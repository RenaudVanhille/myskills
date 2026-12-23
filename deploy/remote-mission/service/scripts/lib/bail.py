"""Deux exemplaires du hub, un seul actif : bail Kubernetes (Lease) et étiquette que vise le Service.

L'exemplaire qui tient le bail reprend l'état gardé (lib/memoire.py), pose l'étiquette ACTIVE sur son pod et la retire
des autres : le Service ne vise que lui. L'autre attend, démarré et prêt. À l'arrêt, le bail est rendu : l'autre prend
le relais au contrôle suivant (WAIT_SECONDS) ; en cas de panne, une fois le bail resté DURATION secondes sans signe. Un
actif qui ne peut plus renouveler son bail s'arrête avant cette limite : jamais deux actifs. Bibliothèque standard.
"""

import threading
import time

ACTIVE = "myskills/hub-actif"
DURATION, RENEW_SECONDS, GIVE_UP, WAIT_SECONDS = 20, 5, 12, 2
CALL_SECONDS = 2  # deux appels par renouvellement : l'actif renonce au plus tard vers 14 s, avant DURATION


def stamp() -> str:
    now = time.time()
    return time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(now)) + f".{int(now % 1 * 1e6):06d}Z"


class Lease:
    """call(méthode, chemin, corps, patch=) : appel à l'API du cluster (KubeBackend.call), CALL_SECONDS au plus ; errors : ses erreurs ;
    pod : nom de ce pod ; peers : sélecteur d'étiquettes des pods du hub."""

    def __init__(self, call, errors, namespace: str, name: str, pod: str, peers: str, audit):
        self.call, self.errors, self.pod, self.peers, self.audit = call, errors, pod, peers, audit
        self.leases = f"/apis/coordination.k8s.io/v1/namespaces/{namespace}/leases"
        self.pods, self.name = f"/api/v1/namespaces/{namespace}/pods", name
        self.seen: tuple[str, str] = ("", "")  # titulaire et dernier renouvellement lus
        self.since = 0.0                       # depuis quand ils n'ont pas changé, à l'horloge d'ici
        self.held = 0.0                        # dernier renouvellement réussi

    def hold(self) -> bool:
        """Prend ou renouvelle le bail ; vrai s'il est à nous. resourceVersion : un autre passé avant nous l'emporte."""
        begun = time.monotonic()
        spec = {"holderIdentity": self.pod, "leaseDurationSeconds": DURATION, "renewTime": stamp()}
        try:
            found = self.call("GET", f"{self.leases}/{self.name}")
            if not found:
                done = self.call("POST", self.leases, {"apiVersion": "coordination.k8s.io/v1", "kind": "Lease",
                                                       "metadata": {"name": self.name}, "spec": spec})
            else:
                now = found.get("spec") or {}
                holder, renewed = str(now.get("holderIdentity") or ""), str(now.get("renewTime") or "")
                if holder and holder != self.pod:
                    if (holder, renewed) != self.seen:
                        self.seen, self.since = (holder, renewed), begun
                    if begun - self.since < DURATION:
                        return False
                done = self.call("PATCH", f"{self.leases}/{self.name}",
                                 {"metadata": {"resourceVersion": found["metadata"].get("resourceVersion")}, "spec": spec}, patch=True)
        except self.errors:  # injoignable, ou un autre passé avant nous
            return False
        if done is None:  # bail supprimé entre-temps
            return False
        self.held = begun
        return True

    def announce(self) -> None:
        """Service tourné vers ce pod : étiquette posée ici, retirée des autres (un ancien actif isolé la porterait encore)."""
        items = (self.call("GET", f"{self.pods}?labelSelector={self.peers}") or {}).get("items") or []
        for pod in items:
            name, labels = pod["metadata"]["name"], pod["metadata"].get("labels") or {}
            if name != self.pod and ACTIVE in labels:
                self.call("PATCH", f"{self.pods}/{name}", {"metadata": {"labels": {ACTIVE: None}}}, patch=True)
        self.call("PATCH", f"{self.pods}/{self.pod}", {"metadata": {"labels": {ACTIVE: "oui"}}}, patch=True)

    def wait(self, stop: threading.Event) -> bool:
        """Attend le bail ; faux si l'arrêt est demandé avant."""
        while not stop.is_set():
            if self.hold():
                self.audit("hub_actif", pod=self.pod)
                return True
            stop.wait(WAIT_SECONDS)
        return False

    def keep(self, stop: threading.Event, lost) -> None:
        """Renouvelle le bail et l'étiquette ; lost() si le bail est perdu ou n'a pas pu être renouvelé à temps."""
        announced, held = False, True
        while not stop.is_set():
            if not announced:
                try:
                    self.announce()
                    announced = True
                except (self.errors, KeyError, TypeError) as error:
                    self.audit("etiquette_echec", erreur=str(error)[:200])
            if stop.wait(RENEW_SECONDS if announced and held else 1):
                return
            held = self.hold()
            if not held and time.monotonic() - self.held > GIVE_UP:
                self.audit("bail_perdu", pod=self.pod)
                return lost()

    def release(self) -> None:
        """Bail rendu à l'arrêt : l'autre exemplaire n'attend pas sa fin."""
        try:
            found = self.call("GET", f"{self.leases}/{self.name}")
            if found and (found.get("spec") or {}).get("holderIdentity") == self.pod:
                self.call("PATCH", f"{self.leases}/{self.name}",
                          {"metadata": {"resourceVersion": found["metadata"].get("resourceVersion")}, "spec": {"holderIdentity": ""}},
                          patch=True)
        except self.errors as error:
            self.audit("bail_non_rendu", erreur=str(error)[:200])
