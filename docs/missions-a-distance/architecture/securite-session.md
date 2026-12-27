# Sécurité de la session

Ce qui protège une mission dans sa session. [Architecture](README.md).

Après l'audit de sécurité de décembre 2026 (PR #181, #186 à #190) :

- **Sans root** : porte (uid 10002) et agent (uid 10001) en deux conteneurs ; seule la porte monte l'état
  git et tient la clé de la session. Python, outils et dépôt de l'image appartiennent à root : la porte et
  l'agent ne peuvent que les lire. L'ancienne session à un conteneur (porte root) reste possible
  (`root_gate`), à éviter.
- **Clé du modèle dans la porte** : relais LLM (127.0.0.1:8081), qui refuse les outils exécutés par le
  fournisseur ; l'agent n'a qu'une valeur de substitution.
- **Jeton GitLab chiffré** entre le hub et la porte avec la clé de la session ; jamais écrit, jamais chez
  l'agent.
- **Gardes de la configuration d'OpenCode** (`opencode.json`, `.opencode/` du projet) remises à chaque
  tour de sauvegarde automatique ; **liens symboliques** de l'agent jamais suivis par la porte,
  même posés entre le contrôle du chemin et la lecture (chaque dossier est ouvert depuis le précédent).
- **CSP** des pages d'OpenCode limitée à l'origine de la session : une image Markdown d'une réponse ne
  fait plus sortir de contenu vers un hôte tiers.
- **Machine virtuelle par session, facultative** (`sessions.runtimeClassName`, [Kata Containers](https://katacontainers.io)) :
  chaque session a son propre noyau ; une faille du noyau exploitée dans l'une n'atteint ni le nœud ni les autres.
  Mise en place : [AKS](../exploitation/aks.md#sessions-isolées-dans-une-machine-virtuelle).
- **Sans DNS** : `hostAliases` dans le pod de session (`dnsPolicy: None`).

```mermaid
---
title: "Une session : deux conteneurs sans root"
---
flowchart TD
  subgraph g1["Session sans root"]
    porte["Conteneur porte, uid 10002 : signature, filtre, état git, relais LLM"]
    agent["Conteneur agent, uid 10001 : agent_entry.py, OpenCode et skills"]
    lanc[("Dossier de lancement (launch.json, écrit par la porte)")]
    w[("Espace w-ID (groupe 10000)")]
    g[("État git g-ID (porte seule)")]
    gardes["Gardes OpenCode : montages en lecture seule dans l'agent"]
  end
  hub["Hub"]
  gl["GitLab"]
  llm["LiteLLM ou Foundry"]
  hub -->|"HTTP signé, jeton chiffré"| porte
  porte -->|"écrit"| lanc
  agent -->|"lit"| lanc
  porte -->|"127.0.0.1:4096, mot de passe"| agent
  agent -->|"modèles par 127.0.0.1:8081, sans clé"| porte
  porte -->|"HTTPS, clé"| llm
  porte -->|"git, jeton en mémoire"| gl
  porte -->|"historique"| g
  porte -->|"commits, dépôts"| w
  agent -->|"lit, écrit"| w
  classDef alert fill:#fee2e2,stroke:#b91c1c,color:#1f2937
  classDef db fill:#dcfce7,stroke:#15803d,color:#1f2937
  classDef external fill:#f3f4f6,stroke:#6b7280,color:#1f2937,stroke-dasharray:4 3
  classDef system fill:#dbeafe,stroke:#1d4ed8,color:#1f2937
  class gardes alert
  class lanc,w,g db
  class gl,llm external
  class hub,porte,agent system
```

Image : [`deploiement/session.png`](../../../deploy/remote-mission/docs/deploiement/session.png)
