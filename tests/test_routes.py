import json


class TestHealthEndpoint:
    """Test cases for the health check endpoint."""

    def test_health_check_success(self, client):
        """Test that health check returns 200 status."""
        response = client.get("/api/health")
        assert response.status_code == 200

        data = json.loads(response.data)
        assert data["status"] == "healthy"
        assert data["message"] == "API is running"


class TestHelloEndpoint:
    """Test cases for the hello endpoint."""

    def test_hello_default(self, client):
        """Test hello endpoint with default name."""
        response = client.get("/api/hello")
        assert response.status_code == 200

        data = json.loads(response.data)
        assert data["message"] == "Hello, World!"
        assert data["status"] == "success"

    def test_hello_with_name(self, client):
        """Test hello endpoint with custom name."""
        response = client.get("/api/hello?name=Alice")
        assert response.status_code == 200

        data = json.loads(response.data)
        assert data["message"] == "Hello, Alice!"
        assert data["status"] == "success"


class TestErrorHandlers:
    """Test cases for error handlers."""

    def test_404_error(self, client):
        """Test 404 error handler."""
        response = client.get("/api/nonexistent")
        assert response.status_code == 404

        data = json.loads(response.data)
        assert "error" in data
        assert data["error"] == "Endpoint not found"
