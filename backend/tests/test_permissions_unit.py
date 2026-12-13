from app.domain.enums import Role
from app.domain.permissions import ROLE_PERMISSIONS, Permission, permissions_for


def test_every_permission_is_known_to_admin_except_agent_only_ones():
    missing = set(Permission) - permissions_for(Role.ADMIN)
    assert missing == {Permission.DELIVERY_CREATE, Permission.DASHBOARD_READ_OWN}


def test_unknown_role_has_no_permission():
    assert permissions_for("ghost") == frozenset()  # type: ignore[arg-type]


def test_client_and_agent_have_no_management_rights():
    forbidden = {Permission.USER_MANAGE, Permission.AUDIT_READ, Permission.PRODUCT_MANAGE, Permission.STOCK_MANAGE,
                 Permission.PRODUCT_COST_READ, Permission.DASHBOARD_READ, Permission.DELIVERY_CANCEL,
                 Permission.CLIENT_VALIDATE, Permission.ORDER_ASSIGN}
    for role in (Role.CLIENT, Role.DELIVERY_AGENT):
        assert not (forbidden & ROLE_PERMISSIONS[role]), role


def test_only_admin_manages_users_and_reads_audit():
    for role, perms in ROLE_PERMISSIONS.items():
        assert (Permission.USER_MANAGE in perms) == (role is Role.ADMIN)
        assert (Permission.AUDIT_READ in perms) == (role is Role.ADMIN)


def test_manager_cannot_manage_accounts_or_catalog_prices():
    perms = ROLE_PERMISSIONS[Role.MANAGER]
    assert Permission.USER_MANAGE not in perms and Permission.PRODUCT_MANAGE not in perms
    assert Permission.ZONE_MANAGE not in perms and Permission.AGENT_MANAGE not in perms
