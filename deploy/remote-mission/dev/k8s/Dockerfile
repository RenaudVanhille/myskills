# Image des services simulés du dev Kubernetes : GitLab (OAuth, API, dépôts en HTTP), LLM, relais.
# Construite par dev/k8s/demarrer.sh depuis la racine du dépôt ; jamais en production.
FROM python:3.12-slim@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016
RUN apt-get update && apt-get install -y --no-install-recommends git && rm -rf /var/lib/apt/lists/*
COPY deploy/remote-mission/dev/gitlab_simule.py deploy/remote-mission/dev/llm_simule.py deploy/remote-mission/dev/k8s/relais_tcp.py /app/
RUN useradd -u 10002 -m simule && mkdir /depots && chown simule /depots
USER 10002
WORKDIR /app
