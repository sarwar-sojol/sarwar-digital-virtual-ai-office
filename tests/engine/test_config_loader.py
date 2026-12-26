import pytest
from backend.engine.config_loader import load_department_config

def test_load_software_config():
    config = load_department_config("software")
    assert "roles" in config
    assert "PM" in config["roles"]