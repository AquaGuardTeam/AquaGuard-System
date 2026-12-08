import os


class Config:
    # Collect environment-backed settings with practical local defaults.
    TEMPLATES_AUTO_RELOAD = True
    SECRET_KEY = os.getenv('SECRET_KEY')
    DATABASE_URL = os.getenv('DATABASE_URL', 'sqlite:///aquaguard.db')
    PROTOTYPE_DATABASE_URL = os.getenv('PROTOTYPE_DATABASE_URL', 'sqlite:///aquaguard-prototype.db')
    D1_GATEWAY_URL = os.getenv('D1_GATEWAY_URL')
    DEVICE_API_TOKEN = os.getenv('DEVICE_API_TOKEN')
    SUPER_ADMIN_USERNAME = os.getenv('SUPER_ADMIN_USERNAME')
    SUPER_ADMIN_PASSWORD = os.getenv('SUPER_ADMIN_PASSWORD')
    PROTOTYPE_MODE = os.getenv('PROTOTYPE_MODE', 'false').lower() == 'true'
    SIMULATE_SENSOR_READINGS = os.getenv('SIMULATE_SENSOR_READINGS', 'true').lower() == 'true'
    MOVING_AVERAGE_WINDOW = int(os.getenv('MOVING_AVERAGE_WINDOW', '5'))
    DISPENSE_FLOW_RATE_LPM = float(os.getenv('DISPENSE_FLOW_RATE_LPM', '0'))
    FILTER_SERVICE_INTERVAL_DAYS = int(os.getenv('FILTER_SERVICE_INTERVAL_DAYS', '30'))
    DEVICE_HEARTBEAT_TIMEOUT_SECONDS = int(os.getenv('DEVICE_HEARTBEAT_TIMEOUT_SECONDS', '45'))
    MAX_CONTENT_LENGTH = int(os.getenv('MAX_CONTENT_LENGTH', '16384'))
    SESSION_COOKIE_HTTPONLY = True
    SESSION_COOKIE_SAMESITE = 'Lax'
    SESSION_COOKIE_SECURE = os.getenv('SESSION_COOKIE_SECURE', 'false').lower() == 'true'

    @classmethod
    def validate(cls):
        # Validate required environment configuration before the app starts.
        if not cls.SECRET_KEY:
            raise RuntimeError('SECRET_KEY must be set. Copy .env.example and generate a random value.')
