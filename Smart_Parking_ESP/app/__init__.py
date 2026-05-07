from flask import Flask
from app.core.firebase import init_firebase
from app.core.mqtt_client import init_mqtt


def create_app():
    app = Flask(__name__)

    # Init Firebase
    init_firebase()

    # Init MQTT (background thread)
    init_mqtt()

    # Register blueprints
    from app.controllers.web import web_bp
    from app.controllers.api import api_bp

    app.register_blueprint(web_bp)
    app.register_blueprint(api_bp)

    return app
