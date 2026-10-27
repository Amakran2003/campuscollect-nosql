"""Demonstration sequentielle : agregats, evenements, repliques et projection."""
import json
from pathlib import Path
import subprocess
import uuid

ROOT = Path(__file__).resolve().parents[1]
PREFIX = "training:campuscollect:" + uuid.uuid4().hex[:12] + ":"


def redis(*args):
    command = ["docker", "compose", "exec", "-T", "redis", "redis-cli", "--json"]
    result = subprocess.run(command + [str(a) for a in args], cwd=ROOT,
                            check=True, capture_output=True, text=True)
    try:
        return json.loads(result.stdout)
    except json.JSONDecodeError as error:
        raise RuntimeError(result.stdout + result.stderr) from error


def key(suffix):
    return PREFIX + suffix


def put(suffix, value):
    return redis("SET", key(suffix), json.dumps(value))


def get(suffix):
    value = redis("GET", key(suffix))
    return json.loads(value) if value else None


def check(condition, label):
    if not condition:
        raise AssertionError(label)
    print("OK - " + label)


def apply_replica(event, suffix):
    old = get(suffix)
    if old and old["version"] >= event["version"]:
        return False
    if old is None and event["version"] != 1:
        raise ValueError("Creer la replique avant de la mettre a jour")
    if old and event["version"] != old["version"] + 1:
        raise ValueError("Version manquante : rejouer le journal dans l'ordre")
    value = dict(old or {})
    value.update(event["nouvelleValeur"])
    value["version"] = event["version"]
    put(suffix, value)
    return True


def project(event):
    order = event["nouvelleValeur"]
    order_id = order["commandeId"]
    if redis("SISMEMBER", key("statistique:commandes-traitees"), order_id):
        return False
    put("statistique:replica:" + order_id, order)
    # Le calcul utilise la copie locale, et non la base du service commande.
    replica = get("statistique:replica:" + order_id)
    day = replica["dateRetrait"][:10]
    grouped = {}
    for line in replica["lignes"]:
        totals = grouped.setdefault(line["produitId"], [0, 0])
        totals[0] += line["quantite"]
        totals[1] += line["quantite"] * line["prixUnitaireCentimes"]
    for product_id, (quantity, revenue) in grouped.items():
        stats = key("statistique:produit:" + day + ":" + product_id)
        redis("HSET", stats, "date", day, "produitId", product_id)
        redis("HINCRBY", stats, "quantiteVendue", quantity)
        redis("HINCRBY", stats, "chiffreAffairesCentimes", revenue)
        redis("HINCRBY", stats, "nombreCommandes", 1)
        redis("ZINCRBY", key("statistique:classement:" + day), quantity, product_id)
    # Suffisant pour cette execution sequentielle, pas atomique face aux pannes.
    redis("SADD", key("statistique:commandes-traitees"), order_id)
    return True


def main():
    events = json.loads((ROOT / "docs/evenements-replication.json").read_text())["evenements"]
    aggregates = json.loads((ROOT / "docs/agregats-services.json").read_text())["agregats"]
    check(redis("PING") == "PONG", "Redis disponible")
    print("Prefixe de cette execution : " + PREFIX)
    put("catalogue:produit:prod-001", aggregates[0]["exemple"])
    put("commande:commande:cmd-001", aggregates[1]["exemple"])
    stream = key("evenements")
    for event in events:
        # Mettre a jour le proprietaire avant de publier le fait correspondant.
        if event["nom"] == "StockProduitModifie":
            product = get("catalogue:produit:prod-001")
            product.update(event["nouvelleValeur"], version=event["version"])
            put("catalogue:produit:prod-001", product)
        if event["nom"] in ("CommandePrete", "CommandeRetiree"):
            order = get("commande:commande:cmd-001")
            order.update(event["nouvelleValeur"], version=event["version"])
            put("commande:commande:cmd-001", order)
        redis("XADD", stream, "*", "payload", json.dumps(event))

    # Les destinataires lisent les messages effectivement stockes dans Redis.
    received = []
    for _, fields in redis("XRANGE", stream, "-", "+"):
        event = json.loads(dict(zip(fields[::2], fields[1::2]))["payload"])
        received.append(event)
        if event["serviceRecepteur"] == "commande-service":
            apply_replica(event, "commande:replica:prod-001")
        elif event["serviceRecepteur"] == "notification-service":
            if apply_replica(event, "notification:replica:cmd-001"):
                replica = get("notification:replica:cmd-001")
                ready = replica["statut"] == "PRETE"
                notification = {
                    "notificationId": "notif-" + event["evenementId"],
                    "commandeId": replica["commandeId"],
                    "utilisateurId": replica["utilisateurId"],
                    "type": "COMMANDE_PRETE" if ready else "COMMANDE_CREEE",
                    "message": "Votre commande cmd-001 est prete." if ready
                               else "Votre commande cmd-001 est en preparation.",
                    "statutEnvoi": "A_ENVOYER",
                }
                put("notification:notification:" + notification["notificationId"], notification)
        elif event["serviceRecepteur"] == "statistique-service":
            project(event)

    replica = get("commande:replica:prod-001")
    check(replica["stockDisponible"] == 23 and replica["nom"] == "Sandwich poulet",
          "Creation puis mise a jour partielle de la replique produit")
    check(not apply_replica(received[0], "commande:replica:prod-001"),
          "Ancienne version ignoree")
    check(get("notification:replica:cmd-001")["statut"] == "PRETE",
          "Creation puis mise a jour de la replique notification")
    check(get("notification:notification:notif-evt-004")["type"] == "COMMANDE_PRETE",
          "Notification prete stockee")
    check(not project(received[-1]), "Relecture sans double comptage sequentiel")
    stats = key("statistique:produit:2026-10-08:prod-001")
    check(redis("HMGET", stats, "quantiteVendue", "chiffreAffairesCentimes",
                "nombreCommandes") == ["2", "900", "1"], "Projection : 2 produits, 900 centimes, 1 commande")
    check(redis("XLEN", stream) == 5, "5 evenements conserves")
    ranking = redis("ZRANGE", key("statistique:classement:2026-10-08"), 0, 4, "REV", "WITHSCORES")
    check(ranking == [["prod-001", 2]],
          "Requete top 5 executable")
    print("Classement :", ranking)
    print("Aucune cle existante supprimee. Les donnees restent consultables.")


if __name__ == "__main__":
    main()
