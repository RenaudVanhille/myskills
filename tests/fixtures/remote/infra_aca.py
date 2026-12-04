"""Infrastructure Container Apps en Bicep (deploy/remote-mission/infra/aca) : sans Azure ni CLI Bicep, contrôles de
ce que le fichier promet. Sessions : Internet et réseau interne refusés en dernier, ni Storage, ni registre, ni
Azure Monitor en service partagé (liens privés, journaux par la plateforme) ; DNS : liste permise puis « . » bloqué à
65000 ; registre sans compte admin ; stockage sans accès public ; relais dans son propre réseau, sans DNS ouvert sur
Internet ; rôle du hub sans joker large et couvrant chaque appel ARM de lib/aca_sessions.py ; hub.json d'exemple,
complété comme le fait main.bicep, accepté par le schéma et par check du hub. Avec la CLI bicep sur le PATH, le
fichier est aussi compilé.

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
    """Bloc d'une ressource Bicep : de sa déclaration à la suivante."""
    i = text.index(start)
    j = text.find("\nresource ", i + 1)
    return text[i:j if j > 0 else len(text)]


def main() -> int:
    bicep = (INFRA / "main.bicep").read_text(encoding="utf-8")
    sessions = block(bicep, "resource sessionsNsg ")
    platform = bicep[bicep.index("var platformRules"):bicep.index("var platformNsgRules")]
    expect("NSG des sessions : Internet non refusé en dernier",
           re.search(r"name: 'refus-internet'\s+properties: \{\s+priority: 4010\s+direction: 'Outbound'\s+access: 'Deny'", sessions) is not None)
    expect("NSG des sessions : réseau interne non refusé",
           re.search(r"name: 'refus-reseau-interne'\s+properties: \{\s+priority: 4000\s+direction: 'Outbound'\s+access: 'Deny'", sessions) is not None)
    for tag in ("'Storage", "'AzureContainerRegistry", "'AzureMonitor", "'Internet'\n            destinationPortRange: '443'"):
        expect(f"NSG des sessions : sortie partagée {tag.splitlines()[0]} ouverte", tag not in platform and tag not in sessions)
    expect("NSG des sessions : sortie autorisée vers Internet", "destinationAddressPrefix: 'Internet'" not in
           sessions.replace("destinationAddressPrefix: 'Internet'\n            destinationPortRange: '*'", ""))
    relay = block(bicep, "resource relayNsg ")
    expect("relais : DNS vers Internet ouvert", "'53'" not in relay)
    expect("relais : réseau des sessions non refusé", "destinationAddressPrefix: sessionsVnetCidr" in relay)
    expect("relais : dans le réseau des sessions (la politique DNS l'empêcherait de résoudre)",
           "infrastructureSubnetId: relayVnet" in bicep and "virtualNetwork: { id: relayVnet.id }" not in block(bicep, "resource dnsLink "))
    expect("DNS : « . » non bloqué à 65000", "domains: ['.']" in bicep and re.search(r"priority: 65000\s+action: \{ actionType: dnsDefaultAction \}", bicep)
           and "param dnsDefaultAction string = 'Block'" in bicep)
    expect("registre : compte admin", "adminUserEnabled: false" in block(bicep, "resource registry "))
    expect("stockage : accès public", "publicNetworkAccess: 'Disabled'" in block(bicep, "resource storage "))
    expect("sessions : journaux envoyés depuis le sous-réseau", "destination: 'log-analytics'" not in bicep)
    expect("secrets : paramètres non marqués @secure", "@secure()\nparam hubSecrets object" in bicep and "@secure()\nparam egressSecret string" in bicep)

    role = block(bicep, "resource hubRoleDefinition ")
    actions = re.findall(r"'(Microsoft\.[^']+)'", role[role.index("actions:"):])
    expect(f"rôle du hub : joker trop large ({actions})", all(a.count("/") >= 2 for a in actions) and "Contributor" not in bicep)
    calls = (SCRIPTS / "lib" / "aca_sessions.py").read_text(encoding="utf-8")
    needed = {"containerApps": "Microsoft.App/containerApps/*", "/storages/": "Microsoft.App/managedEnvironments/storages/*",
              "/listKeys": "Microsoft.Storage/storageAccounts/listKeys/action", "/shares/": "Microsoft.Storage/storageAccounts/fileServices/shares/*",
              "Microsoft.Resources/tags": "Microsoft.Resources/tags/*", "self.env_id, APP_API": "Microsoft.App/managedEnvironments/read",
              '"registries"': "Microsoft.ManagedIdentity/userAssignedIdentities/assign/action"}
    for marker, action in needed.items():
        expect(f"rôle du hub : {action} manquant pour {marker}", marker not in calls or action in actions)

    # hub.json de l'exemple, complété comme main.bicep le fait.
    params = json.loads((INFRA / "main.parameters.example.json").read_text(encoding="utf-8"))["parameters"]
    config = params["hubConfig"]["value"]
    config["hub"]["backend"].update(kind="aca", subscription="00000000-0000-0000-0000-000000000000", resource_group="rg",
                                    environment="myskills-sessions", storage_account="myskillsfiles", identity_client_id="client",
                                    registry={"server": "myskills.azurecr.io", "identity": "/subscriptions/x/identite"})
    config["egress"]["proxy"] = "http://10.41.0.4:3128"
    for name in params["hubSecrets"]["value"]:
        os.environ.setdefault(name, "s" * 40)
    expect("exemple : secret de session_secrets absent de hubSecrets",
           set(config["hub"]["backend"].get("session_secrets", {}).values()) <= set(params["hubSecrets"]["value"]))
    with tempfile.TemporaryDirectory() as temp:
        path = Path(temp) / "hub.json"
        path.write_text(json.dumps(config), encoding="utf-8")
        loaded, schema_errors = read_spec(path, SCRIPTS / "hub_server.py")
        expect(f"exemple : hub.json hors schéma {schema_errors[:3]}", not schema_errors)
        if loaded is not None and not schema_errors:
            found = [e for e in hub_server.check(loaded, Path(temp)) if "introuvable" not in e]
            expect(f"exemple : hub.json refusé par check {found[:3]}", not found)

    tool = shutil.which("bicep")
    if tool:
        done = subprocess.run([tool, "build", str(INFRA / "main.bicep"), "--stdout"], capture_output=True, text=True, encoding="utf-8")
        expect(f"bicep build : {done.stderr[-300:]}", done.returncode == 0)
    else:
        warnings.append("CLI bicep absente : main.bicep non compilé (az bicep install, ou binaire bicep sur le PATH)")
    print(json.dumps({"checks": "infra-aca", "errors": errors, "warnings": warnings}, ensure_ascii=False))
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
