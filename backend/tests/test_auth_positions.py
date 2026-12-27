import pytest
from pydantic import ValidationError

from app.schemas.auth import PositionEnum, RoleEnum, UserSignupRequest
from app.services.auth_service import POSITION_ROLES, role_for_position


@pytest.mark.parametrize(("position", "role"), POSITION_ROLES.items())
def test_signup_position_keeps_server_role_mapping(position, role):
    payload = UserSignupRequest(
        fullName="Backend Test User",
        email="backend-test@example.com",
        password="valid-test-password",
        position=position,
        role=RoleEnum.END_USER.value,
    )

    assert payload.position.value == position
    assert role_for_position(payload.position) is role


def test_signup_rejects_unknown_position_before_account_creation():
    with pytest.raises(ValidationError, match="position"):
        UserSignupRequest(
            fullName="Backend Test User",
            email="backend-test@example.com",
            password="valid-test-password",
            position="Unknown Developer Role",
        )


def test_position_enum_and_role_map_stay_in_sync():
    assert {position.value for position in PositionEnum} == set(POSITION_ROLES)
