import os
import tempfile
import unittest
from unittest.mock import patch

import project_store


class ProjectStoreTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.env = patch.dict(os.environ, {
            "UAA_PROJECT_DB_PATH": self.temp.name + "/projects.sqlite3",
            "UAA_PROJECT_ROOT": self.temp.name + "/projects",
        }, clear=False)
        self.env.start()

    def tearDown(self):
        self.env.stop()
        self.temp.cleanup()

    def test_templates_are_curated_and_bounded(self):
        templates = project_store.list_templates()
        self.assertEqual({item["id"] for item in templates},
                         {"python-cli", "web-static", "android-kotlin"})
        self.assertTrue(all(0 < item["fileCount"] <= project_store.MAX_FILES for item in templates))

    def test_create_list_get_and_delete_project(self):
        created = project_store.create_project("owner", "personal", "My Project", "python-cli")
        self.assertEqual(created["templateId"], "python-cli")
        self.assertEqual(created["fileCount"], 3)
        self.assertEqual(len(project_store.list_projects("owner", "personal")), 1)
        root = self.temp.name + "/projects"
        self.assertTrue(os.path.isfile(root + "/" + created["projectId"] + "/main.py"))
        self.assertEqual(project_store.get_project(created["projectId"], "owner", "personal")["name"], "My Project")
        self.assertTrue(project_store.delete_project(created["projectId"], "owner", "personal"))
        self.assertEqual(project_store.list_projects("owner", "personal"), [])
        self.assertFalse(os.path.exists(root + "/" + created["projectId"]))

    def test_lists_and_reads_only_curated_project_files(self):
        created = project_store.create_project("owner", "personal", "Read Only", "python-cli")
        files = project_store.list_project_files(created["projectId"], "owner", "personal")
        self.assertEqual({item["path"] for item in files}, {"README.md", "main.py", ".gitignore"})
        main = project_store.read_project_file(created["projectId"], "owner", "personal", "main.py")
        self.assertIn("Hello from your UAA project", main["content"])
        with self.assertRaises(KeyError):
            project_store.read_project_file(created["projectId"], "owner", "personal", "../outside")
        with self.assertRaises(KeyError):
            project_store.read_project_file(created["projectId"], "owner", "personal", "unknown.txt")

    def test_project_file_reads_reject_symlinks(self):
        created = project_store.create_project("owner", "personal", "Symlink Check", "python-cli")
        target = self.temp.name + "/outside.txt"
        with open(target, "w", encoding="utf-8") as handle:
            handle.write("private outside data")
        link = self.temp.name + "/projects/" + created["projectId"] + "/main.py"
        os.unlink(link)
        os.symlink(target, link)
        with self.assertRaises(RuntimeError):
            project_store.list_project_files(created["projectId"], "owner", "personal")
        with self.assertRaises(KeyError):
            project_store.read_project_file(created["projectId"], "owner", "personal", "main.py")

    def test_projects_are_isolated_by_owner_and_workspace(self):
        created = project_store.create_project("owner", "personal", "Private", "web-static")
        with self.assertRaises(KeyError):
            project_store.get_project(created["projectId"], "other", "personal")
        with self.assertRaises(KeyError):
            project_store.get_project(created["projectId"], "owner", "other-workspace")
        self.assertEqual(project_store.list_projects("other", "personal"), [])

    def test_rejects_invalid_names_templates_and_ids(self):
        for name in ("../escape", "bad/name", "", "   "):
            with self.assertRaises(ValueError):
                project_store.create_project("owner", "personal", name, "python-cli")
        with self.assertRaises(ValueError):
            project_store.create_project("owner", "personal", "Safe", "../python")
        with self.assertRaises(KeyError):
            project_store.get_project("../escape", "owner", "personal")

    def test_duplicate_project_name_is_rejected_without_orphan_directory(self):
        project_store.create_project("owner", "personal", "Same", "python-cli")
        with self.assertRaisesRegex(ValueError, "project_name_exists"):
            project_store.create_project("owner", "personal", "Same", "web-static")
        self.assertEqual(len(os.listdir(self.temp.name + "/projects")), 1)


if __name__ == "__main__":
    unittest.main()
