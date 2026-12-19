"""Serve the isolated report fixture for browser verification."""
import run_e2e
import uvicorn

run_e2e.save = lambda data: None
run_e2e.initialize()
from app.main import app

uvicorn.run(app, host="127.0.0.1", port=8147, log_level="warning")
