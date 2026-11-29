import os

from dotenvx import load_dotenv
from flask import Flask
from flask_cors import CORS

load_dotenv()


def create_app():
    app = Flask(__name__)

    CORS(app, origins=os.getenv("CORS_ORIGINS", "*").split(","))

    app.config["SECRET_KEY"] = os.getenv("SECRET_KEY", "dev-secret-key")
    app.config["DEBUG"] = os.getenv("DEBUG", "False").lower() == "true"
    app.config["PORT"] = int(os.getenv("PORT", 5000))

    # Register blueprints
    from app.routes import main_bp

    app.register_blueprint(main_bp, url_prefix="/api")

    return app
