"""One-worker entrypoint for the disposable lab database."""
from app import app, init_db

init_db()
