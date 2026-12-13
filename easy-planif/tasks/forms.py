from django.forms import ModelForm
from django.utils.translation import gettext_lazy as _
from .models import Tasks, Authorizations, CommentType, Comment

class AddTaskForm(ModelForm):
    class Meta:
        model = Tasks
        fields = '__all__'
        labels = {
            "task_name": _("Task name"),
            "role_group": _("Role group"),
            "counts_independently": _("Counts independently"),
        }

class AddAuthorizationForm(ModelForm):
    class Meta:
        model = Authorizations
        fields = '__all__'

class AddCommentTypeForm(ModelForm):
    class Meta:
        model = CommentType
        fields = '__all__'
        labels = {
            "comment_type": _("Comment type"),
        }

class AddCommentForm(ModelForm):
    class Meta:
        model = Comment
        fields = ['employee', 'comment', 'type']