"""Regles metier sans dependance HTTP ou Redis."""
from datetime import datetime
from services.store import now


class Invalid(ValueError):
    pass


class Conflict(Invalid):
    pass


def text(value, field):
    if not isinstance(value, str) or not value.strip() or len(value) > 200:
        raise Invalid(field + " doit etre un texte non vide de 200 caracteres maximum")
    return value


def integer(value, field, minimum=0):
    if type(value) is not int or value < minimum or value > 100000000:
        raise Invalid(field + " doit etre un entier dans les limites autorisees")
    return value


class Domain:
    def __init__(self, store):
        self.store = store

    def create_product(self, body):
        product = {
            "produitId": text(body.get("produitId"), "produitId"),
            "nom": text(body.get("nom"), "nom"),
            "prixCentimes": integer(body.get("prixCentimes"), "prixCentimes"),
            "stockDisponible": integer(body.get("stockDisponible"), "stockDisponible"),
            "version": 1,
        }
        with self.store.transaction() as db:
            if self.store.get(db, "produit", product["produitId"]):
                raise Conflict("Ce produit existe deja")
            self.store.put(db, "produit", product["produitId"], product)
            self.store.emit(db, "ProduitCree", product["produitId"], product, ["commande"])
        return product

    def update_product(self, identifier, body):
        version = integer(body.get("versionAttendue"), "versionAttendue", 1)
        if not any(field in body for field in ("prixCentimes", "stockDisponible")):
            raise Invalid("Indiquer prixCentimes ou stockDisponible")
        with self.store.transaction() as db:
            product = self.store.get(db, "produit", identifier)
            if not product:
                raise Invalid("Produit inconnu")
            if product["version"] != version:
                raise Conflict("Version obsolete : relire le produit")
            for field in ("prixCentimes", "stockDisponible"):
                if field in body:
                    product[field] = integer(body[field], field)
            product["version"] += 1
            self.store.put(db, "produit", identifier, product)
            self.store.emit(db, "ProduitModifie", identifier, product, ["commande"])
        return product

    def request_order(self, body):
        identifier = text(body.get("commandeId"), "commandeId")
        user = text(body.get("utilisateurId"), "utilisateurId")
        slot = text(body.get("creneauRetrait"), "creneauRetrait")
        try:
            parsed = datetime.fromisoformat(slot.replace("Z", "+00:00"))
            if parsed.tzinfo is None:
                raise ValueError()
        except ValueError:
            raise Invalid("creneauRetrait doit etre une date ISO avec fuseau")
        lines = body.get("lignes")
        if not isinstance(lines, list) or not 1 <= len(lines) <= 100:
            raise Invalid("Une commande doit contenir 1 a 100 lignes")
        grouped = {}
        for line in lines:
            if not isinstance(line, dict):
                raise Invalid("Ligne invalide")
            pid = text(line.get("produitId"), "produitId")
            grouped[pid] = grouped.get(pid, 0) + integer(line.get("quantite"), "quantite", 1)
            integer(grouped[pid], "quantite totale", 1)
        request = dict(commandeId=identifier, utilisateurId=user, creneauRetrait=slot,
                       lignes=[dict(produitId=p, quantite=q) for p, q in sorted(grouped.items())])
        with self.store.transaction() as db:
            existing = self.store.get(db, "commande", identifier)
            if existing:
                if existing["demande"] != request:
                    raise Conflict("commandeId reutilise avec une autre demande")
                return existing, False
            order = dict(request, demande=request, statut="EN_ATTENTE_STOCK",
                         version=1, dateCreation=now())
            self.store.put(db, "commande", identifier, order)
            self.store.emit(db, "CommandeDemandee", identifier, request, ["catalogue"])
        return order, True

    def transition(self, identifier, status):
        status = text(status, "statut")
        with self.store.transaction() as db:
            order = self.store.get(db, "commande", identifier)
            if order is None:
                raise Invalid("Commande inconnue")
            allowed = {"EN_PREPARATION": "PRETE", "PRETE": "RETIREE"}
            if status == "ANNULEE" and order["statut"] in ("EN_ATTENTE_STOCK", "EN_PREPARATION", "PRETE"):
                order["statut"] = status
                order["version"] += 1
                self.store.put(db, "commande", identifier, order)
                self.store.emit(db, "CommandeAnnulee", identifier, order, ["catalogue", "notification"])
                return order
            if order["statut"] == status:
                return order
            if allowed.get(order["statut"]) != status:
                raise Conflict("Transition de statut interdite")
            order["statut"] = status
            order["version"] += 1
            if status == "RETIREE":
                order["dateRetrait"] = now()
            self.store.put(db, "commande", identifier, order)
            self.store.emit(db, "CommandePrete" if status == "PRETE" else "CommandeRetiree",
                            identifier, order, ["notification", "statistique"])
        return order

    def handle(self, db, event):
        role, name, data = self.store.service, event["type"], event["data"]
        if role == "catalogue" and name == "CommandeDemandee":
            self.reserve(db, data)
        elif role == "catalogue" and name == "CommandeAnnulee":
            self.release(db, data)
        elif role == "commande" and name in ("ProduitCree", "ProduitModifie", "StockProduitModifie"):
            previous = self.store.get(db, "replica", data["produitId"])
            if previous is None or previous["version"] < data["version"]:
                self.store.put(db, "replica", data["produitId"], data)
        elif role == "commande" and name in ("StockReserve", "StockRefuse"):
            order = self.store.get(db, "commande", data["commandeId"])
            if not order:
                raise Invalid("Commande source manquante")
            if order["statut"] != "EN_ATTENTE_STOCK":
                return
            order.update(data)
            order["statut"] = "EN_PREPARATION" if name == "StockReserve" else "REFUSEE"
            order["version"] += 1
            self.store.put(db, "commande", data["commandeId"], order)
            self.store.emit(db, "CommandeCreee" if name == "StockReserve" else "CommandeRefusee",
                            data["commandeId"], order, ["notification"])
        elif role == "commande" and name == "StockRestitue":
            order = self.store.get(db, "commande", data["commandeId"])
            if order and order.get("statut") == "ANNULEE":
                order["stockRestitue"] = True
                order["version"] += 1
                self.store.put(db, "commande", data["commandeId"], order)
        elif role == "notification" and name.startswith("Commande"):
            previous = self.store.get(db, "replica", data["commandeId"])
            if previous is None or previous["version"] < data["version"]:
                self.store.put(db, "replica", data["commandeId"], data)
            notification = dict(notificationId=event["eventId"], commandeId=data["commandeId"],
                                utilisateurId=data["utilisateurId"], type=name,
                                statutEnvoi="A_ENVOYER", message="Commande " + data["commandeId"]
                                + " : " + data["statut"])
            self.store.put(db, "notification", event["eventId"], notification)
        elif role == "statistique" and name == "CommandeRetiree":
            self.project(db, data)

    def reserve(self, db, request):
        identifier = request["commandeId"]
        if self.store.get(db, "reservation", identifier):
            return
        if self.store.get(db, "annulation", identifier):
            self.store.put(db, "reservation", identifier, dict(commandeId=identifier, acceptee=False,
                            motif="Commande annulee avant reservation"))
            return
        products, lines = [], []
        for line in request["lignes"]:
            product = self.store.get(db, "produit", line["produitId"])
            if product is None or product["stockDisponible"] < line["quantite"]:
                result = dict(commandeId=identifier, motif="Produit absent ou stock insuffisant")
                self.store.put(db, "reservation", identifier, dict(result, acceptee=False))
                self.store.emit(db, "StockRefuse", identifier, result, ["commande"])
                return
            products.append((product, line["quantite"]))
            lines.append(dict(produitId=product["produitId"], nomProduitAchat=product["nom"],
                              prixUnitaireCentimes=product["prixCentimes"], quantite=line["quantite"]))
        for product, quantity in products:
            product["stockDisponible"] -= quantity
            product["version"] += 1
            self.store.put(db, "produit", product["produitId"], product)
            self.store.emit(db, "StockProduitModifie", product["produitId"], product, ["commande"])
        result = dict(commandeId=identifier, lignes=lines,
                      montantTotalCentimes=sum(l["quantite"] * l["prixUnitaireCentimes"] for l in lines))
        self.store.put(db, "reservation", identifier, dict(result, acceptee=True))
        self.store.emit(db, "StockReserve", identifier, result, ["commande"])

    def release(self, db, order):
        identifier = order["commandeId"]
        reservation = self.store.get(db, "reservation", identifier)
        if reservation is None:
            self.store.put(db, "annulation", identifier, {"commandeId": identifier})
            self.store.emit(db, "StockRestitue", identifier,
                            dict(commandeId=identifier, lignes=[]), ["commande"])
            return
        if not reservation.get("acceptee") or reservation.get("remboursee"):
            return
        for line in reservation["lignes"]:
            product = self.store.get(db, "produit", line["produitId"])
            if product:
                product["stockDisponible"] += line["quantite"]
                product["version"] += 1
                self.store.put(db, "produit", line["produitId"], product)
                self.store.emit(db, "StockProduitModifie", line["produitId"], product, ["commande"])
        reservation["remboursee"] = True
        self.store.put(db, "reservation", identifier, reservation)
        self.store.emit(db, "StockRestitue", identifier,
                        dict(commandeId=identifier, lignes=reservation["lignes"]), ["commande"])

    def project(self, db, order):
        identifier = order["commandeId"]
        if self.store.get(db, "commande-projetee", identifier):
            return
        day = order["dateRetrait"][:10]
        grouped = {}
        for line in order["lignes"]:
            qty, revenue = grouped.get(line["produitId"], (0, 0))
            grouped[line["produitId"]] = (qty + line["quantite"],
                                        revenue + line["quantite"] * line["prixUnitaireCentimes"])
        for pid, (qty, revenue) in grouped.items():
            key = day + ":" + pid
            stats = self.store.get(db, "statistique", key) or dict(
                date=day, produitId=pid, quantiteVendue=0, chiffreAffairesCentimes=0, nombreCommandes=0)
            stats["quantiteVendue"] += qty
            stats["chiffreAffairesCentimes"] += revenue
            stats["nombreCommandes"] += 1
            self.store.put(db, "statistique", key, stats)
        self.store.put(db, "commande-projetee", identifier, order)
