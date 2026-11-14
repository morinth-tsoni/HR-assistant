import importlib.util
from pathlib import Path
import pytest

spec=importlib.util.spec_from_file_location("showcase_launcher",Path(__file__).resolve().parents[2]/"scripts/showcase.py")
launcher=importlib.util.module_from_spec(spec);spec.loader.exec_module(launcher)


def test_launcher_does_not_inherit_restored_customer_database_or_live_ai():
    original={"DATABASE_URL":"customer-standard","DEMO_DATABASE_URL":"restored-user-db","GEMINI_API_KEY":"private-key","AI_ENABLED":"true","AI_QUALIFICATION_FILE":"user-receipt","DEMO_WEB_PORT":"existing-port","COMPOSE_FILE":"other-service","PATH":"keep-path","DOCKER_HOST":"local-engine"}
    result=launcher.clean_environment(original)
    assert result=={"PATH":"keep-path","DOCKER_HOST":"local-engine"}
    assert original["DEMO_DATABASE_URL"]=="restored-user-db"


def test_install_requires_explicit_ack_and_shutdown_preserves_volume():
    with pytest.raises(ValueError):launcher.command("install",owner_email="hr@example.test")
    command=launcher.command("install",owner_email="hr@example.test",acknowledged=True)
    assert command[-3:]==["--owner-email","hr@example.test","--acknowledge-synthetic"]
    assert launcher.PROJECT in command
    assert "--volumes" not in launcher.command("stop")
