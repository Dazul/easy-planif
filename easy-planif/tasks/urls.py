from django.urls import path
from . import views

app_name = 'tasks'
urlpatterns = [
    path('tasks', views.TasksView.as_view(), name='tasks'),
    path('addTask', views.add_task, name='add_task'),
    path('tasks/<int:pk>/edit', views.edit_task, name='edit_task'),
    path('authorizations', views.AuthorizationsView.as_view(), name='authorizations'),
    path('authorizations/<int:employee_id>', views.EmployeeAuthorizationsView.as_view(), name='employee_authorizations'),
    path('addAuthorization', views.add_authorization, name='addAuthorization'),
    path('comments', views.CommentsView.as_view(), name='comments'),
    path('comments/<int:employee_id>', views.EmployeeCommentsView.as_view(), name='employee_comments'),
    path('addComment', views.add_comment, name='addComment'),
    path('commentTypes', views.CommentTypeView.as_view(), name='commentTypes'),
    path('addCommentType', views.add_comment_type, name='addCommentType'),
]
