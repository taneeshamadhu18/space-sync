from django.contrib.auth.models import User
from rest_framework import status
from rest_framework.authtoken.models import Token
from rest_framework.test import APITestCase

from .models import Project, Space, Workspace


class SpaceSyncAPITestCase(APITestCase):
    def setUp(self):
        self.user = User.objects.create_user(username='owner', password='pass')
        self.other_user = User.objects.create_user(username='other', password='pass')
        self.workspace = Workspace.objects.create(name='Studio A', owner=self.user)
        self.second_workspace = Workspace.objects.create(name='Studio B', owner=self.user)
        self.other_workspace = Workspace.objects.create(name='Other Studio', owner=self.other_user)
        self.project = Project.objects.create(
            name='Main Project',
            client_name='Client',
            workspace=self.workspace,
        )
        self.other_project = Project.objects.create(
            name='Other Project',
            client_name='Other Client',
            workspace=self.other_workspace,
        )
        self.space = Space.objects.create(
            name='Bedroom',
            project=self.project,
            width=10,
            length=12,
        )
        token, _ = Token.objects.get_or_create(user=self.user)
        self.client.credentials(HTTP_AUTHORIZATION=f'Token {token.key}')

    def test_users_only_see_their_projects(self):
        response = self.client.get('/api/projects/')

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        names = {project['name'] for project in response.data['results']}
        self.assertIn(self.project.name, names)
        self.assertNotIn(self.other_project.name, names)

    def test_project_can_be_created_in_requested_workspace(self):
        response = self.client.post('/api/projects/', {
            'name': 'Second Workspace Project',
            'client_name': 'Client',
            'workspace': self.second_workspace.id,
        })

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        project = Project.objects.get(id=response.data['id'])
        self.assertEqual(project.workspace, self.second_workspace)

    def test_partial_dimension_update_uses_existing_other_dimension(self):
        response = self.client.patch(
            f'/api/spaces/{self.space.id}/',
            {'width': '11.00', 'version': self.space.version},
            format='json',
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.space.refresh_from_db()
        self.assertEqual(str(self.space.width), '11.00')
        self.assertEqual(str(self.space.length), '12.00')
        self.assertEqual(self.space.version, 2)

    def test_version_conflict_returns_409(self):
        self.space.version = 3
        self.space.save()

        response = self.client.patch(
            f'/api/spaces/{self.space.id}/',
            {'name': 'Renamed', 'version': 1},
            format='json',
        )

        self.assertEqual(response.status_code, status.HTTP_409_CONFLICT)
        self.assertEqual(response.data['current_version'], 3)

    def test_bulk_create_rolls_back_when_any_space_is_invalid(self):
        response = self.client.post('/api/spaces/bulk_create/', {
            'project': self.project.id,
            'spaces': [
                {'name': 'Office', 'width': 8, 'length': 10},
                {'name': 'Broken', 'width': -1, 'length': 10},
            ],
        }, format='json')

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertFalse(Space.objects.filter(name='Office').exists())

    def test_cannot_bulk_delete_another_users_space(self):
        other_space = Space.objects.create(
            name='Private',
            project=self.other_project,
            width=5,
            length=5,
        )

        response = self.client.post('/api/spaces/bulk_delete/', {
            'ids': [self.space.id, other_space.id],
        }, format='json')

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertTrue(Space.objects.filter(id=self.space.id).exists())
        self.assertTrue(Space.objects.filter(id=other_space.id).exists())
