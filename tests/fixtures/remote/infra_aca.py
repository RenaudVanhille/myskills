"""Infrastructure Container Apps en OpenTofu (deploy/remote-mission/infra/aca) : sans Azure, contrôles de ce que le
module promet. Sans tofu : lecture des fichiers (sessions sans Internet ni Storage, registre ou Azure Monitor
partagés ; DNS « . » bloqué ; registre sans compte admin ; stockage sans accès public ; secrets sensibles et en
écriture seule ; état et plan chiffrés, chiffrement imposé) ; rôle du hub sans joker large et couvrant chaque appel
ARM de lib/aca_sessions.py ; exemple.tfvars.json, hub.json complété comme le fait le module, accepté par le schéma et
par check du hub. Avec tofu sur le PATH : tofu fmt -check, init sans backend, validate et test (plans simulés de
tests/plan.tftest.hcl, sans Azure). Init sans accès au registre d'OpenTofu : avertissement.

Usage : python infra_aca.py SKILLS ; rapport JSON (errors, warnings), code 1 si un contrôle échoue.
"""

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

SKILLS = Path(sys.argv[1]).resolve()
ROOT = SKILLS.parent
REMOTE = ROOT / "deploy" / "remote-mission"
INFRA = REMOTE / "infra" / "aca"
SCRIPTS = REMOTE / "service" / "scripts"
sys.path.insert(0, str(SCRIPTS / "lib"))
sys.path.insert(1, str(SCRIPTS))
sys.path.insert(2, str(ROOT / "shared" / "scripts"))
os.environ.setdefault("HUB_SECRET", "h" * 40)
os.environ.setdefault("EGRESS_SECRET", "e" * 40)
import hub_server  # noqa: E402
from spec_schema import read_spec  # noqa: E402

errors: list[str] = []
warnings: list[str] = []


def expect(label: str, condition: bool) -> None:
    if not condition:
        errors.append(label)


def block(text: str, start: str) -> str:
    """Bloc d'une ressource : de sa déclaration à la suivante."""
    i = text.index(start)
    j = text.find("\nresource ", i + 1)
    return text[i:j if j > 0 else len(text)]


def tofu(tool: str, *args: str, module: Path) -> subprocess.CompletedProcess:
    env = dict(os.environ, TF_DATA_DIR=str(module / ".terraform"), TF_IN_AUTOMATION="1")
    return subprocess.run([tool, *args, "-no-color"], cwd=module, capture_output=True, text=True, encoding="utf-8", env=env)


def main() -> int:
    expect("Bicep encore présent (une seule version : OpenTofu)", not list(INFRA.glob("*.bicep")))
    files = {p.name: p.read_text(encoding="utf-8") for p in INFRA.glob("*.tf")}
    every = "\n".join(files.values())
    network, platform, apps, versions = files["network.tf"], files["platform.tf"], files["apps.tf"], files["versions.tf"]

    platform_rules = network[network.index("platform_rules = ["):network.index("sessions_rules = concat(")]
    sessions_rules = network[network.index("sessions_rules = concat("):network.index("relay_rules = [")]
    for tag in ("Storage", "AzureContainerRegistry", "AzureMonitor"):
        expect(f"NSG des sessions : service partagé {tag} ouvert", f'"{tag}' not in platform_rules + sessions_rules)
    expect("NSG des sessions : Internet non refusé en dernier", re.search(
        r'name = "refus-internet", priority = 4010, direction = "Outbound", access = "Deny".*destination = "Internet"', sessions_rules) is not None)
    expect("NSG des sessions : réseau interne non refusé", re.search(
        r'name = "refus-reseau-interne", priority = 4000, direction = "Outbound", access = "Deny".*destination = "VirtualNetwork"', sessions_rules) is not None)
    relay_rules = network[network.index("relay_rules = ["):]
    expect("relais : DNS vers Internet ouvert", '"53"' not in relay_rules)
    expect("relais : réseau des sessions non refusé", "destination = var.sessions_vnet_cidr" in relay_rules)
    expect("relais : dans le réseau des sessions (la politique DNS l'empêcherait de résoudre)",
           "azurerm_subnet.relay[0].id" in platform and "relay" not in block(network, 'resource "azapi_resource" "dns_link"'))
    expect("DNS : « . » non bloqué à 65000", 'domains = ["."]' in network and re.search(
        r"priority\s+= 65000\s+action\s+= \{ actionType = var.dns_default_action \}", network) is not None)
    expect("DNS : action par défaut autre que Block", re.search(r'variable "dns_default_action" \{[^}]*default\s+= "Block"', every) is not None)
    expect("registre : compte admin", re.search(r"admin_enabled\s+= false", block(platform, 'resource "azurerm_container_registry"')) is not None)
    expect("stockage : accès public", re.search(r'public_network_access\s+= "Disabled"', block(platform, 'resource "azurerm_storage_account"')) is not None)
    expect("sessions : journaux envoyés depuis le sous-réseau", "log-analytics" not in every and every.count('logs_destination               = "azure-monitor"') == 2)
    for name in ("hub_secrets", "egress_secret"):
        expect(f"secrets : variable {name} non marquée sensitive", re.search(rf'variable "{name}" \{{[^}}]*sensitive\s+= true', every, re.S) is not None)
    expect("secrets : hors de l'état (sensitive_body des apps)", apps.count("sensitive_body = {") == 2 and "secrets = concat(local.config_secret" not in apps.split("sensitive_body")[0])
    expect("état : chiffrement non imposé", re.search(r"state \{\s+method\s+= method\.aes_gcm\.etat\s+enforced = true", versions) is not None
           and re.search(r"plan \{\s+method\s+= method\.aes_gcm\.etat\s+enforced = true", versions) is not None)
    expect("état : backend http (GitLab) absent", 'backend "http" {}' in versions)
    expect("fournisseurs : versions non épinglées", re.findall(r'version\s+= "= [0-9.]+"', versions).__len__() == 2)
    lock = INFRA / ".terraform.lock.hcl"
    ignored = (INFRA / ".gitignore").read_text(encoding="utf-8").splitlines()
    expect("fournisseurs : .terraform.lock.hcl ignoré par git (empreintes non vérifiées en CI)", ".terraform.lock.hcl" not in ignored)
    locked = lock.read_text(encoding="utf-8") if lock.is_file() else ""
    for source, version in re.findall(r'source\s+= "([^"]+)"\s+version\s+= "= ([0-9.]+)"', versions):
        entry = next((part for part in locked.split("\nprovider ") if part.startswith(f'"registry.opentofu.org/{source}"')), "")
        expect(f"fournisseurs : {source} {version} absent de .terraform.lock.hcl ou sans empreintes h1/zh",
               f'version     = "{version}"' in entry and '"h1:' in entry and '"zh:' in entry)

    role = block(platform, 'resource "azurerm_role_definition" "hub"')
    actions = re.findall(r'"(Microsoft\.[^"]+)"', role[role.index("actions = ["):])
    expect(f"rôle du hub : joker trop large ({actions})", all(a.count("/") >= 2 for a in actions) and "Contributor" not in every)
    calls = (SCRIPTS / "lib" / "aca_sessions.py").read_text(encoding="utf-8")
    needed = {"containerApps": "Microsoft.App/containerApps/*", "/storages/": "Microsoft.App/managedEnvironments/storages/*",
              "/listKeys": "Microsoft.Storage/storageAccounts/listKeys/action", "/shares/": "Microsoft.Storage/storageAccounts/fileServices/shares/*",
              "Microsoft.Resources/tags": "Microsoft.Resources/tags/*", "self.env_id, APP_API": "Microsoft.App/managedEnvironments/read",
              '"registries"': "Microsoft.ManagedIdentity/userAssignedIdentities/assign/action"}
    for marker, action in needed.items():
        expect(f"rôle du hub : {action} manquant pour {marker}", marker not in calls or action in actions)

    # hub.json de l'exemple, complété comme le module le fait (local.final_config).
    params = json.loads((INFRA / "exemple.tfvars.json").read_text(encoding="utf-8"))
    config = params["hub_config"]
    config["hub"]["backend"].update(kind="aca", subscription="00000000-0000-0000-0000-000000000000", resource_group="rg",
                                    environment="myskills-sessions", storage_account="myskillsfiles", identity_client_id="client",
                                    registry={"server": "myskills.azurecr.io", "identity": "/subscriptions/x/identite"})
    config["egress"]["proxy"] = "http://10.41.0.4:3128"
    for name in params["hub_secrets"]:
        os.environ.setdefault(name, "s" * 40)
    expect("exemple : secret de session_secrets absent de hub_secrets",
           set(config["hub"]["backend"].get("session_secrets", {}).values()) <= set(params["hub_secrets"]))
    with tempfile.TemporaryDirectory() as temp:
        path = Path(temp) / "hub.json"
        path.write_text(json.dumps(config), encoding="utf-8")
        loaded, schema_errors = read_spec(path, SCRIPTS / "hub_server.py")
        expect(f"exemple : hub.json hors schéma {schema_errors[:3]}", not schema_errors)
        if loaded is not None and not schema_errors:
            found = [e for e in hub_server.check(loaded, Path(temp)) if "introuvable" not in e]
            expect(f"exemple : hub.json refusé par check {found[:3]}", not found)

        tool = shutil.which("tofu")
        if not tool:
            warnings.append("OpenTofu absent : module ni validé ni testé (https://opentofu.org/docs/intro/install/)")
        else:
            module = Path(temp) / "aca"  # copie : init n'écrit ni .terraform ni verrou dans le dépôt
            shutil.copytree(INFRA, module, ignore=shutil.ignore_patterns(".terraform"))
            done = tofu(tool, "fmt", "-check", "-recursive", module=module)
            expect(f"tofu fmt : fichiers à reformater {done.stdout.split()}", done.returncode == 0)
            done = tofu(tool, "init", "-backend=false", "-input=false", "-lockfile=readonly", module=module)
            if done.returncode != 0:
                warnings.append(f"tofu init impossible (registre d'OpenTofu injoignable ?) : module non validé ; {done.stderr.strip()[-200:]}")
            else:
                done = tofu(tool, "validate", module=module)
                expect(f"tofu validate : {done.stderr.strip()[-300:]}", done.returncode == 0)
                done = tofu(tool, "test", "-var-file=exemple.tfvars.json", module=module)
                expect(f"tofu test : {(done.stdout + done.stderr).strip()[-400:]}", done.returncode == 0)
    print(json.dumps({"checks": "infra-aca", "errors": errors, "warnings": warnings}, ensure_ascii=False))
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
