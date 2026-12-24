# /// script
# requires-python = ">=3.10"
# ///
"""Partie manuelle du déploiement AKS (deploy/remote-mission/outils/preparer-azure.sh et .ps1), sans Azure ni
GitLab : az et glab simulés (état des ressources dans un fichier JSON, chaque appel noté). Joué pour bash et, s'il
est installé, pour PowerShell (pwsh) : sinon avertissement.

Contrôles : « avant » sur un abonnement vierge (coffre et clé de l'état, identité fédérée au projet et à la branche,
rôles de la CI sans droit d'attribution, identité existante réutilisée, Contributor sur l'abonnement tant que le groupe n'existe pas ; chemin du
pipeline, branche, étiquettes v* et environnement protégés, identifiant fédéré des étiquettes après leur protection, variables protégées dont TOFU_VARS en fichier, HELM_VALUES retenue
tant qu'elle contient A-FOURNIR, pipelines planifiés avec AKS_ACTION) ; relance sans aucune création ;
--simulation sans aucune écriture ; « apres » (rôles d'assign_roles = false, coffre des secrets, CI limitée au
namespace, socle et namespace par az aks command invoke, 6 secrets écrits par fichier et jamais en argument,
bilan : NS, apiCidrs, secretsStore) ; tfvars incomplet et étape inconnue refusés.

Usage : python preparer_azure.py SKILLS ; rapport JSON (errors, warnings), code 1 si un contrôle échoue.
"""

import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

SKILLS = Path(sys.argv[1]).resolve()
OUTILS = SKILLS.parent / "deploy" / "remote-mission" / "outils"
SUB = "11111111-2222-3333-4444-555555555555"
TENANT = "99999999-8888-7777-6666-555555555555"
ADMIN = "aaaaaaaa-0000-0000-0000-000000000001"
SECRETS = {"hub-gitlab-secret": "oauth-SECRET-1", "gitlab-access-token": "glpat-LECTURE-2",
           "gitlab-create-token": "glpat-CREATION-3", "litellm-api-key": "sk-LITELLM-4"}

errors: list[str] = []
warnings: list[str] = []


def expect(label: str, condition: bool) -> None:
    if not condition:
        errors.append(label)


AZ = r'''#!/usr/bin/env python3
import json, os, sys
etat_f, journal = os.environ["SIMU_ETAT"], os.environ["SIMU_JOURNAL"]
etat = json.load(open(etat_f))
a = sys.argv[1:]
def opt(nom, defaut=""):
    return a[a.index(nom) + 1] if nom in a else defaut
entree = {"outil": "az", "args": a}
if "--file" in a and os.path.isfile(opt("--file")):
    entree["fichier"] = open(opt("--file"), encoding="utf-8").read()
with open(journal, "a") as j:
    j.write(json.dumps(entree) + "\n")
mots = []
for m in a:
    if m.startswith("-") or len(mots) == 4:
        break
    mots.append(m)
cmd = " ".join(mots)
if cmd.startswith("network vnet subnet"):
    cmd = "network vnet subnet"
if cmd.startswith("network dns zone"):
    cmd = "network dns zone"
q = opt("--query")
sub = etat["sub"]
def rg_id(n): return f"/subscriptions/{sub}/resourceGroups/{n}"
def sortie(v):
    if v is None:
        print("ERROR: (ResourceNotFound) introuvable", file=sys.stderr); sys.exit(3)
    print(v)
def save():
    json.dump(etat, open(etat_f, "w"))
ids = etat.setdefault("identities", {})
if cmd == "account show":
    sortie({"id": sub, "tenantId": etat["tenant"]}.get(q, sub) if q else json.dumps({"id": sub}))
elif cmd == "account set":
    pass
elif cmd == "group show":
    sortie(rg_id(opt("-n")) if opt("-n") in etat["groups"] else None)
elif cmd == "group create":
    etat["groups"].append(opt("-n")); save()
elif cmd == "keyvault show":
    v = etat["vaults"].get(opt("-n"))
    sortie(f"{rg_id(v)}/providers/Microsoft.KeyVault/vaults/{opt('-n')}" if v else None)
elif cmd == "keyvault create":
    etat["vaults"][opt("-n")] = opt("-g"); save()
elif cmd == "keyvault list":
    noms = [n for n, g in etat["vaults"].items() if g == opt("-g") and "-sec-" in n]
    print(noms[0] if noms else "")
elif cmd == "keyvault key show":
    sortie("kid" if f"{opt('--vault-name')}/{opt('-n')}" in etat["keys"] else None)
elif cmd == "keyvault key create":
    if etat.get("refus_cle", 0) > 0:
        etat["refus_cle"] -= 1; save(); print("Forbidden", file=sys.stderr); sys.exit(1)
    etat["keys"].append(f"{opt('--vault-name')}/{opt('-n')}"); save()
elif cmd == "keyvault secret show":
    sortie("id" if opt("-n") in etat["secrets"] else None)
elif cmd == "keyvault secret set":
    etat["secrets"].append(opt("-n")); save()
elif cmd == "ad sp show":
    sortie("sp-" + opt("--id"))
elif cmd == "ad signed-in-user show":
    sortie(etat["admin"])
elif cmd == "identity show":
    n = opt("-n")
    if n not in ids:
        sortie(None)
    sortie({"principalId": f"pid-{n}", "clientId": f"cid-{n}", "id": f"{rg_id(ids[n])}/identities/{n}"}[q])
elif cmd == "identity create":
    ids[opt("-n")] = opt("-g"); save()
elif cmd == "identity federated-credential show":
    sortie(etat["federated"].get(opt("--identity-name")))
elif cmd == "identity federated-credential create":
    etat["federated"][opt("--identity-name")] = opt("--subject"); save()
elif cmd == "rest":
    nom = opt("--url").split("/")[-1].split("?")[0]
    if opt("--method") == "get":
        sortie(etat["flexibles"].get(nom, {}).get("properties", {}).get("claimsMatchingExpression", {}).get("value"))
    else:
        b = opt("--body")
        etat["flexibles"][nom] = {**json.loads(open(b[1:], encoding="utf-8").read() if b.startswith("@") else b), "url": opt("--url")}; save()
elif cmd == "acr show":
    sortie(f"{rg_id(opt('-g'))}/registries/{opt('-n')}")
elif cmd == "role assignment list":
    cle = "|".join([opt("--assignee"), opt("--role"), opt("--scope")])
    print("ra-id" if cle in etat["roles"] else "")
elif cmd == "role assignment create":
    etat["roles"].append("|".join([opt("--assignee-object-id") or opt("--assignee"), opt("--role"), opt("--scope")])); save()
elif cmd == "aks show":
    sortie(f"{rg_id(opt('-g'))}/managedClusters/{opt('-n')}" if etat.get("cluster") else None)
elif cmd == "aks command invoke":
    c = opt("--command")
    print(json.dumps({"logs": "10.40.0.4" if "endpoints" in c else "ok", "exitCode": 0}))
elif cmd == "network dns zone":
    if not etat.get("cluster"):
        sortie(None)
    sortie("ns1-02.azure-dns.com.\tns2-02.azure-dns.net." if q == "nameServers" else f"{rg_id(opt('-g'))}/dnszones/{opt('-n')}")
elif cmd == "network vnet subnet":
    sortie("10.40.0.0/24" if etat.get("cluster") else None)
elif cmd == "network public-ip show":
    sortie({"myskills-entree": "20.0.0.1", "myskills-sortie": "20.0.0.2"}.get(opt("-n")) if etat.get("cluster") else None)
else:
    print("commande az non simulée : " + " ".join(a), file=sys.stderr); sys.exit(2)
'''

GLAB = r'''#!/usr/bin/env python3
import json, os, sys
from urllib.parse import unquote
etat_f, journal = os.environ["SIMU_ETAT"], os.environ["SIMU_JOURNAL"]
etat = json.load(open(etat_f))
a = sys.argv[1:]
def opt(nom, defaut=""):
    return a[a.index(nom) + 1] if nom in a else defaut
corps = json.load(open(opt("--input"), encoding="utf-8")) if "--input" in a else None
methode = opt("-X", "GET")
chemin = unquote([x for x in a[1:] if not x.startswith("-") and x not in (opt("--hostname"), methode, opt("-H"), opt("--input"))][0]).split("?")[0]
with open(journal, "a") as j:
    j.write(json.dumps({"outil": "glab", "methode": methode, "chemin": chemin, "corps": corps}) + "\n")
gl = etat["gitlab"]
base = "projects/groupe/myskills"
def fin(objet=None, code=0):
    if code:
        print("HTTP 404", file=sys.stderr); sys.exit(1)
    print(json.dumps(objet if objet is not None else {}))
    json.dump(etat, open(etat_f, "w")); sys.exit(0)
if not chemin.startswith(base):
    fin(code=1)
reste = chemin[len(base):]
if reste == "":
    if methode == "PUT": gl["ci_config_path"] = corps["ci_config_path"]
    fin({"id": 42, "ci_config_path": gl.get("ci_config_path")})
if reste.startswith("/protected_branches"):
    if methode == "POST": gl["branches"].append(corps["name"]); fin({})
    fin(code=0 if reste.split("/")[-1] in gl["branches"] else 1)
if reste.startswith("/protected_tags"):
    if methode == "POST": gl["tags"].append(corps); fin({})
    fin(code=0 if reste.split("/")[-1] in [t["name"] for t in gl["tags"]] else 1)
if reste == "/environments":
    if methode == "POST": gl["envs"].append(corps["name"]); fin({})
    fin([{"id": 1}] if gl["envs"] else [])
if reste.startswith("/protected_environments"):
    if methode == "POST": gl["penvs"].append(corps["name"]); fin({})
    fin(code=0 if reste.split("/")[-1] in gl["penvs"] else 1)
if reste.startswith("/variables"):
    cle = reste.split("/")[2] if reste.count("/") > 1 else None
    if methode == "POST": gl["vars"][corps["key"]] = corps; fin({})
    if methode == "PUT": gl["vars"][cle].update(corps); fin({})
    fin(gl["vars"][cle] if cle in gl["vars"] else None, code=0 if cle in gl["vars"] else 1)
if reste.startswith("/pipeline_schedules"):
    morceaux = reste.split("/")
    if len(morceaux) == 2:
        if methode == "POST":
            gl["schedules"].append({**corps, "id": len(gl["schedules"]) + 1, "variables": []}); fin({})
        fin(gl["schedules"])
    gl["schedules"][int(morceaux[2]) - 1]["variables"].append(corps); fin({})
fin(code=1)
'''


def etat_initial() -> dict:
    return {"sub": SUB, "tenant": TENANT, "admin": ADMIN, "groups": ["rg-litellm-prod"], "vaults": {}, "keys": [],
            "secrets": [], "identities": {}, "federated": {}, "flexibles": {}, "roles": [], "cluster": False,
            "gitlab": {"branches": [], "tags": [], "envs": [], "penvs": [], "vars": {}, "schedules": []}}


def apply_simule(etat: dict) -> None:
    """Ce que fait azure:apply : groupe, identités du module, cluster, coffre des secrets."""
    etat["groups"].append("rg-myskills-missions")
    for n in ("myskills-aks", "myskills-noeuds", "myskills-cert-manager", "myskills-secrets"):
        etat["identities"][n] = "rg-myskills-missions"
    etat["vaults"]["myskills-sec-abc123"] = "rg-myskills-missions"
    etat["cluster"] = True


def preparer(dossier: Path, client_id: str | None = None) -> Path:
    tfvars = {"state_key_vault_uri": "https://etat-vault.vault.azure.net", "state_key_name": "etat-missions",
              "resource_group_name": "rg-myskills-missions", "location": "francecentral", "prefix": "myskills",
              "hub_allowed_ips": ["203.0.113.7/32"], "assign_roles": False,
              "existing_registry": {"name": "monacr", "resource_group_name": "rg-litellm-prod"},
              "cluster_admin_object_ids": [ADMIN], "dns_zone_name": "missions.exemple.fr", "hub_label": "hub",
              "sessions_label": "sessions"}
    (dossier / "missions.tfvars.json").write_text(json.dumps(tfvars, indent=2), encoding="utf-8")
    (dossier / "mes-valeurs.yaml").write_text("secretsStore:\n  enabled: true\n  clientId: A-FOURNIR\n", encoding="utf-8")
    conf = json.loads((OUTILS / "preparer-azure.example.json").read_text(encoding="utf-8"))
    conf["subscription_id"] = SUB
    conf["acme_email"] = "admin@exemple.fr"
    conf["ci_identity"]["client_id"] = client_id
    (dossier / "preparer-azure.json").write_text(json.dumps(conf), encoding="utf-8")
    stubs = dossier / "bin"
    stubs.mkdir()
    for nom, code in (("az", AZ), ("glab", GLAB)):
        (stubs / nom).write_text(code, encoding="utf-8")
        (stubs / nom).chmod(0o755)
    return stubs


def lancer(cmd: list[str], dossier: Path, stubs: Path, entree: str = "") -> tuple[int, str, list[dict]]:
    journal = dossier / "journal.jsonl"
    journal.write_text("", encoding="utf-8")
    env = {**os.environ, "PATH": f"{stubs}{os.pathsep}{os.environ['PATH']}", "SIMU_ETAT": str(dossier / "etat.json"),
           "SIMU_JOURNAL": str(journal), "POWERSHELL_TELEMETRY_OPTOUT": "1"}
    r = subprocess.run(cmd + ["--config", str(dossier / "preparer-azure.json")], cwd=dossier, env=env,
                       input=entree, capture_output=True, text=True, timeout=120)
    appels = [json.loads(l) for l in journal.read_text(encoding="utf-8").splitlines() if l.strip()]
    return r.returncode, r.stdout + r.stderr, appels


def ecritures(appels: list[dict]) -> list[dict]:
    lectures = ("show", "list", "set")
    out = []
    for c in appels:
        if c["outil"] == "glab":
            if c["methode"] != "GET":
                out.append(c)
        elif c["args"][:3] == ["rest", "--method", "get"]:
            continue
        elif not (c["args"][1:2] and c["args"][1] in ("show", "list")) and c["args"][:2] != ["account", "set"] \
                and c["args"][:3] not in (["keyvault", "key", "show"], ["keyvault", "secret", "show"],
                                          ["role", "assignment", "list"], ["identity", "federated-credential", "show"],
                                          ["ad", "signed-in-user", "show"]) \
                and c["args"][:3] not in (["network", "dns", "zone"], ["network", "public-ip", "show"], ["network", "vnet", "subnet"]):
            out.append(c)
    return out


def scenario(nom: str, cmd: list[str]) -> None:
    dossier = Path(tempfile.mkdtemp(prefix="preparer-"))
    try:
        stubs = preparer(dossier)
        etat_f = dossier / "etat.json"
        etat = etat_initial()
        etat["refus_cle"] = 1   # rôle de création de la clé pas encore effectif au premier essai
        etat_f.write_text(json.dumps(etat), encoding="utf-8")
        env_sleep = dossier / "bin" / "sleep"
        env_sleep.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
        env_sleep.chmod(0o755)

        code, sortie, appels = lancer(cmd + ["avant", "--simulation"], dossier, stubs)
        expect(f"{nom} : simulation en échec ({code}) {sortie[-400:]}", code == 0)
        expect(f"{nom} : simulation qui écrit : {ecritures(appels)[:2]}", not ecritures(appels))

        code, sortie, appels = lancer(cmd + ["avant"], dossier, stubs)
        expect(f"{nom} : avant en échec ({code}) {sortie[-600:]}", code == 0)
        etat = json.loads(etat_f.read_text(encoding="utf-8"))
        expect(f"{nom} : coffre de l'état non créé", etat["vaults"].get("etat-vault") == "rg-missions-etat")
        expect(f"{nom} : clé de l'état non créée (réessai)", "etat-vault/etat-missions" in etat["keys"])
        expect(f"{nom} : identifiant fédéré mal formé : {etat['federated']}",
               etat["federated"].get("gitlab-myskills") == "project_path:groupe/myskills:ref_type:branch:ref:main")
        fed = [c for c in appels if c["outil"] == "az" and c["args"][:3] == ["identity", "federated-credential", "create"]]
        expect(f"{nom} : émetteur ou audience de l'identifiant fédéré", fed and "https://gitlab.exemple.fr" in fed[0]["args"]
               and "api://AzureADTokenExchange" in fed[0]["args"])
        roles = etat["roles"]
        vault = f"/subscriptions/{SUB}/resourceGroups/rg-missions-etat/providers/Microsoft.KeyVault/vaults/etat-vault"
        expect(f"{nom} : rôles de la CI : {roles}",
               f"pid-gitlab-myskills|Key Vault Crypto User|{vault}/keys/etat-missions" in roles
               and f"pid-gitlab-myskills|AcrPush|/subscriptions/{SUB}/resourceGroups/rg-litellm-prod/registries/monacr" in roles
               and f"pid-gitlab-myskills|Contributor|/subscriptions/{SUB}" in roles
               and f"{ADMIN}|Key Vault Crypto Officer|{vault}" in roles)
        expect(f"{nom} : droit d'attribution donné à la CI malgré assign_roles = false",
               not any("Role Based Access Control" in r or "Owner" in r for r in roles))
        gl = etat["gitlab"]
        expect(f"{nom} : chemin du pipeline", gl.get("ci_config_path") == "deploy/remote-mission/.gitlab-ci.yml")
        expect(f"{nom} : branche ou environnement non protégés", gl["branches"] == ["main"] and gl["penvs"] == ["missions-azure"])
        expect(f"{nom} : étiquettes v* non protégées : {gl['tags']}", gl["tags"] == [{"name": "v*", "create_access_level": 40}])
        flexible = etat["flexibles"].get("gitlab-etiquettes", {})
        expect(f"{nom} : identifiant fédéré des étiquettes : {flexible}", flexible.get("properties") == {
            "issuer": "https://gitlab.exemple.fr", "audiences": ["api://AzureADTokenExchange"],
            "claimsMatchingExpression": {"languageVersion": 1, "value":
                "claims['sub'] matches 'project_path:groupe/myskills:ref_type:tag:ref:v*' and claims['project_id'] eq '42'"}}
               and "/identities/gitlab-myskills/federatedIdentityCredentials/" in flexible["url"])
        ordre = [i for i, c in enumerate(appels) if (c["outil"] == "glab" and c["methode"] == "POST" and c["chemin"].endswith("/protected_tags"))
                 or (c["outil"] == "az" and c["args"][:3] == ["rest", "--method", "put"])]
        expect(f"{nom} : identité ouverte aux étiquettes avant leur protection", len(ordre) == 2 and appels[ordre[0]]["outil"] == "glab")
        v = gl["vars"]
        expect(f"{nom} : variables CI : {sorted(v)}", {"DEPLOY_TARGET", "AZURE_CLIENT_ID", "AZURE_TENANT_ID",
               "AZURE_SUBSCRIPTION_ID", "AZURE_ACR", "AKS_RESOURCE_GROUP", "AKS_NAME", "TOFU_VARS"} <= set(v))
        expect(f"{nom} : variables non protégées", all(x.get("protected") is True for x in v.values()))
        expect(f"{nom} : valeurs des variables", v.get("AZURE_CLIENT_ID", {}).get("value") == "cid-gitlab-myskills"
               and v.get("AZURE_TENANT_ID", {}).get("value") == TENANT and v.get("AKS_NAME", {}).get("value") == "myskills-aks")
        expect(f"{nom} : TOFU_VARS pas en fichier", v.get("TOFU_VARS", {}).get("variable_type") == "file"
               and '"prefix": "myskills"' in v.get("TOFU_VARS", {}).get("value", ""))
        expect(f"{nom} : HELM_VALUES envoyée avec des A-FOURNIR", "HELM_VALUES" not in v)
        plan = {s["description"]: s for s in gl["schedules"]}
        expect(f"{nom} : pipelines planifiés : {list(plan)}",
               plan.get("Arrêt du cluster des missions", {}).get("variables") == [{"key": "AKS_ACTION", "value": "stop"}]
               and plan.get("Démarrage du cluster des missions", {}).get("cron") == "30 7 * * 1-5")

        code, sortie, appels = lancer(cmd + ["avant"], dossier, stubs)
        creations = [c for c in ecritures(appels) if c["outil"] == "az" or c["methode"] == "POST"]
        expect(f"{nom} : relance qui recrée : {creations[:3]}", code == 0 and not creations)

        etat = json.loads(etat_f.read_text(encoding="utf-8"))
        apply_simule(etat)
        etat_f.write_text(json.dumps(etat), encoding="utf-8")
        (dossier / "mes-valeurs.yaml").write_text("secretsStore:\n  enabled: true\n", encoding="utf-8")
        entree = "\n".join(SECRETS[k] for k in ("hub-gitlab-secret", "gitlab-access-token", "gitlab-create-token", "litellm-api-key")) + "\n"
        code, sortie, appels = lancer(cmd + ["apres"], dossier, stubs, entree)
        expect(f"{nom} : apres en échec ({code}) {sortie[-600:]}", code == 0)
        etat = json.loads(etat_f.read_text(encoding="utf-8"))
        rg = f"/subscriptions/{SUB}/resourceGroups/rg-myskills-missions"
        coffre = f"{rg}/providers/Microsoft.KeyVault/vaults/myskills-sec-abc123"
        attendus = [f"pid-myskills-aks|Network Contributor|{rg}",
                    f"pid-myskills-aks|Managed Identity Operator|{rg}/identities/myskills-noeuds",
                    f"pid-myskills-noeuds|AcrPull|/subscriptions/{SUB}/resourceGroups/rg-litellm-prod/registries/monacr",
                    f"pid-myskills-cert-manager|DNS Zone Contributor|{rg}/dnszones/missions.exemple.fr",
                    f"pid-myskills-secrets|Key Vault Secrets User|{coffre}",
                    f"{ADMIN}|Azure Kubernetes Service RBAC Cluster Admin|{rg}",
                    f"{ADMIN}|Key Vault Secrets Officer|{coffre}",
                    f"pid-gitlab-myskills|Azure Kubernetes Service RBAC Cluster Admin|{rg}/managedClusters/myskills-aks/namespaces/myskills",
                    f"pid-gitlab-myskills|Contributor|{rg}"]
        manquants = [r for r in attendus if r not in etat["roles"]]
        expect(f"{nom} : rôles après apply manquants : {manquants}", not manquants)
        expect(f"{nom} : Contributor de la CI sur l'abonnement non signalé", "az role assignment delete" in sortie)
        invoke = [c["args"][c["args"].index("--command") + 1] for c in appels
                  if c["outil"] == "az" and c["args"][:3] == ["aks", "command", "invoke"]]
        socle = next((c for c in invoke if "socle.sh" in c), "")
        expect(f"{nom} : socle : {socle[:200]}", "SOCLE_CERT_MANAGER_CLIENT_ID=cid-myskills-cert-manager" in socle
               and "TRAEFIK_CHART_SHA256=" in socle and "SOCLE_ALLOWED_IPS=203.0.113.7/32" in socle
               and "ACME_EMAIL=admin@exemple.fr" in socle and "CERT_MANAGER_CHART_VERSION=v" in socle)
        expect(f"{nom} : namespace et labels Pod Security", any("namespace myskills" in c and "enforce=baseline" in c for c in invoke))
        poses = {c["args"][c["args"].index("-n") + 1]: c.get("fichier") for c in appels
                 if c["outil"] == "az" and c["args"][:3] == ["keyvault", "secret", "set"]}
        expect(f"{nom} : secrets écrits : {sorted(poses)}", set(poses) == {"hub-secret", "egress-secret", *SECRETS})
        expect(f"{nom} : valeur d'un secret saisi", all(poses.get(k) == s for k, s in SECRETS.items()))
        expect(f"{nom} : secrets tirés au hasard", len(poses.get("hub-secret") or "") == 64
               and poses.get("hub-secret") != poses.get("egress-secret"))
        argv = json.dumps([c.get("args") for c in appels])
        expect(f"{nom} : secret en argument de commande", not any(s in argv for s in SECRETS.values())
               and "--value" not in argv and not any(s in sortie for s in SECRETS.values()))
        expect(f"{nom} : HELM_VALUES non envoyée une fois complète",
               etat["gitlab"]["vars"].get("HELM_VALUES", {}).get("variable_type") == "file")
        expect(f"{nom} : bilan incomplet : {sortie[-700:]}", "missions  NS  ns1-02.azure-dns.com." in sortie
               and "apiCidrs: [10.40.0.0/24]" in sortie and "keyVaultName: myskills-sec-abc123" in sortie
               and "clientId: cid-myskills-secrets" in sortie and "https://hub.missions.exemple.fr/oauth/callback" in sortie)

        code, sortie, appels = lancer(cmd + ["secrets"], dossier, stubs)
        expect(f"{nom} : secrets déjà présents réécrits", code == 0 and not any(
            c["outil"] == "az" and c["args"][:3] == ["keyvault", "secret", "set"] for c in appels))

        tfvars = dossier / "missions.tfvars.json"
        tfvars.write_text(tfvars.read_text(encoding="utf-8").replace("203.0.113.7/32", "A-FOURNIR"), encoding="utf-8")
        code, sortie, appels = lancer(cmd + ["gitlab"], dossier, stubs)
        expect(f"{nom} : tfvars incomplet accepté ({code})", code == 1 and "A-FOURNIR" in sortie and not appels)
        code, sortie, _ = lancer(cmd + ["deployer"], dossier, stubs)
        expect(f"{nom} : étape inconnue acceptée ({code})", code == 1)
    finally:
        shutil.rmtree(dossier, ignore_errors=True)


def scenario_identite_existante(nom: str, cmd: list[str]) -> None:
    """Identité de la CI déjà gérée ailleurs (inscription d'application) : réutilisée, jamais recréée."""
    dossier = Path(tempfile.mkdtemp(prefix="preparer-"))
    try:
        stubs = preparer(dossier, client_id="cid-existante")
        (dossier / "etat.json").write_text(json.dumps(etat_initial()), encoding="utf-8")
        code, sortie, appels = lancer(cmd + ["avant"], dossier, stubs)
        etat = json.loads((dossier / "etat.json").read_text(encoding="utf-8"))
        expect(f"{nom} : identité existante : avant en échec ({code}) {sortie[-400:]}", code == 0)
        expect(f"{nom} : identité de la CI recréée alors qu'elle existe", not etat["identities"] and not etat["federated"]
               and not etat["flexibles"] and "ref_type:tag:ref:v*" in sortie)
        expect(f"{nom} : rôles de l'identité existante : {etat['roles']}",
               any(r.startswith("sp-cid-existante|AcrPush|") for r in etat["roles"]))
        expect(f"{nom} : AZURE_CLIENT_ID de l'identité existante",
               etat["gitlab"]["vars"].get("AZURE_CLIENT_ID", {}).get("value") == "cid-existante")
    finally:
        shutil.rmtree(dossier, ignore_errors=True)


if shutil.which("bash"):
    scenario("bash", ["bash", str(OUTILS / "preparer-azure.sh")])
    scenario_identite_existante("bash", ["bash", str(OUTILS / "preparer-azure.sh")])
else:
    warnings.append("bash absent : preparer-azure.sh non joué")
if shutil.which("pwsh"):
    scenario("pwsh", ["pwsh", "-NoProfile", "-NonInteractive", "-File", str(OUTILS / "preparer-azure.ps1")])
    scenario_identite_existante("pwsh", ["pwsh", "-NoProfile", "-NonInteractive", "-File", str(OUTILS / "preparer-azure.ps1")])
else:
    warnings.append("pwsh absent : preparer-azure.ps1 non joué (PowerShell 7 : https://aka.ms/powershell)")

print(json.dumps({"errors": errors, "warnings": warnings}, ensure_ascii=False))
sys.exit(1 if errors else 0)
