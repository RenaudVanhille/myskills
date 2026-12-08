# Images des sessions du hub des missions (une app Container Apps ou un Deployment Kubernetes par session) :
# une base commune et une couche par méthode (layers/<id>/layer.json), chacune une cible de ce fichier.
#
#   base      OpenCode, uv et Python, git, ripgrep, la porte de la session (session_entry.py) et l'aperçu des
#             fichiers ; aucune méthode. Pas une image de session à elle seule.
#   bmad      base + projet type BMAD 7 (method, tea) et paquets Python de ses scripts : environ 20 Mo de plus.
#   myskills  base + tout ce que les skills de myskills utilisent (rendus, navigateur, LibreOffice, OCR, modèles
#             locaux Docling et Whisper) : plusieurs Go. Cible par défaut (dernière du fichier).
#
# Chaque session travaille hors ligne : tout est préparé ici. La porte tourne en root pour lancer OpenCode sous
# le compte myskills : l'agent ne lit ni la clé de la session, ni le jeton de l'utilisateur, ni l'état git.
# WORKSPACE et GIT_STATE sont montés sur deux volumes persistants (Azure Files, PVC, volumes Docker en dev).
# La couche de l'image (SESSION_LAYER) fixe skills, consignes, commandes du shell et démarrage.
# Contexte de construction : la racine du dépôt myskills.
#
#   docker build -f deploy/remote-mission/Dockerfile -t registry.exemple.local/myskills/session:X.Y.Z .
#   docker build -f deploy/remote-mission/Dockerfile --target bmad -t registry.exemple.local/myskills/session-bmad:X.Y.Z .
#
# Arguments : versions épinglées (à relire à chaque mise à jour) et skill externe markdown-to-pptx
# (dépôt git du plugin powerpoint-skill, facultatif : sans lui, l'export PowerPoint est signalé absent).

# ---------------------------------------------------------------------------------------------------------
# Images de base et outils téléchargés épinglés par empreinte (chaîne d'approvisionnement) : une mise à jour
# change la version ET l'empreinte, relues en revue.
FROM ghcr.io/astral-sh/uv:0.13.13@sha256:b22461f453ec935bce4a4c3f81f6a0b108868936a28d19ba268187a561bb27af AS uv
FROM node:22-bookworm-slim@sha256:be979e5523c76fa4d5ca4ebd3099078f220aa47ec39c48ad5b5df9314debd6eb AS base

# Agent : OpenCode 2.x (licence MIT, paquet @opencode/cli) par défaut ; Claude Code en plus si
# CLAUDE_CODE_VERSION est donné. Seul le binaire de la plateforme est installé (le paquet @opencode/cli en
# tire quatre, 1,1 Go) : linux-x64, ou linux-x64-baseline pour un processeur sans AVX2.
ARG OPENCODE_VERSION=2.4.3
ARG OPENCODE_TARGET=linux-x64
ARG CLAUDE_CODE_VERSION=""
# Aperçu des fichiers de la mission dans la session (Markdown, schémas Mermaid), servi par la porte.
ARG MARKED_VERSION=18.2.0
ARG DOMPURIFY_VERSION=3.4.17
ARG MERMAID_VERSION=12.3.0
# Plugin OpenCode de LiteLLM Lens (MIT, sans dépendance), épinglé par commit ; servi seulement si la
# télémétrie Lens est activée (hub.backend.telemetry.lens). Vide : non installé.
ARG LENS_PLUGIN_COMMIT=30861bba9ee7c22dcfd4ae4c6da3d3258bd906ff

# Caches hors du HOME (le HOME de l'agent est sur le volume de la session) : partagés, en lecture seule à l'usage.
# Python et outils de uv à root : seul le cache (environnements des scripts) est à l'agent ; la porte ne s'en sert
# pas (UV_NO_CACHE), un Python ou un outil changé par l'agent ne s'exécuterait jamais pour elle.
ENV UV_PYTHON_INSTALL_DIR=/opt/uv/python \
    UV_CACHE_DIR=/opt/uv/cache \
    UV_TOOL_DIR=/opt/uv/tools \
    UV_TOOL_BIN_DIR=/usr/local/bin \
    UV_LINK_MODE=copy \
    LANG=C.UTF-8

# Outils système communs : git (porte de la session), ripgrep (outils glob et grep d'OpenCode : sans lui,
# OpenCode le télécharge depuis GitHub, ce qui échoue hors ligne).
RUN apt-get update && apt-get install -y --no-install-recommends git ripgrep ca-certificates curl \
    && rm -rf /var/lib/apt/lists/*

# Compte de l'agent et dossiers qu'il remplit à la construction, avant d'y écrire : un `chown -R` après
# coup recopierait dans une nouvelle couche tout ce que root y a mis (Python, cache uv). Compte de la porte
# (porte, uid 10002) pour une session sans root, porte et agent en deux conteneurs ; groupe de la session (10000)
# commun aux deux, pour l'espace de la mission. Image de la porte sur Azure Container Apps : Dockerfile.porte.
RUN groupadd --gid 10000 session \
    && useradd --create-home --uid 10001 --groups session myskills \
    && useradd --uid 10002 --no-create-home --home-dir /nonexistent --shell /usr/sbin/nologin --groups session porte \
    && mkdir -p /opt/uv/cache /work \
    && chown myskills /opt/uv/cache /work

# uv (binaires de l'image officielle épinglée, sans script d'installation), Python, OpenCode. Cache npm vidé.
COPY --from=uv /uv /uvx /usr/local/bin/
RUN uv python install 3.12 \
    && npm install -g "@opencode/cli-${OPENCODE_TARGET}@${OPENCODE_VERSION}" \
    && ln -s "$(npm root -g)/@opencode/cli-${OPENCODE_TARGET}/bin/opencode" /usr/local/bin/opencode \
    && opencode --version \
    && if [ -n "$CLAUDE_CODE_VERSION" ]; then npm install -g "@anthropic-ai/claude-code@${CLAUDE_CODE_VERSION}"; fi \
    && npm cache clean --force \
    && chown -R myskills /opt/uv/cache \
    && rm -rf /root/.cache /tmp/*

# Porte de la session, manifestes des couches et validation des descriptions (spec_schema.py), à root :
# l'agent (myskills) ne peut changer ni la porte, ni les pages qu'elle sert, ni les règles de sa couche.
COPY shared/scripts/spec_schema.py /opt/myskills/shared/scripts/spec_schema.py
COPY deploy/remote-mission /opt/myskills/deploy/remote-mission
# Bibliothèques de l'aperçu (fichiers seuls, sans dépendances ; empreintes du registre vérifiées par npm pack).
RUN mkdir -p /opt/myskills-viewer /tmp/viewer && cd /tmp/viewer \
    && npm pack --silent "marked@${MARKED_VERSION}" "dompurify@${DOMPURIFY_VERSION}" "mermaid@${MERMAID_VERSION}" \
    && tar -xzOf "marked-${MARKED_VERSION}.tgz" package/lib/marked.umd.js > /opt/myskills-viewer/marked.umd.js \
    && tar -xzOf "dompurify-${DOMPURIFY_VERSION}.tgz" package/dist/purify.min.js > /opt/myskills-viewer/purify.min.js \
    && tar -xzOf "mermaid-${MERMAID_VERSION}.tgz" package/dist/mermaid.min.js > /opt/myskills-viewer/mermaid.min.js \
    && cd / && rm -rf /tmp/viewer && npm cache clean --force && chmod 644 /opt/myskills-viewer/* \
    && chown -R root:root /opt/myskills && chmod -R go-w /opt/myskills \
    && if [ -n "$LENS_PLUGIN_COMMIT" ]; then \
         git init -q /tmp/lens && git -C /tmp/lens fetch -q --depth 1 https://github.com/BerriAI/litellm-lens-plugins.git "$LENS_PLUGIN_COMMIT" \
         && git -C /tmp/lens checkout -q FETCH_HEAD && test "$(git -C /tmp/lens rev-parse HEAD)" = "$LENS_PLUGIN_COMMIT" \
         && cp -r /tmp/lens/opencode /opt/litellm-lens-opencode && rm -rf /tmp/lens /opt/litellm-lens-opencode/test \
         && chown -R root:root /opt/litellm-lens-opencode && chmod -R go-w /opt/litellm-lens-opencode; fi \
    && mkdir -p /var/lib/myskills-git /workspace && chmod 700 /var/lib/myskills-git

ENV WORKSPACE=/workspace \
    GIT_STATE=/var/lib/myskills-git \
    AGENT_USER=myskills \
    VIEWER_LIBS=/opt/myskills-viewer \
    PORT=8080
EXPOSE 8080
ENTRYPOINT ["uv", "run", "/opt/myskills/deploy/remote-mission/service/scripts/session_entry.py", "serve"]

# ---------------------------------------------------------------------------------------------------------
# Couche BMAD (layers/bmad/layer.json) : la mission est un projet BMAD 7 dont skills (.agents/skills) et
# configuration (_bmad/) sont commités avec elle ; la session les lit dans le dépôt. L'image garde un projet type
# (modules method et tea, réponses en français), installé ici sans question par l'installeur de BMAD et copié par
# la porte dans une mission qui n'a pas encore _bmad. Les scripts de BMAD se lancent par `uv run --no-cache` :
# leurs paquets (PyYAML, Jinja2) sont téléchargés ici en roues, que uv trouve hors ligne par
# UV_FIND_LINKS, même sans cache. Cache uv de la construction à part : celui de l'image reste au compte de l'agent.
FROM base AS bmad
ARG BMAD_VERSION=7.1.0
# Projet type posé dans une mission sans _bmad : skills des modules method et tea (copiés, verrou skills-lock.json),
# puis _bmad/ créé par setup.py de BMAD sans question (réponses par défaut, documents et échanges en français).
# {project} de _bmad/config.toml prend le nom du projet GitLab à la première copie (fill de la couche).
RUN export UV_CACHE_DIR=/tmp/bmad-uv \
    && mkdir -p /opt/layer/bmad/projet \
    && cd /opt/layer/bmad/projet \
    && npx -y "bmad-method@${BMAD_VERSION}" install -d . -m method,tea -t opencode -y --copy --no-telemetry \
    && test -f .agents/skills/bmad/SKILL.md \
    && printf '[modules."core-tools"]\n"design_system" = ""\n[modules."method"]\n"repo_topology" = "monorepo"\n' > /tmp/bmad-answers.toml \
    && uv run --quiet --no-cache .agents/skills/bmad/scripts/setup.py --project-root . --skill .agents/skills/bmad \
           --root .agents/skills --module-answers /tmp/bmad-answers.toml > /dev/null \
    && test -f _bmad/config.toml \
    && sed -i -e 's/^project_name = .*/project_name = "{project}"/' \
           -e 's/^\[core\]$/[core]\ncommunication_language = "Français"\ndocument_output_language = "Français"/' _bmad/config.toml \
    && grep -q '^project_name = "{project}"' _bmad/config.toml \
    && for script in .agents/skills/*/scripts/*.py _bmad/scripts/*.py _bmad/*/scripts/*.py; do \
           [ -f "$script" ] && uv export --quiet --script "$script" --no-header --no-hashes --python 3.12 2>/dev/null; \
       done | grep -vE '^[[:space:]]*(#|$)' | sort -u > /tmp/bmad-requirements.txt \
    && uvx --python 3.12 pip download --quiet --only-binary=:all: -r /tmp/bmad-requirements.txt -d /opt/layer/bmad/wheels \
    && chown -R root:root /opt/layer && chmod -R go-w /opt/layer \
    && npm cache clean --force && rm -rf /tmp/bmad-uv /tmp/bmad-requirements.txt /tmp/bmad-answers.toml /root/.cache /root/.npm
# Ajouts du projet type (layers/bmad/projet, relus et commités ici) : AGENTS.md aux règles de Karpathy
# (forrestchang/andrej-karpathy-skills 2c60614, MIT) et skill ponytail (DietrichGebert/ponytail ebd8654, MIT).
COPY --chown=root:root deploy/remote-mission/layers/bmad/projet/ /opt/layer/bmad/projet/
RUN test -f /opt/layer/bmad/projet/AGENTS.md && test -f /opt/layer/bmad/projet/.agents/skills/ponytail/SKILL.md \
    && chmod -R go-w /opt/layer/bmad/projet
# À l'usage : rien ne se télécharge (UV_PYTHON : les roues sont celles de Python 3.12).
ENV SESSION_LAYER=bmad \
    UV_PYTHON=3.12 \
    UV_FIND_LINKS=/opt/layer/bmad/wheels \
    UV_OFFLINE=1 \
    OPENCODE_DISABLE_AUTOUPDATE=true \
    OPENCODE_DISABLE_MODELS_FETCH=true \
    OPENCODE_DISABLE_LSP_DOWNLOAD=true

# ---------------------------------------------------------------------------------------------------------
# Couche myskills (layers/myskills/layer.json) : cible par défaut.
FROM base AS myskills

ARG DRAWIO_VERSION=26.0.9
ARG DRAWIO_SHA256=fce4dea279c7bbac42e5402c09decf6119ad86c29df276f454bb6af6b047069c
ARG LIKEC4_VERSION=1.61.1
ARG GRAPHIFY_VERSION=0.9.128
ARG MD2PPTX_REPO=""
ARG MD2PPTX_REF=main

# UV_TORCH_BACKEND=cpu : les nœuds n'ont pas de GPU ; uv prend torch et torchvision (tirés par Docling)
# sur l'index CPU de PyTorch (hôtes download.pytorch.org et download-r2.pytorch.org, qui sert les roues :
# à la construction seulement), sans les paquets NVIDIA/CUDA ni triton de PyPI (environnement Docling
# de 5,9 Go à 1,5 Go). Gardé à l'usage, pour que uvx retrouve hors ligne l'environnement préparé ici.
# MYSKILLS_BROWSER : un seul Chromium sans fenêtre pour les scripts et LikeC4 (voir le préchargement).
ENV SESSION_LAYER=myskills \
    UV_TORCH_BACKEND=cpu \
    MYSKILLS_BROWSER=/opt/pw-browsers/chrome-headless-shell \
    XDG_CACHE_HOME=/opt/myskills-cache \
    PLAYWRIGHT_BROWSERS_PATH=/opt/pw-browsers \
    MYSKILLS_NO_SANDBOX=1

# Outils système : OCR (Tesseract fr/en), LibreOffice sans interface (PDF, relecture des .docx), écran
# virtuel pour draw.io (xvfb), Graphviz (mise en page de LikeC4, qui l'exige dans un conteneur), polices des
# rendus, bibliothèques d'Electron, libatomic1 (requise par le Node embarqué de Playwright, absente de l'image slim).
RUN apt-get update && apt-get install -y --no-install-recommends \
        xvfb xauth libatomic1 graphviz \
        tesseract-ocr tesseract-ocr-fra tesseract-ocr-eng \
        libreoffice-writer-nogui libreoffice-impress-nogui libreoffice-calc-nogui \
        fonts-dejavu fonts-liberation fonts-noto-core fonts-noto-color-emoji \
        libgtk-3-0 libnotify4 libnss3 libxss1 libxtst6 libatspi2.0-0 libsecret-1-0 libgbm1 libasound2 \
    && curl -fsSL -o /tmp/drawio.deb \
        "https://github.com/jgraph/drawio-desktop/releases/download/v${DRAWIO_VERSION}/drawio-amd64-${DRAWIO_VERSION}.deb" \
    && echo "${DRAWIO_SHA256}  /tmp/drawio.deb" | sha256sum -c - \
    && apt-get install -y --no-install-recommends /tmp/drawio.deb \
    && rm -rf /tmp/drawio.deb /var/lib/apt/lists/*

# Dossiers que l'agent remplit à la construction, avant d'y écrire (voir la base).
RUN mkdir -p /opt/myskills-cache /opt/pw-browsers /opt/md2pptx \
    && chown myskills /opt/myskills-cache /opt/pw-browsers /opt/md2pptx

# LikeC4, graphify (skill externe de revue), dépendances de Chromium. À la construction, uv lie les fichiers
# de son cache dans les environnements (liens physiques, dans la même couche) au lieu de les copier : chaque
# paquet n'est stocké qu'une fois.
RUN export UV_LINK_MODE=hardlink \
    && npm install -g "likec4@${LIKEC4_VERSION}" \
    && uv tool install "graphifyy==${GRAPHIFY_VERSION}" \
    && uvx playwright install-deps chromium \
    && npm cache clean --force \
    && chown -R myskills /opt/uv/cache \
    && rm -rf /var/lib/apt/lists/* /root/.cache /tmp/*

# Dossiers de /opt/myskills créés par la base (à root) ouverts à l'agent le temps de la construction ;
# la porte et les règles des couches repassent à root à la fin.
RUN find /opt/myskills -type d -exec chown myskills {} +
COPY --chown=myskills . /opt/myskills
USER myskills
WORKDIR /home/myskills

# Skill externe markdown-to-pptx (facultatif) : trouvé par MD2PPTX_SKILL.
RUN if [ -n "$MD2PPTX_REPO" ]; then git clone --depth 1 --branch "$MD2PPTX_REF" "$MD2PPTX_REPO" /opt/md2pptx; fi
ENV MD2PPTX_SKILL=/opt/md2pptx

# Préchargement : paquets JavaScript des rendus et modèles locaux (Docling, Whisper) depuis leurs
# sources épinglées, empreintes vérifiées ; navigateur de Playwright ; environnements uv de chaque
# script (dépendances PEP 723) ; Docling lui-même, que convert.py lance par uvx dans la version
# épinglée (DOCLING_VERSION) et avec les mêmes arguments (sans RapidOCR, avec OpenCV), avec torch CPU
# (la construction échoue si torch CUDA ou RapidOCR s'y trouve) : sans lui, hors ligne, la conversion se
# replie sur MarkItDown. Les skills
# et agents sont copiés pour OpenCode à chaque démarrage de la session (session_entry.py, install.py
# sync). Puis état des outils (informatif). Le navigateur s'installe avant : doctor.py échoue si un
# outil obligatoire manque. Un seul navigateur : le Chromium sans fenêtre (headless shell, les rendus
# n'ouvrent jamais de fenêtre) de la révision qu'attend le Playwright embarqué par LikeC4, installé par
# son CLI ; les scripts Python le lancent par MYSKILLS_BROWSER (lien stable vers son exécutable), au lieu
# d'une seconde révision pour leur propre Playwright (environ 275 Mo).
RUN export UV_LINK_MODE=hardlink \
    && node "$(npm root -g)/likec4/node_modules/playwright/cli.js" install --only-shell chromium \
    && ln -s "$(ls -d /opt/pw-browsers/chromium_headless_shell-*/chrome-headless-shell-linux64/chrome-headless-shell | head -n 1)" "$MYSKILLS_BROWSER" \
    && test "$(ls -d /opt/pw-browsers/chromium_headless_shell-* | wc -l)" = 1 \
    && "$MYSKILLS_BROWSER" --version \
    && uv run /opt/myskills/skills/check-prerequisites/scripts/doctor.py tout --prefetch \
    && for script in /opt/myskills/skills/*/scripts/*.py; do \
           uv sync --quiet --script "$script"; \
       done \
    && DOCLING_VERSION="$(sed -n 's/^DOCLING_VERSION = "\(.*\)"$/\1/p' /opt/myskills/skills/doc-to-markdown/scripts/convert.py)" \
    && test -n "$DOCLING_VERSION" \
    && uvx --from "docling==${DOCLING_VERSION}" --overrides /opt/myskills/skills/doc-to-markdown/scripts/docling-overrides.txt \
           --with opencv-python-headless python -c "import docling, torch, importlib.util as u; assert torch.version.cuda is None, 'torch CUDA installé'; assert u.find_spec('rapidocr') is None, 'RapidOCR installé'" \
    && npm cache clean --force \
    && (uv run /opt/myskills/skills/check-prerequisites/scripts/doctor.py tout || true)

# À l'usage : rien ne se télécharge (uv, rendus, modèles).
ENV UV_OFFLINE=1 \
    MYSKILLS_OFFLINE=1 \
    HF_HUB_OFFLINE=1 \
    OPENCODE_DISABLE_AUTOUPDATE=true \
    OPENCODE_DISABLE_MODELS_FETCH=true \
    OPENCODE_DISABLE_LSP_DOWNLOAD=true

# Tout le dépôt à root (recopié par COPY . avec le reste du dépôt, environ 15 Mo) : l'agent ne peut changer ni la
# porte, ni les pages qu'elle sert, ni les règles des couches, ni les skills et install.py que la porte lance
# (install.py sync à chaque démarrage). Caches de la construction (/opt/myskills-cache, cache uv) gardés à l'agent.
USER root
RUN chown -R root:root /opt/myskills && chmod -R go-w /opt/myskills
