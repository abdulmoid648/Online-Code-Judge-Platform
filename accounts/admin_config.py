from django.contrib.admin.apps import AdminConfig


class RoleAwareAdminConfig(AdminConfig):
    default_site = "accounts.admin_site.RoleRestrictedAdminSite"
