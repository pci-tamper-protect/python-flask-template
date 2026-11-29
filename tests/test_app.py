from app import create_app


class TestAppCreation:
    """Test cases for app creation and configuration."""

    def test_app_creation(self):
        """Test that app can be created successfully."""
        app = create_app()
        assert app is not None
        assert app.config["SECRET_KEY"] is not None

    def test_app_config(self, monkeypatch):
        """Test app configuration defaults (CI sets SECRET_KEY and PORT)."""
        for name in ("SECRET_KEY", "DEBUG", "PORT"):
            monkeypatch.delenv(name, raising=False)
        app = create_app()

        # Test default configuration
        assert app.config["SECRET_KEY"] == "dev-secret-key"
        assert app.config["DEBUG"] is False
        assert app.config["PORT"] == 5000

    def test_app_blueprint_registration(self):
        """Test that blueprints are registered correctly."""
        app = create_app()

        # Check that the main blueprint is registered
        blueprint_names = [bp.name for bp in app.blueprints.values()]
        assert "main" in blueprint_names
