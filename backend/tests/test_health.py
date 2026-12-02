from fastapi.testclient import TestClient

from app.main import create_app

client = TestClient(create_app(':memory:'))


def test_health_endpoint():
    response = client.get('/health')
    assert response.status_code == 200
    data = response.json()
    assert data['status'] == 'ok'
    assert data['phase'] == 'operational'
    assert data['execution_enabled'] is True
    assert data['auth_mode'] in ('dev_fallback', 'supabase_jwt')
    assert data['database_backend'] == 'sqlite_dev'
    assert data['production_mode'] is False


def test_health_cors_allows_local_frontend():
    response = client.get('/health', headers={'Origin': 'http://localhost:5173'})
    assert response.status_code == 200
    assert response.headers.get('access-control-allow-origin') == 'http://localhost:5173'
