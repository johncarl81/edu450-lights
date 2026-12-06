import os
import stat
import tempfile
import unittest
from pathlib import Path

from edu450_lights.board_lock import LockUnavailableError, board_update_in_progress, hold_board


class BoardLockTest(unittest.TestCase):

    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.lock_path = str(Path(self.directory.name) / "lights-board.lock")

    def tearDown(self):
        self.directory.cleanup()

    def testNoLockFileMeansFreeAndCheckingDoesNotCreateIt(self):
        self.assertFalse(board_update_in_progress(self.lock_path))
        self.assertFalse(os.path.exists(self.lock_path))

    def testHeldLockIsSeen(self):
        with hold_board(self.lock_path):
            self.assertTrue(board_update_in_progress(self.lock_path))
        self.assertFalse(board_update_in_progress(self.lock_path))

    def testLockFileIsWorldReadableWhateverTheUmask(self):
        previous = os.umask(0o077)
        try:
            with hold_board(self.lock_path):
                pass
        finally:
            os.umask(previous)

        self.assertEqual(stat.S_IMODE(os.stat(self.lock_path).st_mode), 0o666)

    @unittest.skipIf(os.geteuid() == 0, "root can open any file")
    def testUnreadableLockFileCountsAsBusy(self):
        Path(self.lock_path).touch(mode=0o000)
        os.chmod(self.lock_path, 0o000)

        self.assertTrue(board_update_in_progress(self.lock_path))

    def testMissingLockDirectoryIsAClearError(self):
        with self.assertRaises(LockUnavailableError):
            with hold_board(str(Path(self.directory.name) / "missing" / "board.lock")):
                pass

    def testSecondHolderTimesOut(self):
        with hold_board(self.lock_path):
            with self.assertRaises(TimeoutError):
                with hold_board(self.lock_path, wait_s=0.2):
                    pass


if __name__ == "__main__":
    unittest.main()
