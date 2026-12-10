import os
from flask import Flask, jsonify, request
from werkzeug.exceptions import HTTPException
from services.domain import Domain, Invalid, Conflict
from services.store import Store


def create_app(store=None):
    role = os.getenv("SERVICE", "catalogue")
    store = store or Store(os.getenv("DATABASE_PATH", "/data/service.sqlite"), role)
    role = store.service
    app = Flask(__name__)
    app.config["MAX_CONTENT_LENGTH"] = 65536
    app.config["STORE"] = store
    domain = Domain(store)

    @app.errorhandler(Invalid)
    def invalid(error):
        return jsonify(error=str(error)), 409 if isinstance(error, Conflict) else 400

    @app.errorhandler(HTTPException)
    def http_error(error):
        return jsonify(error=error.description), error.code

    def body():
        value = request.get_json()
        if not isinstance(value, dict):
            raise Invalid("Un objet JSON est requis")
        return value

    @app.get("/health")
    def health():
        with store.transaction() as db:
            db.execute("SELECT 1")
        return jsonify(service=role, status="ok")

    @app.get("/operations")
    def operations():
        with store.transaction() as db:
            return jsonify(
                service=role,
                outboxPending=db.execute("SELECT count(*) FROM outbox WHERE sent_at IS NULL").fetchone()[0],
                outboxSent=db.execute("SELECT count(*) FROM outbox WHERE sent_at IS NOT NULL").fetchone()[0],
                inboxProcessed=db.execute("SELECT count(*) FROM inbox").fetchone()[0],
                deadLetters=[dict(row) for row in db.execute("SELECT * FROM dead_letters ORDER BY created_at DESC LIMIT 20")])

    def collection(kind):
        with store.transaction() as db:
            return jsonify(store.all(db, kind))

    if role == "catalogue":
        @app.get("/produits")
        def products():
            return collection("produit")

        @app.post("/produits")
        def product_create():
            return jsonify(domain.create_product(body())), 201

        @app.patch("/produits/<identifier>")
        def product_update(identifier):
            return jsonify(domain.update_product(identifier, body()))

    if role == "commande":
        @app.get("/produits")
        def replicas():
            return collection("replica")

        @app.post("/commandes")
        def order_create():
            order, created = domain.request_order(body())
            return jsonify(order), 202 if created else 200

        @app.get("/commandes/<identifier>")
        def order_read(identifier):
            with store.transaction() as db:
                order = store.get(db, "commande", identifier)
                return (jsonify(order), 200) if order else (jsonify(error="Commande inconnue"), 404)

        @app.patch("/commandes/<identifier>/statut")
        def order_transition(identifier):
            return jsonify(domain.transition(identifier, body().get("statut")))

    if role == "notification":
        @app.get("/notifications")
        def notifications():
            return collection("notification")

    if role == "statistique":
        @app.get("/statistiques")
        def statistics():
            with store.transaction() as db:
                stats = store.all(db, "statistique")
            day = request.args.get("date")
            if day:
                stats = [s for s in stats if s["date"] == day]
            product = request.args.get("produitId")
            if product:
                stats = [s for s in stats if s["produitId"] == product]
            return jsonify(sorted(stats, key=lambda s: (-s["quantiteVendue"], s["produitId"]))[:5])
    return app
