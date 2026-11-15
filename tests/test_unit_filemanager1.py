"""Unit tests: what a `org.freedesktop.FileManager1` request turns into.

The service decides two things and nothing else — which directory a URI means, and whether the caller's
startup id travels on — so that is what this file pins. The D-Bus plumbing around it is exercised for real
against a private session bus in `tests/test_integration_filemanager1.py`; a fake object here would only
prove that a fake works.

Note that this module imports the service as a plain module: the bus libraries are imported inside
`serve()`, so nothing here needs `dbus-python` or PyGObject (the machine's `python3` has neither).
"""
import importlib.util
import pathlib
import sys
import tempfile
import unittest
from unittest import mock

REPO = pathlib.Path(__file__).resolve().parent.parent
FILES = REPO / "bin" / "omarchy-yazi-filemanager1"


def load_service():
    spec = importlib.util.spec_from_loader(
        "omarchy_yazi_filemanager1",
        importlib.machinery.SourceFileLoader("omarchy_yazi_filemanager1", str(FILES)))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


service = load_service()


class DirectoryForCase(unittest.TestCase):
    """A URI is a directory, a file's directory, or nothing — never a guess."""

    def setUp(self):
        self.root = pathlib.Path(tempfile.mkdtemp(prefix="omarchy-yazi-fm1-"))
        self.addCleanup(lambda: __import__("shutil").rmtree(self.root, ignore_errors=True))
        self.folder = self.root / "Downloads"
        self.folder.mkdir()
        self.file = self.folder / "notes.txt"
        self.file.write_text("hi\n")
        self.spacey = self.root / "with space"
        self.spacey.mkdir()

    def uri(self, path):
        return f"file://{path}"

    def test_a_directory_is_itself(self):
        self.assertEqual(service.directory_for(self.uri(self.folder)), str(self.folder))

    def test_a_file_means_the_directory_holding_it(self):
        # What "show in folder" means for a file, and the case every browser's download list sends.
        self.assertEqual(service.directory_for(self.uri(self.file)), str(self.folder))

    def test_a_percent_encoded_path_is_decoded(self):
        # Callers send URIs, not paths: a folder with a space (or any of a dozen other characters) arrives
        # percent-encoded, and opening the literal "%20" name would open nothing.
        self.assertEqual(service.directory_for(f"file://{self.spacey}".replace(" ", "%20")),
                         str(self.spacey))

    def test_a_path_that_does_not_exist_is_nothing(self):
        self.assertIsNone(service.directory_for(self.uri(self.root / "gone")))

    def test_a_remote_scheme_is_nothing(self):
        # A remote URI has no local directory to show, and inventing one (the home directory) would open a
        # window that has nothing to do with the request.
        for uri in ("https://example.com/x", "smb://server/share", "trash:///x", "recent:///x"):
            with self.subTest(uri=uri):
                self.assertIsNone(service.directory_for(uri))

    def test_a_uri_with_no_scheme_is_nothing(self):
        self.assertIsNone(service.directory_for("/plain/path"))


class DirectoriesCase(unittest.TestCase):
    """Which directories get a window, in which order, with how much repetition."""

    def setUp(self):
        self.root = pathlib.Path(tempfile.mkdtemp(prefix="omarchy-yazi-fm1-"))
        self.addCleanup(lambda: __import__("shutil").rmtree(self.root, ignore_errors=True))
        self.first = self.root / "first"
        self.second = self.root / "second"
        for folder in (self.first, self.second):
            folder.mkdir()
        self.file = self.first / "a.txt"
        self.file.write_text("a\n")

    def test_the_order_asked_for_is_the_order_opened(self):
        self.assertEqual(service.directories([f"file://{self.second}", f"file://{self.first}"]),
                         [str(self.second), str(self.first)])

    def test_the_same_directory_twice_is_one_window(self):
        # A multi-selection in one folder is one "show in folder", not one per file.
        self.assertEqual(service.directories([f"file://{self.file}", f"file://{self.first}"]),
                         [str(self.first)])

    def test_uri_that_cannot_be_read_are_dropped_not_replaced(self):
        self.assertEqual(service.directories([f"file://{self.root / 'gone'}", f"file://{self.first}",
                                              "https://example.com/x"]),
                         [str(self.first)])

    def test_nothing_readable_means_no_directories(self):
        self.assertEqual(service.directories(["https://example.com/x"]), [])


class HandleCase(unittest.TestCase):
    """`handle`: the launcher is asked with the right argument, and the startup id travels with it."""

    def setUp(self):
        self.root = pathlib.Path(tempfile.mkdtemp(prefix="omarchy-yazi-fm1-"))
        self.addCleanup(lambda: __import__("shutil").rmtree(self.root, ignore_errors=True))
        self.folder = self.root / "Downloads"
        self.folder.mkdir()
        self.calls = []

    def spawn(self, argv, **kwargs):
        self.calls.append((argv, kwargs))

        class Fake:
            pass

        return Fake()

    def test_the_launcher_is_asked_for_the_directory(self):
        opened = service.handle("ShowItems", [f"file://{self.folder}"], spawn=self.spawn)
        self.assertEqual(opened, 1)
        argv, kwargs = self.calls[0]
        self.assertEqual(argv, [service.LAUNCHER, str(self.folder)])
        self.assertTrue(kwargs["start_new_session"],
                        "the service must not become the terminal's parent, and has to outlive it")

    def test_every_directory_gets_its_own_window(self):
        second = self.root / "Documents"
        second.mkdir()
        self.assertEqual(service.handle("ShowFolders", [f"file://{self.folder}", f"file://{second}"],
                                        spawn=self.spawn), 2)
        self.assertEqual([call[0][1] for call in self.calls], [str(self.folder), str(second)])

    def test_the_startup_id_is_passed_on_so_the_window_is_attributed(self):
        service.handle("ShowItems", [f"file://{self.folder}"], startup_id="_TIME123", spawn=self.spawn)
        self.assertEqual(self.calls[0][1]["env"]["DESKTOP_STARTUP_ID"], "_TIME123")

    def test_no_startup_id_means_no_environment_change(self):
        # An empty id must not become an empty DESKTOP_STARTUP_ID, which some toolkits treat as a real one.
        with mock.patch.dict("os.environ", {"SENTINEL": "kept"}, clear=False):
            service.handle("ShowItems", [f"file://{self.folder}"], spawn=self.spawn)
        self.assertNotIn("DESKTOP_STARTUP_ID", self.calls[0][1]["env"])
        self.assertEqual(self.calls[0][1]["env"]["SENTINEL"], "kept",
                         "the caller's environment is inherited, not replaced")

    def test_nothing_readable_opens_nothing_and_returns_zero(self):
        errors = __import__("io").StringIO()
        with __import__("contextlib").redirect_stderr(errors):
            self.assertEqual(service.handle("ShowItems", ["https://example.com/x"], spawn=self.spawn), 0)
        self.assertEqual(self.calls, [])
        self.assertIn("nothing to show", errors.getvalue())

    def test_something_readable_does_not_report_nothing_to_show(self):
        # The other side of that message: it has to be tied to "nothing was opened", not to the presence of
        # a URI the service could not read.
        errors = __import__("io").StringIO()
        with __import__("contextlib").redirect_stderr(errors):
            service.handle("ShowItems",
                           [f"file://{self.folder}", "https://example.com/x"], spawn=self.spawn)
        self.assertNotIn("nothing to show", errors.getvalue())
        self.assertIn("not a local path, ignored", errors.getvalue())

    def test_a_launcher_that_cannot_start_is_reported_not_raised(self):
        # A service that crashes on one bad request stops answering for the rest of the session.
        def explode(argv, **kwargs):
            raise OSError("no such launcher")

        self.assertEqual(service.handle("ShowItems", [f"file://{self.folder}"], spawn=explode), 1)

    def test_the_three_interface_methods_are_the_ones_applications_call(self):
        # Pinned names: an application asks for `ShowItems` by string, and a typo here is a method that
        # simply never runs. The signatures are asserted against a real bus in the integration test.
        for method in ("ShowItems", "ShowFolders", "ShowItemProperties"):
            with self.subTest(method=method):
                self.assertEqual(service.handle(method, [f"file://{self.folder}"], spawn=self.spawn), 1)


class IdentityCase(unittest.TestCase):
    def test_the_bus_name_and_object_path_are_the_standard_ones(self):
        self.assertEqual(service.BUS_NAME, "org.freedesktop.FileManager1")
        self.assertEqual(service.OBJECT_PATH, "/org/freedesktop/FileManager1")

    def test_the_launcher_is_the_one_the_keybinding_uses(self):
        self.assertEqual(service.LAUNCHER, "omarchy-launch-yazi")

    def test_the_exit_codes_are_the_documented_contract(self):
        # Pinned literally, like the CLI's: the installer reads the environment code to decide whether to
        # tell the user about the missing libraries.
        self.assertEqual((service.EXIT_OK, service.EXIT_USAGE, service.EXIT_ENVIRONMENT), (0, 2, 3))

    def test_the_idle_timeout_is_the_documented_number(self):
        # Pinned literally: five minutes is the point at which a file-manager service that nobody asked
        # anything of stops being useful and starts being a resident process.
        self.assertEqual(service.IDLE_TIMEOUT_S, 300)

    def test_the_interpreters_modules_are_imported_lazily(self):
        # The whole file is testable under an interpreter without dbus-python/PyGObject, which is what makes
        # `handle` reachable from these tests at all. Importing them at module scope would remove that.
        source = FILES.read_text()
        head = source.split("def directory_for", 1)[0]
        self.assertNotIn("import dbus", head)
        self.assertIn("import dbus", source.split("def serve", 1)[1])


class IdleTimerCase(unittest.TestCase):
    """When the service is meant to stop on its own, and when systemd owns its lifetime instead."""

    def test_a_positive_timeout_is_used_as_given(self):
        self.assertEqual(service.idle_timer_seconds(300), 300)

    def test_zero_means_do_not_stop(self):
        # What the systemd unit asks for: on a dbus-broker desktop a service that exits leaves an activation
        # target the bus cannot start, so "show in folder" would hang until something restarted it.
        self.assertIsNone(service.idle_timer_seconds(0))

    def test_a_negative_timeout_is_treated_as_no_timeout_rather_than_a_crash(self):
        self.assertIsNone(service.idle_timer_seconds(-1))


class ServeWithoutLibrariesCase(unittest.TestCase):
    """A service that cannot import its libraries must say what is missing, not fail silently."""

    def test_the_missing_libraries_are_named_and_the_exit_code_says_environment(self):
        real_import = __import__

        def refuse(name, *args, **kwargs):
            if name in ("dbus", "gi"):
                raise ImportError(f"no module named {name}")
            return real_import(name, *args, **kwargs)

        errors = __import__("io").StringIO()
        with mock.patch("builtins.__import__", refuse), \
                __import__("contextlib").redirect_stderr(errors):
            code = service.serve(idle_timeout=1)
        self.assertEqual(code, service.EXIT_ENVIRONMENT)
        self.assertIn("dbus-python", errors.getvalue())
        self.assertIn("python-gobject", errors.getvalue())


class MainCase(unittest.TestCase):
    def test_once_opens_what_it_is_given_and_stops(self):
        with tempfile.TemporaryDirectory(prefix="omarchy-yazi-fm1-") as folder:
            calls = []
            with mock.patch.object(service, "launch",
                                   lambda directory, startup_id="", spawn=None: calls.append(directory)):
                self.assertEqual(service.main(["--once", f"file://{folder}"]), service.EXIT_OK)
            self.assertEqual(calls, [folder])

    def test_usage_is_rejected_rather_than_guessed(self):
        with self.assertRaises(SystemExit) as raised:
            service.main(["--not-an-option"])
        self.assertEqual(raised.exception.code, service.EXIT_USAGE)


if __name__ == "__main__":
    unittest.main()
