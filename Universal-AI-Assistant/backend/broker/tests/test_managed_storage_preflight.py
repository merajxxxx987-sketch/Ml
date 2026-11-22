import io
import unittest

from managed_storage_preflight import probe_object_storage


class FakeBody:
    def __init__(self, value):
        self.value = value

    def read(self):
        return self.value


class FakeS3:
    def __init__(self):
        self.objects = {}

    def put_object(self, *, Bucket, Key, Body, ContentType):
        self.objects[(Bucket, Key)] = Body

    def get_object(self, *, Bucket, Key):
        return {"Body": FakeBody(self.objects[(Bucket, Key)])}

    def delete_object(self, *, Bucket, Key):
        self.objects.pop((Bucket, Key), None)


class ManagedStoragePreflightTests(unittest.TestCase):
    def test_canary_checks_put_get_delete_without_leaving_object(self):
        client = FakeS3()
        result = probe_object_storage(client, "private-bucket")
        self.assertEqual(result, {"upload": True, "read_back": True, "delete": True})
        self.assertEqual(client.objects, {})

    def test_canary_cleans_up_when_readback_fails(self):
        class BadRead(FakeS3):
            def get_object(self, *, Bucket, Key):
                return {"Body": FakeBody(b"not-the-canary")}
        client = BadRead()
        with self.assertRaisesRegex(RuntimeError, "did not match"):
            probe_object_storage(client, "private-bucket")
        self.assertEqual(client.objects, {})


if __name__ == "__main__":
    unittest.main()
