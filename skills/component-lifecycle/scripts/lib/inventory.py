"""Composants déclarés dans les manifestes d'un dépôt ou un SBOM CycloneDX : nom, version, purl, origine."""
from __future__ import annotations

import json
import re
import xml.etree.ElementTree as ET
from pathlib import Path
from urllib.parse import quote, unquote

NAMES = ("package-lock.json", "requirements*.txt", "uv.lock", "poetry.lock", "pom.xml", "*.csproj", "go.mod", "composer.lock",
         "Dockerfile*", "*.cdx.json", "bom.json")
SKIPPED = {"node_modules", ".git", ".venv", "venv", "dist", "build", "target", "vendor", ".myskills-tmp", ".historique"}
PURL = re.compile(r"^pkg:([a-z0-9.+-]+)/(.+?)(?:@([^?#]+))?(?:[?#].*)?$", re.I)


class ManifestError(Exception):
    pass


def split_purl(purl: str) -> tuple[str, str, str] | None:
    """(type, nom complet, version) d'un purl ; le nom Maven devient groupe:artefact, comme dans OSV."""
    match = PURL.match(purl)
    if not match:
        return None
    kind, name = match.group(1).lower(), unquote(match.group(2))
    return kind, name.replace("/", ":") if kind == "maven" else name, unquote(match.group(3) or "")


def component(kind: str, name: str, version: str, where: str, dev: bool = False) -> dict:
    path = "/".join(quote(p, safe="") for p in (name.split(":") if kind == "maven" else name.split("/")))
    return {"name": name, "version": version, "purl": f"pkg:{kind}/{path}" + (f"@{quote(version, safe='.-_~')}" if version else ""),
            "where": where, **({"scope": "developpement"} if dev else {})}


def package_lock(text: str, where: str) -> tuple[list[dict], list[str]]:
    data = json.loads(text)
    if "packages" not in data:
        return [], ["format de verrou ancien (version 1) : relancer npm install pour le mettre à jour"]
    return [component("npm", item.get("name") or path.rsplit("node_modules/", 1)[-1], item["version"], where, bool(item.get("dev")))
            for path, item in data["packages"].items() if "node_modules/" in path and item.get("version") and not item.get("link")], []


def requirements(text: str, where: str) -> tuple[list[dict], list[str]]:
    found, loose = [], []
    for line in text.splitlines():
        line = line.split("#")[0].split(";")[0].strip()
        if not line or line.startswith("-"):
            continue
        pinned = re.match(r"^([A-Za-z0-9._-]+)(?:\[[^\]]*\])?\s*===?\s*([^\s,\\*]+)", line)
        if pinned:
            found.append(component("pypi", pinned.group(1), pinned.group(2), where))
        else:
            loose.append(re.split(r"[\s<>=!~\[]", line)[0])
    return found, [f"version non fixée : {', '.join(loose[:5])}{'...' if len(loose) > 5 else ''}"] if loose else []


def python_lock(text: str, where: str) -> tuple[list[dict], list[str]]:
    found = []
    for block in text.split("[[package]]")[1:]:
        fields = dict(re.findall(r'^(name|version)\s*=\s*"([^"]+)"', block, re.M))
        if {"name", "version"} <= set(fields) and not re.search(r"^source\s*=\s*\{\s*(?:virtual|editable)", block, re.M):
            found.append(component("pypi", fields["name"], fields["version"], where))
    return found, []


def xml_root(text: str) -> ET.Element:
    if re.search(r"<!(?:DOCTYPE|ENTITY)", text, re.I):
        raise ManifestError("déclaration DOCTYPE ou ENTITY refusée")
    root = ET.fromstring(text)
    for node in root.iter():
        node.tag = node.tag.rsplit("}", 1)[-1]
    return root


def pom(text: str, where: str) -> tuple[list[dict], list[str]]:
    root = xml_root(text)
    values = {f"${{{p.tag}}}": (p.text or "").strip() for p in root.findall("./properties/*")}
    managed, found, unknown = {}, [], []
    parent = root.find("./parent")
    for dep in ([parent] if parent is not None else []) + root.findall("./dependencyManagement/dependencies/dependency") + root.findall("./dependencies/dependency"):
        field = lambda key, dep=dep: (dep.findtext(key) or "").strip()  # noqa: E731
        name = f"{field('groupId')}:{field('artifactId')}"
        version = values.get(field("version"), field("version")) or managed.get(name, "")
        if not version or "${" in version:
            unknown.append(name)
            continue
        managed[name] = version
        found.append(component("maven", name, version, where, field("scope") == "test"))
    return found, [f"version non résolue (héritée) : {', '.join(unknown[:5])}{'...' if len(unknown) > 5 else ''}"] if unknown else []


def csproj(text: str, where: str) -> tuple[list[dict], list[str]]:
    root, found, unknown = xml_root(text), [], []
    for ref in root.iter("PackageReference"):
        name, version = ref.get("Include"), ref.get("Version") or ref.findtext("Version")
        if name and version and re.match(r"^\d", version):
            found.append(component("nuget", name, version, where))
        elif name:
            unknown.append(name)
    frameworks = re.findall(r"net(\d+\.\d+)", root.findtext(".//TargetFramework") or root.findtext(".//TargetFrameworks") or "")
    found += [{**component("generic", "dotnet", v, where), "product": "dotnet"} for v in frameworks]
    return found, [f"version non fixée : {', '.join(unknown[:5])}"] if unknown else []


def go_mod(text: str, where: str) -> tuple[list[dict], list[str]]:
    found = [component("golang", n, v, where) for n, v in re.findall(r"^\s*(?:require\s+)?([\w.-]+\.[\w./~-]+)\s+(v\d[^\s]*)", text, re.M)]
    go = re.search(r"^go\s+(\d+\.\d+(?:\.\d+)?)", text, re.M)
    return found + ([{**component("generic", "go", go.group(1), where), "product": "go"}] if go else []), []


def composer_lock(text: str, where: str) -> tuple[list[dict], list[str]]:
    data = json.loads(text)
    return [component("composer", p["name"], p["version"], where, key == "packages-dev")
            for key in ("packages", "packages-dev") for p in data.get(key) or []], []


def dockerfile(text: str, where: str) -> tuple[list[dict], list[str]]:
    stages, found, loose = set(), [], []
    for image, stage in re.findall(r"^\s*FROM\s+(?:--\S+\s+)*(\S+)(?:\s+AS\s+(\S+))?", text, re.M | re.I):
        if image not in stages and image != "scratch":
            bare = image.split("@")[0]
            name, _, tag = bare.rpartition(":") if ":" in bare.rsplit("/", 1)[-1] else (bare, "", "")
            version = re.match(r"v?\d+(?:\.\d+)*", tag)
            if version and "$" not in image:
                short = name.removeprefix("docker.io/").removeprefix("library/")
                found.append({**component("docker", short if "/" in short else f"library/{short}", version.group(0), where), "name": short})
            else:
                loose.append(image)
        stages.add(stage)
    return found, [f"image sans version lisible : {', '.join(loose[:5])}"] if loose else []


def cyclonedx(text: str, where: str) -> tuple[list[dict], list[str]]:
    data = json.loads(text)
    if data.get("bomFormat") != "CycloneDX":
        raise ManifestError("SBOM CycloneDX attendu (bomFormat)")
    found, bare = [], 0
    for item in data.get("components", []):
        name = f"{item['group']}/{item['name']}" if item.get("group") else item["name"]
        if item.get("version"):
            found.append({"name": name, "version": item["version"], "where": where, **({"purl": item["purl"]} if item.get("purl") else {})})
        else:
            bare += 1
    return found, [f"{bare} composant(s) sans version"] if bare else []


READERS = [("package-lock.json", package_lock), ("requirements*.txt", requirements), ("uv.lock", python_lock), ("poetry.lock", python_lock),
           ("pom.xml", pom), ("*.csproj", csproj), ("go.mod", go_mod), ("composer.lock", composer_lock), ("Dockerfile*", dockerfile),
           ("*.cdx.json", cyclonedx), ("bom.json", cyclonedx)]


def manifests(path: Path) -> list[Path]:
    if path.is_file():
        return [path]
    return sorted(p for name in NAMES for p in path.rglob(name)
                  if p.is_file() and not p.is_symlink() and not SKIPPED & set(p.relative_to(path).parts[:-1]))


def read(path: Path, where: str) -> tuple[list[dict], list[str]]:
    """Composants et remarques d'un manifeste ; ManifestError s'il n'est pas lisible ou pas reconnu."""
    reader = next((r for pattern, r in READERS if path.match(pattern)), None)
    if reader is None:
        raise ManifestError(f"manifeste non reconnu, attendu : {', '.join(NAMES)}")
    try:
        return reader(path.read_text(encoding="utf-8-sig"), where)
    except (OSError, ValueError, KeyError, TypeError, AttributeError, ET.ParseError) as error:
        raise ManifestError(f"illisible ({type(error).__name__} : {error})") from None
