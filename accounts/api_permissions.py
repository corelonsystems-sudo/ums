from rest_framework.permissions import BasePermission, SAFE_METHODS


class RoleBasedPermission(BasePermission):
    read_roles = None
    write_roles = ()

    def has_permission(self, request, view):
        user = request.user
        if not user or not user.is_authenticated:
            return False
        if user.is_superuser or user.role == 'admin':
            return True
        if request.method in SAFE_METHODS and self.read_roles is None:
            return True
        roles = self.read_roles if request.method in SAFE_METHODS else self.write_roles
        return user.role in roles


class AdminRegistrarWrite(RoleBasedPermission):
    write_roles = ('registrar',)


class AdminOnly(RoleBasedPermission):
    read_roles = ()
    write_roles = ()


class StudentRecordAccess(RoleBasedPermission):
    read_roles = ('registrar', 'finance', 'student')
    write_roles = ('registrar',)


class AcademicRecordAccess(RoleBasedPermission):
    read_roles = ('registrar', 'lecturer', 'student', 'faculty_dean', 'department_head')
    write_roles = ('registrar', 'lecturer')


class FinanceRecordAccess(RoleBasedPermission):
    read_roles = ('finance', 'student')
    write_roles = ('finance',)


class StaffProfileAccess(RoleBasedPermission):
    read_roles = ('registrar', 'lecturer', 'finance', 'librarian', 'hostel_manager')
    write_roles = ('registrar',)


class FinanceStaffAccess(RoleBasedPermission):
    read_roles = ('finance',)
    write_roles = ('finance',)


class AcademicReportAccess(RoleBasedPermission):
    read_roles = ('registrar',)


class LeaveRequestAccess(RoleBasedPermission):
    read_roles = ('registrar', 'lecturer', 'finance', 'librarian', 'hostel_manager')
    write_roles = ('registrar',)

    def has_permission(self, request, view):
        user = request.user
        if not user or not user.is_authenticated:
            return False
        if user.is_superuser or user.role == 'admin':
            return True
        if request.method in SAFE_METHODS:
            return user.role in self.read_roles
        if view.action == 'create':
            return user.role in ('registrar', 'lecturer', 'finance', 'librarian', 'hostel_manager')
        return user.role == 'registrar'


class AnnouncementAccess(RoleBasedPermission):
    write_roles = ('registrar', 'lecturer')


class DocumentAccess(RoleBasedPermission):
    read_roles = ('registrar', 'lecturer', 'finance', 'librarian', 'hostel_manager', 'student')
    write_roles = ('registrar',)
