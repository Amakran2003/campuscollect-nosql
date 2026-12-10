import logging
from waitress import serve
from services.api import create_app
from services.messaging import start_workers

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
app = create_app()
start_workers(app.config["STORE"])
serve(app, host="0.0.0.0", port=8080, threads=4)
