# Déploiement

AKS privé, Kubernetes et une session vus du déploiement. [Architecture](README.md).

## Azure : AKS privé (`infra/aks/`)

Azure Container Apps a été retiré : il ne route pas le nom joker des sessions. Sur Azure, le module OpenTofu crée un
cluster AKS **privé** (API sans adresse publique) : nœuds sans adresse publique mis à l'échelle selon les sessions,
Cilium pour les NetworkPolicy, adresses d'entrée et de sortie fixes, NSG qui ne laisse entrer en 443 que les plages
de `hub_allowed_ips`, zone Azure DNS (hub et `*.sessions`), identité de cert-manager limitée à la zone (certificats
Let's Encrypt par DNS-01, sans secret), images tirées de l'ACR par l'identité des nœuds. Le pipeline GitLab déploie le
chart par l'API d'Azure (runCommand), sans rien joindre dans le réseau privé, et arrête ou démarre le cluster hors des
heures d'usage. Dans le cluster, le chart pose le même déploiement que ci-dessous.

```mermaid
---
title: "Déploiement sur Azure : AKS privé (infra/aks)"
---
flowchart LR
  subgraph g1["Cluster AKS privé (CNI Overlay, Cilium, nœuds sans adresse publique)"]
    ing["Contrôleur d'Ingress (hub et *.sessions)"]
    hub["Hub et sessions (chart Helm, namespace myskills)"]
    cm["cert-manager (workload identity)"]
    rc["Pod runCommand (helm, kubectl)"]
    api["API du cluster (adresse privée seulement)"]
  end
  subgraph g2["Groupe de ressources des missions"]
    pip["Adresse d'entrée fixe (NSG : 443 depuis la liste blanche)"]
    out["Adresse de sortie fixe"]
    dnsz[("Zone Azure DNS (hub, *.sessions)")]
  end
  u(["Navigateur (plages hub_allowed_ips)"])
  acr[("ACR existant (AcrPull des nœuds)")]
  gl["GitLab (OAuth, API, git)"]
  ci["Pipeline GitLab (id_token, Entra ID)"]
  le["Let's Encrypt"]
  llm["LiteLLM ou Foundry"]
  u -->|"HTTPS"| pip
  pip -->|"443"| ing
  ing -->|"hub.host et s-ID"| hub
  hub -->|"sessions : crée, endort, supprime"| api
  rc -->|"helm upgrade (droits du namespace)"| api
  ci -->|"runCommand (API d'Azure, id_token)"| rc
  ci -->|"déclenche"| gl
  ci -->|"pousse les images (kaniko)"| acr
  cm -->|"défi DNS-01"| dnsz
  cm -->|"certificats hub et joker"| le
  hub -->|"tire les images par empreinte"| acr
  hub -->|"sorties"| out
  out -->|"OAuth, git HTTPS"| gl
  out -->|"HTTPS, clé"| llm
  classDef db fill:#dcfce7,stroke:#15803d,color:#1f2937
  classDef external fill:#f3f4f6,stroke:#6b7280,color:#1f2937,stroke-dasharray:4 3
  classDef person fill:#fef3c7,stroke:#b45309,color:#1f2937
  classDef system fill:#dbeafe,stroke:#1d4ed8,color:#1f2937
  class dnsz,acr db
  class gl,ci,le,llm external
  class u person
  class pip,ing,hub,cm,rc,api,out system
```

Image : [`deploiement/aks.png`](../../../deploy/remote-mission/docs/deploiement/aks.png)

## Kubernetes (backend `kubernetes`, chart Helm)

Par session : Secret, deux PVC, Deployment à une réplique (`Recreate`) et Service interne. Pod sans
root, sans capacité ni jeton de compte de service, volumes au groupe 10000 (`fsGroup`) ; sans DNS : les
adresses de GitLab et des modèles sont dans `/etc/hosts` (`sessions.hostAliases`, `dnsPolicy: None`).
NetworkPolicy : une session n'est joignable que par le hub et ne sort que vers GitLab et les modèles.
Le compte de service du hub crée et supprime ces objets sans pouvoir lire les Secrets. Facultatifs, absents du schéma :
le relais de sortie, le [second exemplaire du hub](../exploitation/kubernetes.md#deux-exemplaires-du-hub) et les
mesures.

```mermaid
---
title: "Déploiement sur Kubernetes (chart Helm)"
---
flowchart LR
  subgraph g1["Namespace du hub"]
    ing["Ingress hub.host et *.sessionsDomain"]
    hub["Deployment hub (compte de service, Role)"]
    sec[("Secret de session")]
    w[("PVC w-ID 5 Gio (fsGroup 10000)")]
    g[("PVC g-ID 1 Gio (porte seule)")]
    pre["DaemonSet prepull"]
  end
  subgraph g2["Pod s-ID du namespace, sans root ni DNS (hostAliases)"]
    porte["Conteneur porte (uid 10002)"]
    agent["Conteneur agent (uid 10001)"]
  end
  u(["Navigateur"])
  api["API Kubernetes"]
  gl["GitLab"]
  llm["LiteLLM ou Foundry"]
  u -->|"HTTPS"| ing
  ing -->|"tout le trafic"| hub
  hub -->|"HTTP signé HMAC"| porte
  hub -->|"crée, met à l'échelle, supprime"| api
  hub -->|"OAuth, API"| gl
  porte -->|"localhost"| agent
  porte -->|"lit"| sec
  porte -->|"monte"| g
  porte -->|"monte"| w
  agent -->|"monte"| w
  porte -->|"git HTTPS"| gl
  porte -->|"HTTPS, clé"| llm
  pre -.->|"précharge l'image"| agent
  classDef db fill:#dcfce7,stroke:#15803d,color:#1f2937
  classDef external fill:#f3f4f6,stroke:#6b7280,color:#1f2937,stroke-dasharray:4 3
  classDef person fill:#fef3c7,stroke:#b45309,color:#1f2937
  classDef system fill:#dbeafe,stroke:#1d4ed8,color:#1f2937
  class sec,w,g db
  class api,gl,llm external
  class u person
  class ing,hub,porte,agent,pre system
```

En dev local, `dev/compose.yaml` remplace GitLab et le LLM par des simulés et le backend par `static`
(une session déjà lancée par couche) ; `dev/k8s/` installe le chart sur un cluster local.
