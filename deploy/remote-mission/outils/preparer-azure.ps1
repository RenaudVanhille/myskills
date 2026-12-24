<#
.SYNOPSIS
Partie manuelle du déploiement AKS des missions (cible azure de .gitlab-ci.yml), celle qu'OpenTofu et Helm ne
portent pas. Même rôle et mêmes étapes que preparer-azure.sh (Windows PowerShell 5.1 ou PowerShell 7).

.DESCRIPTION
Coffre et clé de l'état, identité fédérée de la CI et ses rôles, réglages et variables du projet GitLab, rôles posés
à la main (assign_roles = false), socle et namespace du cluster, secrets du Key Vault, bilan (serveurs DNS à
déclarer, adresses, valeurs de mes-valeurs.yaml). Chaque étape vérifie avant d'écrire : on peut la relancer sans
risque. Aucun secret en argument de commande ni dans l'historique.

  .\preparer-azure.ps1 ETAPE... [-Config FICHIER] [-Simulation] [-RemplacerSecrets] [-SansSocle]

Étapes, dans l'ordre :
  avant    = etat + gitlab        avant le premier azure:plan / azure:apply du pipeline
  apres    = roles + cluster + secrets + gitlab + bilan     après azure:apply (relancer après chaque azure:apply
             tant qu'une étape signale une ressource absente)
  etat     groupe, Key Vault et clé de chiffrement de l'état OpenTofu (state_key_vault_uri, state_key_name)
  gitlab   chemin du pipeline, branche, étiquettes v* et environnement protégés, identifiant fédéré de ces étiquettes,
           variables CI/CD, pipelines planifiés
  roles    rôles de assign_roles = false, coffre des secrets, droits de la CI limités au namespace
  cluster  socle (Traefik, cert-manager) et namespace, par az aks command invoke (cluster privé)
  secrets  les 6 secrets du hub dans le Key Vault (2 tirés au hasard, 4 demandés sans écho)
  bilan    enregistrements NS à créer chez le registraire, adresses, valeurs à reporter dans mes-valeurs.yaml

-Config : fichier JSON (preparer-azure.example.json), défaut preparer-azure.json du dossier courant ; chemins
relatifs à ce fichier. -Simulation : lit Azure et GitLab mais n'écrit rien. -RemplacerSecrets : réécrit aussi les
secrets présents (rotation). -SansSocle : étape cluster sans réinstaller le socle.
Prérequis : az (az login, compte administrateur), glab (glab auth login --hostname <gitlab>).
Code 0 : étapes faites ; 1 : erreur.
#>
param(
  [Parameter(Position = 0, ValueFromRemainingArguments = $true)][string[]]$Etapes,
  [string]$Config = "preparer-azure.json",
  [switch]$Simulation,
  [switch]$RemplacerSecrets,
  [switch]$SansSocle
)
$ErrorActionPreference = "Stop"
Set-StrictMode -Version 2.0
$Utf8 = New-Object System.Text.UTF8Encoding $false
[Console]::OutputEncoding = $Utf8
$Ici = $PSScriptRoot
$Racine = (Resolve-Path (Join-Path $Ici "../../..")).Path

function Erreur([string]$Message) { [Console]::Error.WriteLine("ERREUR : $Message"); exit 1 }
function Info([string]$Message) { Write-Host "== $Message" }
function Note([string]$Message) { Write-Host "   $Message" }

$liste = @()
foreach ($e in @($Etapes | Where-Object { $_ })) {
  switch ($e) {
    "avant" { $liste += "etat", "gitlab" }
    "apres" { $liste += "roles", "cluster", "secrets", "gitlab", "bilan" }
    { $_ -in "etat", "gitlab", "roles", "cluster", "secrets", "bilan" } { $liste += $e }
    default { Erreur "argument inconnu : $e (étapes : avant, apres, etat, gitlab, roles, cluster, secrets, bilan)" }
  }
}
if (-not $liste) { Erreur "aucune étape : .\preparer-azure.ps1 avant | apres | etat gitlab roles cluster secrets bilan" }
if (-not (Get-Command az -ErrorAction SilentlyContinue)) { Erreur "az introuvable : https://aka.ms/azure-cli" }
if (-not (Test-Path $Config)) { Erreur "configuration $Config absente : copier $Ici/preparer-azure.example.json et la remplir" }
$Dossier = Split-Path -Parent (Resolve-Path $Config).Path
$conf = Get-Content -Raw -Encoding UTF8 $Config | ConvertFrom-Json

function Val($Objet, [string]$Chemin, $Defaut = "") {  # valeur d'un chemin pointé, défaut si absente ou nulle
  $v = $Objet
  foreach ($p in $Chemin.Split(".")) {
    if ($null -eq $v -or -not ($v.PSObject.Properties.Name -contains $p)) { return $Defaut }
    $v = $v.$p
  }
  if ($null -eq $v -or "$v" -eq "") { return $Defaut }
  return $v
}
function Chemin([string]$p) { if ([IO.Path]::IsPathRooted($p)) { $p } else { Join-Path $Dossier $p } }
$TfVars = Chemin (Val $conf "tfvars")
$Helm = Chemin (Val $conf "helm_values" "mes-valeurs.yaml")
if (-not (Test-Path $TfVars)) { Erreur "tfvars $TfVars absent (même fichier que la variable TOFU_VARS)" }
$tf = Get-Content -Raw -Encoding UTF8 $TfVars | ConvertFrom-Json

$Sub = Val $conf "subscription_id"; $Ns = Val $conf "namespace" "myskills"
$EtatRg = Val $conf "state.resource_group"; $EtatLoc = Val $conf "state.location"
$CiRg = Val $conf "ci_identity.resource_group"; $CiNom = Val $conf "ci_identity.name"; $CiClient = Val $conf "ci_identity.client_id"
$GlHote = Val $conf "gitlab.host"; $GlProjet = Val $conf "gitlab.project"; $GlBranche = Val $conf "gitlab.branch" "main"
$GlEnv = Val $conf "gitlab.environment" "missions-azure"
$Acme = Val $conf "acme_email"
$Rg = Val $tf "resource_group_name"; $Loc = Val $tf "location"; $Prefix = Val $tf "prefix" "missions"
$Zone = Val $tf "dns_zone_name"; $ZoneRg = Val $tf "existing_dns_zone_resource_group" $Rg
$Acr = Val $tf "existing_registry.name"; $AcrRg = Val $tf "existing_registry.resource_group_name"
$CoffreUri = Val $tf "state_key_vault_uri"; $Cle = Val $tf "state_key_name"
$Coffre = ($CoffreUri -replace '^https://', '').Split(".")[0]
$RolesCi = if ((Val $tf "assign_roles" $true) -eq $false) { "non" } else { "oui" }
$Cluster = "$Prefix-aks"
$Admins = @(Val $tf "cluster_admin_object_ids" @())
$manque = @()
foreach ($n in "Sub", "EtatRg", "EtatLoc", "GlHote", "GlProjet", "Rg", "Loc", "Zone", "Acr", "AcrRg", "Coffre", "Cle") {
  if (-not (Get-Variable $n -ValueOnly)) { $manque += $n }
}
if (-not $CiClient) { foreach ($n in "CiRg", "CiNom") { if (-not (Get-Variable $n -ValueOnly)) { $manque += $n } } }
if ($manque) { Erreur "valeurs absentes de la configuration ou du tfvars : $($manque -join ' ')" }
if ((Get-Content -Raw -Encoding UTF8 $TfVars) -match 'A-FOURNIR') { Erreur "$TfVars contient encore des A-FOURNIR" }
if ((Get-Content -Raw -Encoding UTF8 $Config) -match 'A-FOURNIR') { Erreur "$Config contient encore des A-FOURNIR" }
$Tmp = Join-Path ([IO.Path]::GetTempPath()) ("preparer-" + [guid]::NewGuid().ToString("N"))
New-Item -ItemType Directory $Tmp | Out-Null

# -- accès à Azure ------------------------------------------------------------------------------------------------
function Lire {  # lecture : texte (lignes jointes), vide si absent
  $ErrorActionPreference = "Continue"
  $sortie = & az @args 2>$null
  if ($LASTEXITCODE -ne 0) { return "" }
  return (@($sortie) -join "`n").Trim()
}
function Ecrire {  # écriture : affichée, jouée sauf en simulation ; $true si faite
  Note "+ az $($args -join ' ')"
  if ($Simulation) { return $true }
  $ErrorActionPreference = "Continue"
  & az @args -o none
  return ($LASTEXITCODE -eq 0)
}
function Exige($Fait, [string]$Quoi) { if (-not $Fait) { Erreur "échec : $Quoi" } }
function Role([string]$Objet, [string]$Type, [string]$Nom, [string]$Portee) {
  if (-not $Objet -or -not $Portee) { Note "rôle « $Nom » non attribué : identité ou ressource absente (relancer après azure:apply)"; return }
  if (Lire role assignment list --assignee $Objet --role $Nom --scope $Portee --query "[0].id" -o tsv) {
    Note "rôle « $Nom » déjà attribué ($Objet)"
  } elseif ($Type) {
    Exige (Ecrire role assignment create --assignee-object-id $Objet --assignee-principal-type $Type --role $Nom --scope $Portee) "rôle $Nom"
  } else {
    Exige (Ecrire role assignment create --assignee $Objet --role $Nom --scope $Portee) "rôle $Nom"
  }
}
function Principal([string]$Nom) { Lire identity show -g $Rg -n $Nom --query principalId -o tsv }
function CiPrincipal {  # identité de la CI : celle du module (ci_identity.name) ou une existante (ci_identity.client_id)
  if ($CiClient) { Lire ad sp show --id $CiClient --query id -o tsv } else { Lire identity show -g $CiRg -n $CiNom --query principalId -o tsv }
}
function CiClientId { if ($CiClient) { $CiClient } else { Lire identity show -g $CiRg -n $CiNom --query clientId -o tsv } }
function Commande {  # commande dans le cluster privé : @{ok; logs}
  $ErrorActionPreference = "Continue"
  $sortie = (& az aks command invoke -g $Rg -n $Cluster @args -o json) -join "`n"
  if ($LASTEXITCODE -ne 0 -or -not $sortie) { return @{ ok = $false; logs = "" } }
  $r = $sortie | ConvertFrom-Json
  return @{ ok = ("$($r.exitCode)" -eq "0"); logs = "$($r.logs)" }
}
function ClusterExiste { [bool](Lire aks show -g $Rg -n $Cluster --query id -o tsv) }
function CoffreSecrets {
  $nom = Val $tf "secrets_key_vault_name"
  if (-not $nom) {
    $debut = $Prefix.Substring(0, [Math]::Min(13, $Prefix.Length)) + "-sec-"
    $nom = @((Lire keyvault list -g $Rg --query "[?starts_with(name,'$debut')].name" -o tsv) -split "`n")[0]
  }
  return $nom
}

$ErrorActionPreference = "Continue"; & az account show 2>$null | Out-Null; $connecte = ($LASTEXITCODE -eq 0); $ErrorActionPreference = "Stop"
if (-not $connecte) { Erreur "az non connecté : az login" }
Lire account set -s $Sub | Out-Null
if ((Lire account show --query id -o tsv) -ne $Sub) { Erreur "abonnement $Sub inaccessible avec ce compte" }
$Tenant = Lire account show --query tenantId -o tsv
if ($Simulation) { Info "simulation : aucune écriture" }

function CiContributor([string]$Ci) {  # portée du Contributor de la CI : le groupe, l'abonnement avant le 1er apply
  $portee = Lire group show -n $Rg --query id -o tsv
  if (-not $portee) {
    $portee = "/subscriptions/$Sub"
    Note "groupe $Rg absent : Contributor sur l'abonnement jusqu'au premier azure:apply (« apres » le restreint au groupe)"
  } else {
    $large = Lire role assignment list --assignee $Ci --role Contributor --scope "/subscriptions/$Sub" --query "[0].id" -o tsv
    if ($large) { Note "à retirer une fois le rôle sur le groupe en place : Contributor de la CI sur l'abonnement (az role assignment delete --ids $large)" }
  }
  Role $Ci ServicePrincipal Contributor $portee
  $script:PorteeCi = $portee
}

# -- étapes ---------------------------------------------------------------------------------------------------------
function Etape-etat {
  Info "État OpenTofu : coffre $Coffre, clé $Cle ; identité de la CI $(if ($CiClient) { $CiClient } else { $CiNom })"
  if (-not (Lire group show -n $EtatRg --query id -o tsv)) { Exige (Ecrire group create -n $EtatRg -l $EtatLoc) "groupe $EtatRg" }
  if (-not (Lire keyvault show -n $Coffre --query id -o tsv)) {
    Exige (Ecrire keyvault create -n $Coffre -g $EtatRg -l $EtatLoc --enable-rbac-authorization true `
        --enable-purge-protection true --retention-days 90) "coffre $Coffre"
  }
  $coffreId = Lire keyvault show -n $Coffre --query id -o tsv
  if (-not (Lire keyvault key show --vault-name $Coffre -n $Cle --query key.kid -o tsv)) {
    Role (Lire ad signed-in-user show --query id -o tsv) User "Key Vault Crypto Officer" $coffreId
    $n = 1   # le rôle tout juste attribué met quelques minutes à valoir
    while (-not (Ecrire keyvault key create --vault-name $Coffre -n $Cle --kty RSA --size 4096 --ops encrypt decrypt wrapKey unwrapKey)) {
      if ($n -ge 6) { Erreur "clé $Cle non créée : relancer l'étape etat dans quelques minutes" }
      $n++; Note "rôle pas encore effectif : essai $n sur 6 dans 30 s"; Start-Sleep -Seconds 30
    }
  }
  $sujet = "project_path:${GlProjet}:ref_type:branch:ref:$GlBranche"
  if ($CiClient) {
    Note "identité existante ${CiClient} : son identifiant fédéré (sujet $sujet) se règle là où elle est gérée"
  } else {
    if (-not (Lire group show -n $CiRg --query id -o tsv)) { Exige (Ecrire group create -n $CiRg -l $EtatLoc) "groupe $CiRg" }
    if (-not (Lire identity show -g $CiRg -n $CiNom --query id -o tsv)) { Exige (Ecrire identity create -g $CiRg -n $CiNom -l $EtatLoc) "identité $CiNom" }
    if ((Lire identity federated-credential show -g $CiRg --identity-name $CiNom -n gitlab --query subject -o tsv) -ne $sujet) {
      Exige (Ecrire identity federated-credential create -g $CiRg --identity-name $CiNom -n gitlab `
          --issuer "https://$GlHote" --audiences api://AzureADTokenExchange --subject $sujet) "identifiant fédéré"
    }
  }
  $ci = CiPrincipal
  $acrId = Lire acr show -n $Acr -g $AcrRg --query id -o tsv
  if (-not $acrId) { Erreur "ACR $Acr introuvable dans $AcrRg (existing_registry du tfvars)" }
  $cleId = if ($coffreId) { "$coffreId/keys/$Cle" } else { "" }
  Role $ci ServicePrincipal "Key Vault Crypto User" $cleId
  Role $ci ServicePrincipal AcrPush $acrId
  if ($ci) { CiContributor $ci } else { Note "rôle « Contributor » non attribué : identité absente" }
  if ($RolesCi -eq "oui" -and $ci) {
    Note "assign_roles n'est pas false : la CI reçoit aussi le droit d'attribuer des rôles (groupe et ACR)"
    Role $ci ServicePrincipal "Role Based Access Control Administrator" $script:PorteeCi
    Role $ci ServicePrincipal "Role Based Access Control Administrator" $acrId
  }
}

function FedereEtiquettes([string]$ProjetId) {  # l'identité de la CI accepte les étiquettes v*, qui seules déploient
  $expression = "claims['sub'] matches 'project_path:${GlProjet}:ref_type:tag:ref:v*' and claims['project_id'] eq '$ProjetId'"
  if ($CiClient) {
    Note "identité existante ${CiClient} : lui ajouter l'identifiant fédéré flexible des étiquettes (docs/missions-a-distance/exploitation/ci-gitlab.md) : $expression"
    return
  }
  $identite = Lire identity show -g $CiRg -n $CiNom --query id -o tsv
  if (-not $identite) { Note "identifiant fédéré des étiquettes non créé : identité $CiNom absente (étape etat)"; return }
  # Sujet à joker : identifiant fédéré « flexible », que seule l'API ARM sait écrire (pas az identity).
  $url = "https://management.azure.com$identite/federatedIdentityCredentials/gitlab-etiquettes?api-version=2025-01-31-preview"
  if ((Lire rest --method get --url $url --query properties.claimsMatchingExpression.value -o tsv) -eq $expression) {
    Note "identifiant fédéré des étiquettes v* déjà présent"; return
  }
  $f = Join-Path $Tmp "federe.json"   # corps par fichier : Windows PowerShell 5.1 perd les guillemets en argument
  $corps = @{ properties = @{ issuer = "https://$GlHote"; audiences = @("api://AzureADTokenExchange")
      claimsMatchingExpression = @{ value = $expression; languageVersion = 1 } } }
  [IO.File]::WriteAllText($f, ($corps | ConvertTo-Json -Compress -Depth 5), $Utf8)
  Exige (Ecrire rest --method put --url $url --body "@$f") "identifiant fédéré des étiquettes"
}

function ApiGitLab([string]$Methode, [string]$Chemin, $Corps = $null) {  # appel de l'API GitLab : @{ok; json}
  $glArgs = @("api", "--hostname", $GlHote, "-X", $Methode, $Chemin)
  if ($null -ne $Corps) {
    $f = Join-Path $Tmp "corps.json"
    [IO.File]::WriteAllText($f, ($Corps | ConvertTo-Json -Compress -Depth 5), $Utf8)
    $glArgs += "-H", "Content-Type: application/json", "--input", $f
  }
  $ErrorActionPreference = "Continue"
  $sortie = (& glab @glArgs 2>$null) -join "`n"
  $ok = ($LASTEXITCODE -eq 0)
  $json = $null
  if ($ok -and $sortie) { $json = $sortie | ConvertFrom-Json }
  return @{ ok = $ok; json = $json }
}
function GlEcrire([string]$Methode, [string]$Chemin, $Corps) {
  $vue = $Corps.Clone()
  if ($vue.ContainsKey("value") -and "$($vue.value)".Length -gt 60) { $vue.value = "($("$($vue.value)".Length) caractères)" }
  Note "+ glab api -X $Methode $Chemin ($($vue | ConvertTo-Json -Compress))"
  if ($Simulation) { return }
  if (-not (ApiGitLab $Methode $Chemin $Corps).ok) { Erreur "GitLab a refusé : $Methode $Chemin" }
}
function Variable([string]$Cle, [string]$Valeur, [string]$Type = "env_var") {  # protégée, portée * ; options gardées
  $p = "projects/$ProjetUrl/variables"
  if ((ApiGitLab GET "$p/${Cle}?filter%5Benvironment_scope%5D=%2A").ok) {
    GlEcrire PUT "$p/${Cle}?filter%5Benvironment_scope%5D=%2A" @{ value = $Valeur; variable_type = $Type }
  } else {
    GlEcrire POST $p @{ key = $Cle; value = $Valeur; variable_type = $Type; protected = $true; masked = $false; environment_scope = "*" }
  }
}
function Planifie([string]$Description, [string]$Cron, [string]$Action) {
  $chemin = "projects/$ProjetUrl/pipeline_schedules"
  $trouve = @((ApiGitLab GET "${chemin}?per_page=100").json | Where-Object { $_ -and $_.description -eq $Description })
  if ($trouve) { Note "pipeline planifié « $Description » déjà présent"; return }
  GlEcrire POST $chemin @{ description = $Description; ref = $GlBranche; cron = $Cron
    cron_timezone = (Val $conf "gitlab.schedules.timezone" "Europe/Paris"); active = $true }
  if ($Simulation) { return }
  $id = @((ApiGitLab GET "${chemin}?per_page=100").json | Where-Object { $_ -and $_.description -eq $Description })[0].id
  GlEcrire POST "$chemin/$id/variables" @{ key = "AKS_ACTION"; value = $Action }
}
function Etape-gitlab {
  Info "Projet GitLab $GlProjet ($GlHote)"
  if (-not (Get-Command glab -ErrorAction SilentlyContinue)) { Erreur "glab introuvable : https://gitlab.com/gitlab-org/cli (puis glab auth login --hostname $GlHote)" }
  $script:ProjetUrl = [Uri]::EscapeDataString($GlProjet)
  $projet = ApiGitLab GET "projects/$ProjetUrl"
  if (-not $projet.ok) { Erreur "projet $GlProjet inaccessible : glab auth login --hostname $GlHote" }
  $cheminCi = "deploy/remote-mission/.gitlab-ci.yml"
  if ((Val $projet.json "ci_config_path") -ne $cheminCi) { GlEcrire PUT "projects/$ProjetUrl" @{ ci_config_path = $cheminCi } }
  if ((ApiGitLab GET "projects/$ProjetUrl/protected_branches/$GlBranche").ok) { Note "branche $GlBranche déjà protégée" }
  else { GlEcrire POST "projects/$ProjetUrl/protected_branches" @{ name = $GlBranche; push_access_level = 40; merge_access_level = 40 } }
  # Avant l'identifiant fédéré : sans protection, tout développeur pourrait créer une étiquette v* et obtenir l'identité.
  if ((ApiGitLab GET "projects/$ProjetUrl/protected_tags/v%2A").ok) { Note "étiquettes v* déjà protégées" }
  else { GlEcrire POST "projects/$ProjetUrl/protected_tags" @{ name = "v*"; create_access_level = 40 } }
  FedereEtiquettes (Val $projet.json "id")
  if (-not @((ApiGitLab GET "projects/$ProjetUrl/environments?name=$GlEnv").json | Where-Object { $_ })) {
    GlEcrire POST "projects/$ProjetUrl/environments" @{ name = $GlEnv }
  }
  if ((ApiGitLab GET "projects/$ProjetUrl/protected_environments/$GlEnv").ok) { Note "environnement $GlEnv déjà protégé" }
  else { GlEcrire POST "projects/$ProjetUrl/protected_environments" @{ name = $GlEnv; deploy_access_levels = @(@{ access_level = 40 }) } }
  $clientId = CiClientId
  if (-not $clientId -and -not $Simulation) { Erreur "identité de la CI absente : lancer l'étape etat" }
  if (-not $clientId) { $clientId = "a-creer-par-l-etape-etat" }
  Variable DEPLOY_TARGET azure
  Variable AZURE_CLIENT_ID $clientId
  Variable AZURE_TENANT_ID $Tenant
  Variable AZURE_SUBSCRIPTION_ID $Sub
  Variable AZURE_ACR $Acr
  Variable AKS_RESOURCE_GROUP $Rg
  Variable AKS_NAME $Cluster
  Variable TOFU_VARS ([IO.File]::ReadAllText($TfVars, $Utf8)) file
  if (-not (Test-Path $Helm)) { Note "helm_values $Helm absent : HELM_VALUES non envoyée" }
  elseif ([IO.File]::ReadAllText($Helm, $Utf8) -match 'A-FOURNIR') {
    Note "HELM_VALUES non envoyée : $Helm contient encore des A-FOURNIR (valeurs données par l'étape bilan)"
  } else { Variable HELM_VALUES ([IO.File]::ReadAllText($Helm, $Utf8)) file }
  $arret = Val $conf "gitlab.schedules.stop"; $demarrage = Val $conf "gitlab.schedules.start"
  if ($arret) { Planifie "Arrêt du cluster des missions" $arret stop }
  if ($demarrage) { Planifie "Démarrage du cluster des missions" $demarrage start }
}

function Etape-roles {
  Info "Rôles (assign_roles = false : posés ici, la CI n'attribue aucun rôle)"
  $rgId = Lire group show -n $Rg --query id -o tsv
  if (-not $rgId) { Erreur "groupe $Rg absent : lancer azure:plan puis azure:apply dans GitLab" }
  $coffre = CoffreSecrets
  $coffreId = if ($coffre) { Lire keyvault show -n $coffre --query id -o tsv } else { "" }
  if ($RolesCi -eq "non") {
    Role (Principal "$Prefix-aks") ServicePrincipal "Network Contributor" $rgId
    Role (Principal "$Prefix-aks") ServicePrincipal "Managed Identity Operator" (Lire identity show -g $Rg -n "$Prefix-noeuds" --query id -o tsv)
    Role (Principal "$Prefix-noeuds") ServicePrincipal AcrPull (Lire acr show -n $Acr -g $AcrRg --query id -o tsv)
    Role (Principal "$Prefix-cert-manager") ServicePrincipal "DNS Zone Contributor" (Lire network dns zone show -g $ZoneRg -n $Zone --query id -o tsv)
    Role (Principal "$Prefix-secrets") ServicePrincipal "Key Vault Secrets User" $coffreId
    foreach ($a in $Admins) {
      Role $a "" "Azure Kubernetes Service RBAC Cluster Admin" $rgId
      Role $a "" "Key Vault Secrets Officer" $coffreId
    }
  } else { Note "assign_roles n'est pas false : rôles des identités du module posés par OpenTofu" }
  $ci = CiPrincipal
  if (-not $ci) { Erreur "identité de la CI absente : lancer l'étape etat" }
  CiContributor $ci
  $clusterId = Lire aks show -g $Rg -n $Cluster --query id -o tsv
  # RBAC Admin ne peut pas écrire le ResourceQuota du chart : Cluster Admin, limité au namespace
  Role $ci ServicePrincipal "Azure Kubernetes Service RBAC Cluster Admin" $(if ($clusterId) { "$clusterId/namespaces/$Ns" } else { "" })
}

function PipelineVar([string]$Nom) {
  $ligne = Get-Content -Encoding UTF8 (Join-Path $Racine "deploy/remote-mission/.gitlab-ci.yml") | Where-Object { $_ -match "^  ${Nom}: *" } | Select-Object -First 1
  return ($ligne -replace "^  ${Nom}: *", "" -replace "[`"']", "").Trim()
}
function Etape-cluster {
  Info "Cluster ${Cluster} : socle et namespace $Ns (az aks command invoke)"
  if (-not (ClusterExiste)) { Erreur "cluster $Cluster absent de ${Rg} : lancer azure:apply (après l'étape roles si assign_roles = false)" }
  if (-not $SansSocle) {
    $d = Join-Path $Tmp "socle"
    New-Item -ItemType Directory (Join-Path $d "deploy/remote-mission") | Out-Null
    foreach ($s in "ci", "socle") { Copy-Item -Recurse (Join-Path $Racine "deploy/remote-mission/$s") (Join-Path $d "deploy/remote-mission/$s") }
    $ips = @(Val $tf "hub_allowed_ips" @()) -join ","
    $cm = Lire identity show -g $Rg -n "$Prefix-cert-manager" --query clientId -o tsv
    $env = "SOCLE_RESOURCE_GROUP=$Rg SOCLE_INGRESS_IP_NAME=$Prefix-entree SOCLE_ALLOWED_IPS=$ips SOCLE_SUBSCRIPTION_ID=$Sub"
    $env += " SOCLE_DNS_ZONE=$Zone SOCLE_DNS_ZONE_RG=$ZoneRg SOCLE_CERT_MANAGER_CLIENT_ID=$cm"
    foreach ($v in "TRAEFIK_CHART_VERSION", "TRAEFIK_CHART_SHA256", "CERT_MANAGER_CHART_VERSION", "CERT_MANAGER_CHART_SHA256") { $env += " $v=$(PipelineVar $v)" }
    if ($Acme) { $env += " ACME_EMAIL=$Acme" }
    Note "+ az aks command invoke -g $Rg -n $Cluster --file . --command `"... sh deploy/remote-mission/ci/socle.sh`""
    if (-not $Simulation) {
      Push-Location $d
      try { $r = Commande --file . --command "$env sh deploy/remote-mission/ci/socle.sh" } finally { Pop-Location }
      Write-Output $r.logs
      if (-not $r.ok) { Erreur "socle non installé (journal ci-dessus)" }
    }
  }
  $labels = "pod-security.kubernetes.io/enforce=baseline pod-security.kubernetes.io/warn=restricted pod-security.kubernetes.io/audit=restricted"
  Note "+ az aks command invoke -g $Rg -n $Cluster --command `"kubectl create namespace $Ns ... && kubectl label ...`""
  if (-not $Simulation) {
    $r = Commande --command "kubectl create namespace $Ns --dry-run=client -o yaml | kubectl apply -f - && kubectl label namespace $Ns --overwrite $labels"
    Write-Output $r.logs
    if (-not $r.ok) { Erreur "namespace $Ns non créé (journal ci-dessus)" }
  }
}

function SecretAbsent([string]$Coffre, [string]$Nom) { -not (Lire keyvault secret show --vault-name $Coffre -n $Nom --query id -o tsv) }
function PoseSecret([string]$Coffre, [string]$Nom, [string]$Valeur) {  # valeur passée par un fichier, jamais en argument
  Note "+ az keyvault secret set --vault-name $Coffre -n $Nom --file (valeur)"
  if ($Simulation) { return }
  $f = Join-Path $Tmp "valeur"
  try {
    [IO.File]::WriteAllText($f, $Valeur, $Utf8)
    $ErrorActionPreference = "Continue"
    & az keyvault secret set --vault-name $Coffre -n $Nom --file $f --encoding utf-8 -o none
    if ($LASTEXITCODE -ne 0) { Erreur "secret $Nom non écrit" }
  } finally { Remove-Item -Force -ErrorAction SilentlyContinue $f }
}
function Hasard {
  $octets = New-Object byte[] 32
  [Security.Cryptography.RandomNumberGenerator]::Create().GetBytes($octets)
  return (($octets | ForEach-Object { $_.ToString("x2") }) -join "")
}
function LireSecret([string]$Invite) {  # sans écho au clavier ; entrée redirigée : une ligne
  if ([Console]::IsInputRedirected) { [Console]::Out.Write("   ${Invite} : "); $v = [Console]::In.ReadLine(); [Console]::Out.WriteLine(); return "$v" }
  $s = Read-Host -AsSecureString "   $Invite"
  $p = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($s)
  try { return [Runtime.InteropServices.Marshal]::PtrToStringBSTR($p) } finally { [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($p) }
}
function Etape-secrets {
  $coffre = CoffreSecrets
  if (-not $coffre) { Erreur "coffre des secrets absent de ${Rg} : lancer azure:apply" }
  Info "Secrets du hub dans le coffre $coffre (depuis une adresse de hub_allowed_ips ou secrets_admin_ips)"
  foreach ($nom in "hub-secret", "egress-secret") {
    if ($RemplacerSecrets -or (SecretAbsent $coffre $nom)) { PoseSecret $coffre $nom (Hasard) } else { Note "$nom déjà présent" }
  }
  $demandes = [ordered]@{
    "hub-gitlab-secret"   = "secret de l'application OAuth du hub dans GitLab"
    "gitlab-access-token" = "jeton read_api d'un compte de service"
    "gitlab-create-token" = "jeton du groupe des missions, portée api, rôle Maintainer (facultatif)"
    "litellm-api-key"     = "clé virtuelle LiteLLM des sessions"
  }
  foreach ($nom in $demandes.Keys) {
    if (-not $RemplacerSecrets -and -not (SecretAbsent $coffre $nom)) { Note "$nom déjà présent"; continue }
    $valeur = LireSecret "$nom ($($demandes[$nom])), vide pour passer"
    if (-not $valeur) { Note "$nom non écrit"; continue }
    PoseSecret $coffre $nom $valeur
    $valeur = $null
  }
  Note "rotation : relancer avec -RemplacerSecrets, puis kubectl rollout restart deploy/myskills (Secrets suivis en 2 min)"
}

function Etape-bilan {
  Info "Bilan"
  $ns = Lire network dns zone show -g $ZoneRg -n $Zone --query nameServers -o tsv
  $entree = Lire network public-ip show -g $Rg -n "$Prefix-entree" --query ipAddress -o tsv
  $sortie = Lire network public-ip show -g $Rg -n "$Prefix-sortie" --query ipAddress -o tsv
  $coffre = CoffreSecrets
  $client = Lire identity show -g $Rg -n "$Prefix-secrets" --query clientId -o tsv
  $hub = ("$(Val $tf 'hub_label').$Zone").TrimStart(".")
  $etiquette = $Zone.Split(".")[0]
  if ($ns) {
    Note "Chez le registraire du domaine parent : 4 enregistrements NS pour « $etiquette » (délégation de $Zone) :"
    foreach ($s in ($ns -split "\s+" | Where-Object { $_ })) { Note "  $etiquette  NS  $($s.TrimEnd('.'))." }
  } else { Note "zone $Zone absente : lancer azure:apply" }
  Note "Adresse d'entrée (hub, sessions) : $(if ($entree) { $entree } else { 'absente' }) ; adresse de sortie (à admettre côté LiteLLM, GitLab) : $(if ($sortie) { $sortie } else { 'absente' })"
  Note "Application OAuth GitLab du hub : URL de retour https://$hub/oauth/callback, portées read_api write_repository"
  Write-Output "   À reporter dans $(Split-Path -Leaf $Helm) (puis relancer l'étape gitlab pour envoyer HELM_VALUES) :"
  Write-Output "     secretsStore: {enabled: true, keyVaultName: $(if ($coffre) { $coffre } else { '?' }), tenantId: $Tenant, clientId: $(if ($client) { $client } else { '?' })}"
  # API privée : son adresse, prise dans le sous-réseau des nœuds, change à chaque arrêt et démarrage du cluster
  $reseau = Lire network vnet subnet show -g $Rg --vnet-name "$Prefix-vnet" -n "$Prefix-noeuds" --query addressPrefix -o tsv
  if ($reseau) { Write-Output "     kubernetes: {apiCidrs: [$reseau]}" }
  if ((Test-Path $Helm) -and ([IO.File]::ReadAllText($Helm, $Utf8) -match 'A-FOURNIR')) {
    Note "encore à remplir dans $(Split-Path -Leaf $Helm) :"
    Select-String -Path $Helm -Pattern 'A-FOURNIR' | ForEach-Object { Write-Output "     $($_.LineNumber):$($_.Line)" }
  }
}

try {
  foreach ($e in $liste) { & "Etape-$e" }
  Info "Fini : $($liste -join ' ')"
} finally {
  Remove-Item -Recurse -Force -ErrorAction SilentlyContinue $Tmp
}
