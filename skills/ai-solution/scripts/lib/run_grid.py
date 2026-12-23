"""Grille de run (references/run-ia.json) : hypothèses de départ copiées dans le brouillon, et leur suivi."""

TODO = "à préciser"
VOLUMES = ("low", "expected", "high")


def euros(amount: float, currency: str, grid: dict) -> float:
    return round(amount * (grid["eur_per_usd"] if currency == "USD" else 1), 5)


def hosted(grid: dict, clouds: list[str]) -> tuple[list[dict], list[dict]]:
    """Modèles et déploiements par appel : clouds demandés (tous par défaut) et partenaires."""
    models, deployments = [], []
    for offer in grid["deployments"]:
        if offer["kind"] == "cloud" and clouds and offer["provider"] not in clouds:
            continue
        converted = f" ; {str(grid['eur_per_usd']).replace('.', ',')} € pour 1 $" if offer["currency"] == "USD" else ""
        for model in offer["models"]:
            price = {k: euros(model[k], offer["currency"], grid) for k in ("input", "output", "cached_input") if k in model}
            models.append({"id": model["id"], "name": model["name"], "hosting": offer["hosting"],
                           "price": {**price, "source": offer["source"] + converted, "date": offer["date"], "assumed": True}})
        deployments.append({"name": offer["name"], "kind": offer["kind"], "models": [m["id"] for m in offer["models"]],
                            "exposure": offer["exposure"], "why": TODO})
    known = {o["provider"] for o in grid["deployments"] if o["kind"] == "cloud"}
    deployments += [{"name": c, "kind": "cloud", "why": TODO, "_a_faire": "absent de la grille : relever modèles et tarifs sur la page du fournisseur"}
                    for c in clouds if c not in known]
    return models, deployments


def self_hosted(grid: dict) -> tuple[list[dict], list[dict]]:
    models, deployments = [], []
    for item in grid["self_hosted"]:
        gpu = grid["gpus"][item["gpu"]]
        models.append({"id": item["id"], "name": item["name"], "hosting": "ue", "retention": "aucun fournisseur de modèle, journaux tenus par l'exploitant",
                       "price": {"input": 0, "output": 0, "source": "auto-hébergé, voir coût fixe", "date": grid["gpus_date"]}})
        source = f"{item['count']} x {gpu['name']}, {str(gpu['hour']).replace('.', ',')} € par heure, {grid['hours_per_month']} h par mois ; {grid['gpus_source']} ; {grid['self_hosted_basis']}"
        deployments.append({"name": f"Auto-hébergé : {item['id'].replace('-', ' ')}", "kind": "auto-heberge", "models": [item["id"]], "why": TODO,
                            "fixed": {"amount": round(item["count"] * gpu["hour"] * grid["hours_per_month"], 2), "days": item["days"],
                                      "source": source, "date": grid["gpus_date"], "assumed": True}})
    return models, deployments


def assumptions(grid: dict, profile: str, users: int, clouds: list[str], with_sources: bool) -> dict:
    """models, deployments, uses et run du brouillon, chaque valeur de la grille marquée assumed."""
    use = grid["profiles"][profile]
    with_sources = with_sources or use.get("sources", False)
    models, deployments = hosted(grid, clouds)
    own_models, own = self_hosted(grid)
    models, deployments, run = models + own_models, deployments + own, []
    for item in grid["run"]:
        if item.get("sources") and not with_sources:
            continue
        row = {"id": item["id"], "name": item["name"], **{k: item[k] for k in ("days", "tokens") if k in item},
               "source": grid["run_basis"] + (f" : {item['note']}" if "note" in item else ""), "assumed": True}
        run.append({**row, "model": grid["embedding"]["id"]} if "tokens" in item else row)
    if any("tokens" in r for r in run):
        vectors = grid["embedding"]
        models.append({"id": vectors["id"], "name": vectors["name"], "hosting": vectors["hosting"],
                       "price": {"input": vectors["input"], "output": 0, "source": vectors["source"], "date": vectors["date"], "assumed": True}})
    calls = {v: users * n for v, n in zip(VOLUMES, use["calls_per_user"])}
    uses = [{"id": profile, "name": use["name"], "model": TODO, "calls_per_month": calls,
             **{k: use[k] for k in ("input_tokens", "output_tokens", "turns", "cached_share")}, "assumed": True,
             "basis": f"profil « {use['label']} », {users} utilisateurs actifs, {use['calls_per_user'][0]} à {use['calls_per_user'][2]} appels par mois chacun ; {grid['profiles_basis']}"}]
    return {"models": models, "deployments": deployments, "uses": uses, "run": run}


def assumed(spec: dict) -> list[str]:
    """Valeurs de la grille encore dans la description, à valider ; tarifs limités aux modèles qui servent."""
    kept = {m for d in spec.get("deployments", []) for m in d.get("models", [])} | {u["model"] for u in spec["uses"]} | {r["model"] for r in spec.get("run", []) if "model" in r}
    out = [f"Volumes et jetons de « {u['name']} » : {u.get('basis', TODO)}" for u in spec["uses"] if u.get("assumed")]
    out += [f"Tarif de {m['name']} : {m['price']['source']}" for m in spec["models"] if m["price"].get("assumed") and m["id"] in kept]
    out += [f"Coût fixe de « {d['name']} » : {d['fixed']['source']}" for d in spec.get("deployments", []) if d.get("fixed", {}).get("assumed")]
    return out + [f"{r['name']} : {r['source']}" for r in spec.get("run", []) if r.get("assumed")]
