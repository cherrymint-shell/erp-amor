from simple_history.admin import SimpleHistoryAdmin
from django.contrib import admin
from .models import Project, ProjectAlias, Category, Expense, UserProfile, AuditLog, SystemSetting, Document, Vendor, WorkNotification, SavedView, WorkspacePreference


class ProjectAliasInline(admin.TabularInline):
    model = ProjectAlias
    extra = 0

@admin.register(Project)
class ProjectAdmin(SimpleHistoryAdmin):
    list_display = ('code', 'name', 'manager', 'type', 'actual_cost_clp')
    search_fields = ('code', 'name')
    inlines = [ProjectAliasInline]

@admin.register(Category)
class CategoryAdmin(SimpleHistoryAdmin):
    list_display = ('code', 'name', 'is_active', 'needs_review')
    list_filter = ('is_active', 'needs_review')
    search_fields = ('code', 'name')


@admin.register(Vendor)
class VendorAdmin(admin.ModelAdmin):
    list_display = ('rut', 'name', 'provider_type', 'needs_review')
    list_filter = ('needs_review', 'provider_type')
    search_fields = ('rut', 'name')

@admin.register(Expense)
class ExpenseAdmin(SimpleHistoryAdmin):
    list_display = ('expense_code', 'date', 'project', 'amount_clp', 'approval_status', 'user')
    list_filter = ('project', 'approval_status', 'currency', 'date')
    search_fields = ('expense_code', 'description', 'vendor')

@admin.register(UserProfile)
class UserProfileAdmin(SimpleHistoryAdmin):
    list_display = ('user', 'rut', 'job_title')

@admin.register(AuditLog)
class AuditLogAdmin(SimpleHistoryAdmin):
    list_display = ('timestamp', 'user', 'action', 'entity_name', 'entity_id')
    list_filter = ('action', 'entity_name', 'timestamp')

@admin.register(SystemSetting)
class SystemSettingAdmin(SimpleHistoryAdmin):
    list_display = ('global_budget', 'usd_exchange_rate')

@admin.register(Document)
class DocumentAdmin(SimpleHistoryAdmin):
    list_display = ('title', 'expense', 'uploaded_by', 'uploaded_at')


@admin.register(WorkNotification)
class WorkNotificationAdmin(admin.ModelAdmin):
    list_display = ('created_at', 'recipient', 'module', 'priority', 'title', 'status')
    list_filter = ('module', 'priority', 'status')
    search_fields = ('title', 'message', 'entity_type', 'entity_id', 'recipient__username')
    readonly_fields = ('dedupe_key', 'created_at', 'updated_at', 'read_at', 'resolved_at')


@admin.register(SavedView)
class SavedViewAdmin(admin.ModelAdmin):
    list_display = ('name', 'owner', 'module', 'route_name', 'is_default', 'updated_at')
    list_filter = ('module', 'is_default')
    search_fields = ('name', 'owner__username', 'owner__email')
    readonly_fields = ('created_at', 'updated_at')


@admin.register(WorkspacePreference)
class WorkspacePreferenceAdmin(admin.ModelAdmin):
    list_display = ('user', 'density', 'start_module', 'default_saved_view', 'updated_at')
    list_filter = ('density', 'start_module')
    search_fields = ('user__username', 'user__email')
    readonly_fields = ('created_at', 'updated_at')
