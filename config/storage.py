"""File storage for user uploads (avatars and task attachments).

With Supabase Storage configured, files live in a private bucket reached
through Supabase's S3-compatible API. Browsers never get a bucket URL: every
file is still served by tasks.views.protected_media, which checks that the
signed-in user may see it and streams it back. That keeps access control,
download headers and the Content-Security-Policy unchanged.
"""
from django.conf import settings
from django.utils.encoding import filepath_to_uri
from storages.backends.s3 import S3Storage


class SupabaseMediaStorage(S3Storage):
    # Private bucket, no public ACLs; never overwrite an existing upload.
    default_acl = None
    file_overwrite = False
    querystring_auth = True
    signature_version = 's3v4'
    addressing_style = 'path'

    def url(self, name, parameters=None, expire=None, http_method=None):
        # Route through the permission-checked media view, not the bucket.
        return f'{settings.MEDIA_URL}{filepath_to_uri(name)}'
