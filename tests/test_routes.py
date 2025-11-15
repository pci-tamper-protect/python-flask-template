import pytest
import json

class TestHealthEndpoint:
    """Test cases for the health check endpoint."""
    
    def test_health_check_success(self, client):
        """Test that health check returns 200 status."""
        response = client.get('/api/health')
        assert response.status_code == 200
        
        data = json.loads(response.data)
        assert data['status'] == 'healthy'
        assert data['message'] == 'API is running'

class TestHelloEndpoint:
    """Test cases for the hello endpoint."""
    
    def test_hello_default(self, client):
        """Test hello endpoint with default name."""
        response = client.get('/api/hello')
        assert response.status_code == 200
        
        data = json.loads(response.data)
        assert data['message'] == 'Hello, World!'
        assert data['status'] == 'success'
    
    def test_hello_with_name(self, client):
        """Test hello endpoint with custom name."""
        response = client.get('/api/hello?name=Alice')
        assert response.status_code == 200
        
        data = json.loads(response.data)
        assert data['message'] == 'Hello, Alice!'
        assert data['status'] == 'success'

class TestUsersEndpoint:
    """Test cases for the users endpoints."""
    
    def test_get_users_success(self, client):
        """Test getting users returns 200 status."""
        response = client.get('/api/users')
        assert response.status_code == 200
        
        data = json.loads(response.data)
        assert 'users' in data
        assert 'count' in data
        assert data['count'] == 2
        assert len(data['users']) == 2
    
    def test_create_user_success(self, client):
        """Test creating a user with valid data."""
        user_data = {
            'name': 'Test User',
            'email': 'test@example.com'
        }
        
        response = client.post(
            '/api/users',
            data=json.dumps(user_data),
            content_type='application/json'
        )
        
        assert response.status_code == 201
        
        data = json.loads(response.data)
        assert data['message'] == 'User created successfully'
        assert 'user' in data
        assert data['user']['name'] == 'Test User'
        assert data['user']['email'] == 'test@example.com'
    
    def test_create_user_missing_fields(self, client):
        """Test creating a user with missing required fields."""
        user_data = {
            'name': 'Test User'
            # Missing email
        }
        
        response = client.post(
            '/api/users',
            data=json.dumps(user_data),
            content_type='application/json'
        )
        
        assert response.status_code == 400
        
        data = json.loads(response.data)
        assert 'error' in data
        assert 'Missing required fields' in data['error']
    
    def test_create_user_empty_data(self, client):
        """Test creating a user with empty data."""
        response = client.post(
            '/api/users',
            data=json.dumps({}),
            content_type='application/json'
        )
        
        assert response.status_code == 400
        
        data = json.loads(response.data)
        assert 'error' in data

class TestErrorHandlers:
    """Test cases for error handlers."""
    
    def test_404_error(self, client):
        """Test 404 error handler."""
        response = client.get('/api/nonexistent')
        assert response.status_code == 404
        
        data = json.loads(response.data)
        assert 'error' in data
        assert data['error'] == 'Endpoint not found'
