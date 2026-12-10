"""Upload storage behaviour.

`RemoteStorageTests` exercise the real S3 backend and run only when
SUPABASE_STORAGE_* settings point at a bucket (CI runs them against MinIO,
which speaks the same S3 protocol as Supabase Storage).
"""
import io
import unittest
import uuid

from django.conf import settings
from django.core.files.storage import default_storage, storages
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from PIL import Image

from accounts.forms import LEGAL_POLICY_VERSION, ProfileForm
from accounts.models import Organization, Role, User

from .forms import AttachmentForm
from .models import Attachment, Project, Task


def png_bytes():
    buffer = io.BytesIO()
    Image.new('RGB', (4, 4), '#0f766e').save(buffer, format='PNG')
    return buffer.getvalue()


class StorageFixtures(TestCase):
    def setUp(self):
        org = Organization.objects.create(name=f'Storage {uuid.uuid4().hex[:6]}')
        def user(name, role=Role.MEMBER, organization=org):
            return User.objects.create_user(
                name, password='x', role=role, organization=organization,
                legal_acceptance_at=timezone.now(), legal_acceptance_version=LEGAL_POLICY_VERSION)
        self.manager = user('storage-manager', Role.MANAGER)
        self.member = user('storage-member')
        self.outsider = user('storage-outsider', organization=Organization.objects.create(name='Elsewhere'))
        self.project = Project.objects.create(name='S', key='S', owner=self.manager, organization=org)
        self.project.members.add(self.member)
        self.task = Task.objects.create(title='Upload here', project=self.project,
                                        assignee=self.member, reporter=self.manager)


@unittest.skipUnless(settings.USE_SUPABASE_STORAGE, 'Supabase/S3 storage is not configured')
class RemoteStorageTests(StorageFixtures):
    def test_attachment_is_stored_in_bucket_and_served_only_through_media_view(self):
        content = b'%PDF-1.4\nremote storage check ' + uuid.uuid4().hex.encode()
        self.client.force_login(self.member)
        response = self.client.post(reverse('tasks:detail', args=[self.task.pk]), {
            'action': 'attachment', 'note': '',
            'file': SimpleUploadedFile('report.pdf', content),
        })
        self.assertEqual(response.status_code, 302)
        attachment = Attachment.objects.get(task=self.task)
        name = attachment.file.name
        try:
            self.assertEqual(type(storages['default']).__name__, 'SupabaseMediaStorage')
            self.assertTrue(default_storage.exists(name))
            # Links stay on our domain, behind the permission check.
            self.assertEqual(attachment.file.url, f'/media/{name}')

            download = self.client.get(reverse('tasks:attachment_download', args=[attachment.pk]))
            self.assertEqual(download.status_code, 200)
            self.assertEqual(b''.join(download.streaming_content), content)
            self.assertIn('attachment;', download['Content-Disposition'])

            media = self.client.get(attachment.file.url)
            self.assertEqual(b''.join(media.streaming_content), content)

            self.client.force_login(self.outsider)
            self.assertEqual(self.client.get(attachment.file.url).status_code, 404)
        finally:
            default_storage.delete(name)

    def test_same_filename_never_overwrites_an_existing_upload(self):
        first = default_storage.save('attachments/test/same.txt', io.BytesIO(b'one'))
        second = default_storage.save('attachments/test/same.txt', io.BytesIO(b'two'))
        try:
            self.assertNotEqual(first, second)
            with default_storage.open(first) as handle:
                self.assertEqual(handle.read(), b'one')
        finally:
            default_storage.delete(first)
            default_storage.delete(second)

    def test_avatar_upload_is_stored_and_served_to_workspace_members(self):
        self.client.force_login(self.member)
        response = self.client.post(reverse('accounts:profile'), {
            'first_name': 'Sam', 'last_name': 'Lee', 'email': 'sam@example.com',
            'job_title': '', 'phone': '', 'bio': '', 'color': '',
            'avatar': SimpleUploadedFile('me.png', png_bytes(), content_type='image/png'),
        })
        self.assertEqual(response.status_code, 302)
        self.member.refresh_from_db()
        name = self.member.avatar.name
        try:
            self.assertTrue(default_storage.exists(name))
            self.assertEqual(self.member.avatar_url, f'/media/{name}')
            self.client.force_login(self.manager)  # same workspace
            self.assertEqual(self.client.get(self.member.avatar_url).status_code, 200)
            self.client.force_login(self.outsider)
            self.assertEqual(self.client.get(self.member.avatar_url).status_code, 404)
        finally:
            default_storage.delete(name)


class UploadLimitTests(StorageFixtures):
    @override_settings(UPLOADS_ENABLED=False)
    def test_uploads_off_disables_file_inputs_but_notes_still_work(self):
        form = AttachmentForm()
        self.assertTrue(form.fields['file'].disabled)
        self.assertIn('not configured', form.fields['file'].help_text)
        self.assertTrue(AttachmentForm(data={'note': 'Text only'}).is_valid())
        self.assertTrue(ProfileForm(instance=self.member).fields['avatar'].disabled)

        self.client.force_login(self.member)
        page = self.client.get(reverse('tasks:detail', args=[self.task.pk]))
        self.assertContains(page, 'File uploads are not available')

    @override_settings(MAX_UPLOAD_MB=1, MAX_ATTACHMENT_SIZE=1024 * 1024)
    def test_configured_limit_applies_to_attachments_and_avatars(self):
        big = b'a' * (1024 * 1024 + 1)
        form = AttachmentForm(data={'note': ''}, files={'file': SimpleUploadedFile('big.txt', big)})
        self.assertFalse(form.is_valid())
        self.assertIn('1 MB', str(form.errors['file']))

        big_png = png_bytes() + b'\0' * (1024 * 1024)
        profile = ProfileForm(
            data={'first_name': 'A', 'last_name': 'B', 'email': 'a@example.com'},
            files={'avatar': SimpleUploadedFile('big.png', big_png, content_type='image/png')},
            instance=self.member,
        )
        self.assertFalse(profile.is_valid())
        self.assertIn('1 MB', str(profile.errors['avatar']))

    def test_attachment_field_errors_are_shown_on_the_task_page(self):
        self.client.force_login(self.member)
        response = self.client.post(reverse('tasks:detail', args=[self.task.pk]), {
            'action': 'attachment', 'note': '',
            'file': SimpleUploadedFile('virus.exe', b'MZ\0'),
        })
        self.assertContains(response, 'This file type is not allowed.')
