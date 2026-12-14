from django.contrib.admin import AdminSite

from accounts.models import User


class RoleRestrictedAdminSite(AdminSite):
    site_header = "Online Code Judge Administration"
    site_title = "Code Judge Admin"
    index_title = "Accounts and platform administration"

    def has_permission(self, request):
        user = request.user
        return (
            user.is_active
            and user.is_staff
            and user.is_superuser
            and user.role == User.Role.ADMIN
        )
