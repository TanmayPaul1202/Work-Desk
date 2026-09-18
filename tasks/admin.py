from django.contrib import admin

from .models import Activity, Attachment, Comment, Project, Task


@admin.register(Project)
class ProjectAdmin(admin.ModelAdmin):
    list_display = ('key', 'name', 'status', 'owner', 'progress', 'created_at')
    list_filter = ('status',)
    search_fields = ('name', 'key')
    filter_horizontal = ('members',)


@admin.register(Task)
class TaskAdmin(admin.ModelAdmin):
    list_display = ('title', 'project', 'status', 'priority', 'category', 'assignee', 'due_date')
    list_filter = ('status', 'priority', 'category', 'project')
    search_fields = ('title', 'description')
    autocomplete_fields = ()


@admin.register(Comment)
class CommentAdmin(admin.ModelAdmin):
    list_display = ('task', 'author', 'created_at')


@admin.register(Attachment)
class AttachmentAdmin(admin.ModelAdmin):
    list_display = ('task', 'uploaded_by', 'filename', 'created_at')
    list_filter = ('created_at',)


@admin.register(Activity)
class ActivityAdmin(admin.ModelAdmin):
    list_display = ('actor', 'verb', 'created_at')
    list_filter = ('created_at',)
