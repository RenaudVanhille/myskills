{{- define "myskills.name" -}}{{ .Release.Name | trunc 40 | trimSuffix "-" }}{{- end }}

{{- define "myskills.labels" -}}
app.kubernetes.io/part-of: myskills-remote
app.kubernetes.io/instance: {{ .Release.Name }}
app.kubernetes.io/managed-by: {{ .Release.Service }}
helm.sh/chart: {{ .Chart.Name }}-{{ .Chart.Version }}
{{- end }}

{{- define "myskills.image" -}}{{ .Values.image.repository }}:{{ .Values.image.tag }}{{- end }}
{{- define "myskills.hubImage" -}}{{ .Values.hubImage.repository }}:{{ .Values.hubImage.tag }}{{- end }}

{{/* Fournisseur des modèles : litellm (LiteLLM d'un autre cluster) ou foundry (Azure AI Foundry, sans LiteLLM). */}}
{{- define "myskills.foundry" -}}{{ if eq (.Values.llm.provider | default "litellm") "foundry" }}true{{ end }}{{- end }}
{{- define "myskills.foundryHost" -}}{{ required "foundry.resource : nom de la ressource Azure AI Foundry" .Values.foundry.resource }}.services.ai.azure.com{{- end }}

{{/* Nom d'hôte d'une URL, sans port. */}}
{{- define "myskills.host" -}}{{ (urlParse .).host | splitList ":" | first }}{{- end }}

{{/* Volume du hub : nom à part quand il est partagé, le mode d'accès d'un PVC ne change pas. */}}
{{- define "myskills.hubVolume" -}}
{{ include "myskills.name" . }}-{{ ternary "partage" "donnees" (gt (int .Values.hub.replicas) 1) }}
{{- end }}

{{/* Configuration du hub (hub.json), validée par hub_server.py check au démarrage. */}}
{{- define "myskills.hubJson" -}}
{{- $v := .Values -}}
{{- $gitlab := trimSuffix "/" $v.gitlab.url -}}
{{- $discovery := dict "topic" $v.gitlab.discovery.topic -}}
{{- if $v.gitlab.discovery.group }}{{ $_ := set $discovery "group" $v.gitlab.discovery.group }}{{ end -}}
{{- $sessionEnv := dict "OPENCODE_CONFIG" "/etc/myskills/opencode.json" "SKILLS_MODELS" "/etc/myskills/models.json" -}}
{{- if not (include "myskills.foundry" .) }}{{ $_ := set $sessionEnv "LITELLM_BASE_URL" $v.litellm.url }}{{ end -}}
{{- $backend := dict "kind" "kubernetes" "image" (include "myskills.image" .) "namespace" .Release.Namespace
      "session_secret" $v.secrets.session "config_map" (printf "%s-sessions" (include "myskills.name" .))
      "idle_minutes" $v.sessions.idleMinutes "agent_hours" $v.sessions.agentHours "size" $v.sessions.size "git_size" $v.sessions.gitSize
      "resources" $v.sessions.resources "gate_resources" $v.sessions.gateResources "session_env" $sessionEnv -}}
{{- if and (not $v.sessions.clusterDns) $v.sessions.hostAliases }}{{ $_ := set $backend "host_aliases" $v.sessions.hostAliases }}{{ end -}}
{{- $t := $v.litellm.telemetry -}}
{{- if and (or $t.enabled $t.lens) (not (include "myskills.foundry" .)) }}{{ $_ := set $backend "telemetry" (dict "litellm" (eq $t.enabled true) "lens" (eq $t.lens true) "lens_max_content" (int ($t.lensMaxContent | default 200000)) "user" ($t.user | default "pseudonyme") "tags" ($t.tags | default list)) }}{{ if and $t.lens $t.lensUrl }}{{ $_ := set $backend.telemetry "lens_url" $t.lensUrl }}{{ end }}{{ end -}}
{{- $b := $v.litellm.budget | default dict -}}
{{- if and $b.enabled (not (include "myskills.foundry" .)) }}{{ $budget := dict "api" ($b.adminUrl | default (trimSuffix "/v1" (trimSuffix "/" $v.litellm.url))) "max_usd" $b.maxUsd "key_env" "LITELLM_API_KEY" }}{{ if $b.duration }}{{ $_ := set $budget "duration" $b.duration }}{{ end }}{{ $_ := set $backend "budget" $budget }}{{ end -}}
{{- if $v.sessions.webSearch.enabled }}
{{- $_ := set $backend "web_search" (dict "model" (ternary $v.foundry.models.moyen $v.litellm.models.moyen (not (empty (include "myskills.foundry" .)))) "max_searches" (int $v.sessions.webSearch.maxSearches) "max_runs" (int $v.sessions.webSearch.maxRuns)) }}{{ end -}}
{{- if $v.sessions.components.enabled }}{{ $_ := set $backend "components_claim" (printf "%s-composants" (include "myskills.name" .)) }}{{ end -}}
{{- if $v.sessions.storageClass }}{{ $_ := set $backend "storage_class" $v.sessions.storageClass }}{{ end -}}
{{- if $v.sessions.runtimeClassName }}{{ $_ := set $backend "runtime_class" $v.sessions.runtimeClassName }}{{ end -}}
{{- if $v.caSecret }}{{ $_ := set $backend "ca_secret" $v.caSecret }}{{ end -}}
{{- if $v.imagePullSecrets }}{{ $_ := set $backend "image_pull_secrets" (list) }}{{ range $v.imagePullSecrets }}{{ $_ := set $backend "image_pull_secrets" (append $backend.image_pull_secrets .name) }}{{ end }}{{ end -}}
{{- $config := (dict
      "missions" (dict)
      "workdir" "/var/lib/myskills-hub"
      "discovery" $discovery
      "allowed_hosts" (concat (list (include "myskills.host" $v.gitlab.url)) ($v.extraAllowedHosts | default list))
      "access" (dict "provider" "gitlab" "api" (printf "%s/api/v4" $gitlab) "token_env" "GITLAB_ACCESS_TOKEN" "read_level" $v.gitlab.readLevel "write_level" $v.gitlab.writeLevel)
      "hub" (dict
        "url" ($v.hub.url | default (printf "https://%s" $v.hub.host))
        "secure_cookies" (ne $v.hub.secureCookies false)
        "sessions_domain" $v.hub.sessionsDomain
        "login_hours" $v.hub.loginHours
        "session_cookie_minutes" $v.hub.sessionCookieMinutes
        "sweep_minutes" $v.hub.sweepMinutes
        "retention_days" $v.hub.retentionDays
        "gitlab" (dict "url" $gitlab "client_id" $v.gitlab.oauthClientId)
        "backend" $backend)) -}}
{{- if eq $v.hub.keepLogins false }}{{ $_ := set $config.hub "keep_logins" false }}{{ end -}}
{{- if gt (int $v.hub.replicas) 1 }}{{ $_ := set $config.hub "lease" (printf "%s-hub" (include "myskills.name" .)) }}{{ end -}}
{{- if $v.hub.admins }}{{ $_ := set $config.hub "admins" $v.hub.admins }}{{ end -}}
{{- if $v.layers }}{{ $_ := set $config "layers" $v.layers }}{{ end -}}
{{- if $v.defaultLayer }}{{ $_ := set $config "default_layer" $v.defaultLayer }}{{ end -}}
{{- if $v.gitlab.creation.groups }}{{ $_ := set $config "creation" (dict "groups" $v.gitlab.creation.groups "token_env" "GITLAB_CREATE_TOKEN" "level" $v.gitlab.creation.level) }}{{ end -}}
{{- if and $v.gitlab.creation.groups $v.gitlab.creation.ephemeral.enabled }}{{ $_ := set $config.creation "ephemeral" (dict "retention_days" $v.gitlab.creation.ephemeral.retentionDays) }}{{ end -}}
{{- if $v.egress.enabled }}{{ $_ := set $config "egress" (include "myskills.egressJson" . | fromJson) }}{{ end -}}
{{- toPrettyJson $config }}
{{- end }}

{{/* Configuration d'OpenCode : un seul fournisseur (LiteLLM ou Azure AI Foundry), rien ne se télécharge, shell limité. */}}
{{- define "myskills.opencodeJson" -}}
{{- $foundry := include "myskills.foundry" . -}}
{{- $id := ternary "foundry" "litellm" (not (empty $foundry)) -}}
{{- $m := ternary .Values.foundry.models .Values.litellm.models (not (empty $foundry)) -}}
{{- $models := dict -}}
{{- range $level, $alias := $m }}{{ $_ := set $models $alias (dict "name" (printf "%s (%s)" $alias (ternary "Azure AI Foundry" "LiteLLM" (not (empty $foundry))))) }}{{ end -}}
{{- $provider := dict -}}
{{- if $foundry -}}
{{- /* API Anthropic de Foundry : clé en x-api-key (fournisseur Anthropic d'OpenCode) et en api-key (Azure). */ -}}
{{- $provider = dict "name" "Azure AI Foundry" "package" "aisdk:@ai-sdk/anthropic"
      "settings" (dict "baseURL" (printf "https://%s/anthropic/v1" (include "myskills.foundryHost" .)) "apiKey" "{env:ANTHROPIC_FOUNDRY_API_KEY}")
      "headers" (dict "api-key" "{env:ANTHROPIC_FOUNDRY_API_KEY}") "models" $models -}}
{{- else -}}
{{- $provider = dict "name" "LiteLLM" "package" "aisdk:@ai-sdk/openai-compatible"
      "settings" (dict "baseURL" "{env:LITELLM_BASE_URL}" "apiKey" "{env:LITELLM_API_KEY}") "models" $models -}}
{{- end -}}
{{- /* Format d'OpenCode 2.x : un seul fournisseur autorisé, ni recherche web, ni intégration, ni MCP ; sous-agents
      imbriqués sur 3 niveaux (orientation, workflow, agent d'une étape, lot d'un autre niveau), 1 par défaut.
      Règles shell remplacées par la porte : celles de la couche et la lecture commune (layers/lecture.json). */ -}}
{{- $permissions := list (dict "action" "edit" "resource" "*" "effect" "allow") (dict "action" "webfetch" "resource" "*" "effect" "deny")
      (dict "action" "shell" "resource" "*" "effect" "deny") -}}
{{- range list "uv run *" }}{{ $permissions = append $permissions (dict "action" "shell" "resource" . "effect" "allow") }}{{ end -}}
{{- toPrettyJson (dict
      "$schema" "https://opencode.ai/config.json"
      "providers" (dict $id $provider)
      "policies" (list (dict "action" "provider.use" "resource" "*" "effect" "deny") (dict "action" "provider.use" "resource" $id "effect" "allow")
                       (dict "action" "websearch.use" "resource" "*" "effect" "deny") (dict "action" "integration.connect" "resource" "*" "effect" "deny")
                       (dict "action" "mcp.use" "resource" "*" "effect" "deny"))
      "model" (dict "providerID" $id "model" $m.moyen)
      "agents" (dict "title" (dict "model" (dict "providerID" $id "model" $m.simple)))
      "update" "disable"
      "share" "disabled"
      "experimental" (dict "subagent_depth" 3)
      "permissions" $permissions) }}
{{- end }}

{{/* Modèle de chaque niveau des agents de myskills (install.py sync --models). */}}
{{- define "myskills.modelsJson" -}}
{{- $foundry := include "myskills.foundry" . -}}
{{- $id := ternary "foundry" "litellm" (not (empty $foundry)) -}}
{{- $m := ternary .Values.foundry.models .Values.litellm.models (not (empty $foundry)) -}}
{{- toPrettyJson (dict
      "opencode" (dict "simple" (printf "%s/%s" $id $m.simple) "moyen" (printf "%s/%s" $id $m.moyen) "complexe" (printf "%s/%s" $id $m.complexe))
      ) }}
{{- end }}

{{/* Montage de l'autorité interne et fichier des autorités (image + interne), construit au démarrage. */}}
{{- define "myskills.caInit" -}}
- name: ca-bundle
  image: {{ include "myskills.hubImage" . }}
  command: ["sh", "-c", "cat /etc/ssl/certs/ca-certificates.crt /etc/myskills-ca/*.crt > /ca/ca-bundle.crt"]
  securityContext: {allowPrivilegeEscalation: false, capabilities: {drop: [ALL]}}
  resources: {requests: {cpu: 10m, memory: 16Mi}, limits: {memory: 64Mi}}
  volumeMounts:
    - {name: ca, mountPath: /etc/myskills-ca, readOnly: true}
    - {name: ca-bundle, mountPath: /ca}
{{- end }}

{{- define "myskills.dnsEgress" -}}
- to:
    - namespaceSelector: {}
      podSelector:
        matchLabels: {k8s-app: kube-dns}
  ports: [{port: 53, protocol: UDP}, {port: 53, protocol: TCP}]
{{- end }}

{{/* Sortie vers GitLab : ses adresses (gitlab.cidrs), sinon Internet en 443 hors plages internes (hub seulement :
     les sessions passent alors par le relais de sortie). */}}
{{- define "myskills.gitlabEgress" -}}
{{- if .Values.gitlab.cidrs }}
- to:
    {{- range .Values.gitlab.cidrs }}
    - ipBlock: {cidr: {{ . }}}
    {{- end }}
  ports: [{port: 443}]   # HTTPS seul : ni SSH ni autre port vers GitLab
{{- else }}
- to:
    {{- range .Values.egress.internetCidrs }}
    - ipBlock:
        cidr: {{ . }}
        except: {{- toYaml $.Values.egress.exceptCidrs | nindent 10 }}
    {{- end }}
  ports: [{port: 443}]
{{- end }}
{{- end }}

{{/* Modèles : LiteLLM ou Azure AI Foundry (adresses, nom d'hôte, port). */}}
{{/* Hôte de LiteLLM Lens quand il diffère de LiteLLM (litellm.telemetry.lensUrl, traces activées), sinon vide. */}}
{{- define "myskills.lensHost" -}}{{ $t := .Values.litellm.telemetry }}{{ if and $t.lens $t.lensUrl (not (include "myskills.foundry" .)) }}{{ include "myskills.host" $t.lensUrl }}{{ end }}{{- end }}

{{- define "myskills.llmHost" -}}{{ if include "myskills.foundry" . }}{{ include "myskills.foundryHost" . }}{{ else }}{{ include "myskills.host" .Values.litellm.url }}{{ end }}{{- end }}

{{/* Section egress de hub.json : relais de sortie du namespace ; GitLab et modèles dans la porte quand ils n'ont
     pas d'adresses fixes, directs (NO_PROXY) sinon. */}}
{{- define "myskills.egressJson" -}}
{{- $v := .Values -}}
{{- $llm := ternary $v.foundry $v.litellm (not (empty (include "myskills.foundry" .))) -}}
{{- $gate := $v.egress.gate | default list -}}
{{- $direct := $v.egress.direct | default list -}}
{{- if $v.gitlab.cidrs }}{{ $direct = append $direct (include "myskills.host" $v.gitlab.url) }}{{ else }}{{ $gate = append $gate (include "myskills.host" $v.gitlab.url) }}{{ end -}}
{{- if $llm.cidrs }}{{ $direct = append $direct (include "myskills.llmHost" .) }}{{ else }}{{ $gate = append $gate (include "myskills.llmHost" .) }}{{ end -}}
{{- if include "myskills.lensHost" . }}{{ if $v.litellm.telemetry.lensCidrs }}{{ $direct = append $direct (include "myskills.lensHost" .) }}{{ else }}{{ $gate = append $gate (include "myskills.lensHost" .) }}{{ end }}{{ end -}}
{{- $egress := dict "proxy" (printf "http://%s-egress.%s.svc.cluster.local:%v" (include "myskills.name" .) .Release.Namespace $v.egress.port)
      "gate" ($gate | uniq) "direct" ($direct | uniq) "ports" $v.egress.ports "max_connections" $v.egress.maxConnections -}}
{{- if $v.egress.hosts }}{{ $_ := set $egress "hosts" $v.egress.hosts }}{{ end -}}
{{- if $v.egress.catalog }}{{ $_ := set $egress "catalog" $v.egress.catalog }}{{ end -}}
{{- toJson $egress }}
{{- end }}
