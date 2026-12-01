from aquaguard import create_app


def test_compiled_frontend_assets_are_served():
    client = create_app().test_client()

    for asset in (
        '/static/css/app.css',
        '/static/css/kiosk.css',
        '/static/css/maintenance.css',
        '/static/js/dashboard.js',
        '/static/js/kiosk.js',
        '/static/js/maintenance.js',
    ):
        response = client.get(asset)
        assert response.status_code == 200, asset


def test_kiosk_loads_its_compiled_module():
    response = create_app().test_client().get('/kiosk')

    assert response.status_code == 200
    assert b'/static/js/kiosk.js' in response.data
