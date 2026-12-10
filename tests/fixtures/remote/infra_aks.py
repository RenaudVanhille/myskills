"""Infrastructure AKS privée en OpenTofu (deploy/remote-mission/infra/aks) : sans Azure, contrôles de ce que le module
promet. Sans tofu : lecture des fichiers (API privée, sans nom public ni compte local, Azure RBAC ; NetworkPolicy
appliquées par Cilium ; nœuds sans adresse publique ; entrée en 443 depuis hub_allowed_ips seulement, le reste
d'Internet refusé ; sortie par une adresse fixe ; images tirées de l'ACR existant par l'identité des nœuds ;
cert-manager limité à la zone DNS, sans secret ; état et plan chiffrés, chiffrement imposé, fournisseurs épinglés et
verrouillés). Avec tofu sur le PATH : tofu fmt -check, init sans backend, validate et test (plans simulés de
tests/plan.tftest.hcl, sans Azure). Init sans accès au registre d'OpenTofu : avertissement.

Usage : python infra_aks.py SKILLS ; rapport JSON (errors, warnings), code 1 si un contrôle échoue.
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
INFRA = ROOT / "deploy" / "remote-mission" / "infra" / "aks"

errors: list[str] = []
warnings: list[str] = []


def expect(label: str, condition: bool) -> None:
    if not condition:
        errors.append(label)


def setting(text: str, name: str) -> str | None:
    """Valeur d'un attribut HCL simple (name = valeur), première occurrence."""
    found = re.search(rf"^\s*{name}\s*=\s*(.+?)\s*(#.*)?$", text, re.M)
    return found.group(1) if found else None


def tofu(tool: str, *args: str, module: Path) -> subprocess.CompletedProcess:
    env = dict(os.environ, TF_DATA_DIR=str(module / ".terraform"), TF_IN_AUTOMATION="1")
    return subprocess.run([tool, *args, "-no-color"], cwd=module, capture_output=True, text=True, encoding="utf-8", env=env)


def main() -> int:
    expect("infra/aca encore présent (Container Apps retiré)", not (INFRA.parent / "aca").exists())
    files = {p.name: p.read_text(encoding="utf-8") for p in INFRA.glob("*.tf")}
    cluster, network, dns, versions = files["cluster.tf"], files["network.tf"], files["dns.tf"], files["versions.tf"]

    for name, value in (("private_cluster_enabled", "true"), ("private_cluster_public_fqdn_enabled", "false"),
                        ("local_account_disabled", "true"), ("azure_rbac_enabled", "true"), ("network_policy", '"cilium"'),
                        ("node_public_ip_enabled", "false"), ("sku_tier", '"Free"'), ("workload_identity_enabled", "true")):
        expect(f"cluster : {name} différent de {value}", setting(cluster, name) == value)
    expect("cluster : sortie sans adresse fixe", "outbound_ip_address_ids = [azurerm_public_ip.egress.id]" in cluster)
    expect("cluster : nombre de nœuds tenu par OpenTofu (autoscaler écrasé)", "ignore_changes = [default_node_pool[0].node_count]" in cluster)
    expect("registre : AcrPull absent ou sur une autre identité que celle des nœuds",
           re.search(r'role_definition_name\s+= "AcrPull"\s+principal_id\s+= azurerm_user_assigned_identity\.kubelet\.principal_id', cluster) is not None)
    expect("registre : identité des nœuds non utilisée par le cluster", "user_assigned_identity_id = azurerm_user_assigned_identity.kubelet.id" in cluster)

    expect("entrée : 443 depuis la liste blanche absente", re.search(
        r'name\s+= "entree-hub".*?source_address_prefixes\s+= length\(var\.hub_allowed_ips\) > 0 \? var\.hub_allowed_ips : null.*?destination_port_range\s+= "443"',
        network, re.S) is not None)
    expect("entrée : le reste d'Internet n'est pas refusé", re.search(
        r'name\s+= "refus-internet".*?direction\s+= "Inbound"\s+access\s+= "Deny".*?source_address_prefix\s+= "Internet"', network, re.S) is not None)
    expect("entrée : port 80 ouvert", '"80"' not in network)

    expect("cert-manager : droit d'écriture hors de la zone DNS", re.search(
        r'scope\s+= local\.dns_zone\.id\s+role_definition_name = "DNS Zone Contributor"', dns) is not None)
    expect("cert-manager : identité sans compte de service précis",
           'subject                   = "system:serviceaccount:${replace(var.cert_manager_service_account, "/", ":")}"' in dns)
    expect("cert-manager : secret au lieu de l'identité de charge de travail", "client_secret" not in dns)

    expect("état : chiffrement non imposé", re.search(r"state \{\s+method\s+= method\.aes_gcm\.etat\s+enforced = true", versions) is not None
           and re.search(r"plan \{\s+method\s+= method\.aes_gcm\.etat\s+enforced = true", versions) is not None)
    expect("état : backend http (GitLab) absent", 'backend "http" {}' in versions)
    pinned = re.findall(r'source\s+= "([^"]+)"\s+version\s+= "= ([0-9.]+)"', versions)
    expect("fournisseurs : versions non épinglées", len(pinned) == len(re.findall(r"source\s+=", versions)) > 0)
    ignored = (INFRA / ".gitignore").read_text(encoding="utf-8").splitlines()
    expect("fournisseurs : .terraform.lock.hcl ignoré par git (empreintes non vérifiées en CI)", ".terraform.lock.hcl" not in ignored)
    lock = INFRA / ".terraform.lock.hcl"
    locked = lock.read_text(encoding="utf-8") if lock.is_file() else ""
    for source, version in pinned:
        entry = next((part for part in locked.split("\nprovider ") if part.lstrip().startswith(f'"registry.opentofu.org/{source}"')), "")
        expect(f"fournisseurs : {source} {version} absent de .terraform.lock.hcl ou sans empreintes h1/zh",
               f'version     = "{version}"' in entry and '"h1:' in entry and '"zh:' in entry)
    providers = re.findall(r'^provider "([^"]+)"', locked, re.M)
    expect(f"verrou : fournisseurs inutilisés {providers}", sorted(providers) == sorted(f"registry.opentofu.org/{s}" for s, _ in pinned))

    example = json.loads((INFRA / "exemple.tfvars.json").read_text(encoding="utf-8"))
    expect("exemple : registre existant absent", set(example.get("existing_registry", {})) == {"name", "resource_group_name"})

    with tempfile.TemporaryDirectory() as temp:
        tool = shutil.which("tofu")
        if not tool:
            warnings.append("OpenTofu absent : module ni validé ni testé (https://opentofu.org/docs/intro/install/)")
        else:
            module = Path(temp) / "aks"  # copie : init n'écrit ni .terraform ni verrou dans le dépôt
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
    print(json.dumps({"checks": "infra-aks", "errors": errors, "warnings": warnings}, ensure_ascii=False))
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
