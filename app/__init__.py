from flask import Flask
from flask_cors import CORS
import os
import yaml
from dotenv import load_dotenv

load_dotenv()

def load_config():
    """Load configuration from config.yml file"""
    config_path = os.path.join(os.path.dirname(__file__), '..', 'config.yml')
    try:
        with open(config_path, 'r') as file:
            config = yaml.safe_load(file)
        return config
    except FileNotFoundError:
        print(f"Warning: config.yml not found at {config_path}")
        return {}
    except yaml.YAMLError as e:
        print(f"Error parsing config.yml: {e}")
        return {}

def create_app():
    app = Flask(__name__)
    
    # Load configuration
    config = load_config()
    
    # Enable CORS for all routes
    cors_origins = config.get('api', {}).get('cors_origins', ['*'])
    CORS(app, origins=cors_origins)
    
    # Load configuration from environment variables and config file
    app.config['SECRET_KEY'] = os.getenv('SECRET_KEY', 'dev-secret-key')
    app.config['DEBUG'] = os.getenv('DEBUG', 'False').lower() == 'true'
    app.config['PORT'] = int(os.getenv('PORT', config.get('server', {}).get('port', 5000)))
    
    # Store config in app for access by other modules
    app.config['APP_CONFIG'] = config
    
    # Register blueprints
    from app.routes import main_bp
    app.register_blueprint(main_bp, url_prefix='/api')
    
    return app
