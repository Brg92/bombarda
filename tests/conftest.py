# SPDX-License-Identifier: Apache-2.0
"""Configuration shared by every test.

Git hooks and `git rebase --exec` export GIT_DIR and other GIT_* variables, which override both
`git -C` and the working directory: a `git init` meant for a temporary directory then rewrites
the real repository. All of them are removed from the environment of the test run, so that no
subprocess started by a test can inherit them. This is done on import rather than in a fixture to
cover test collection and fixtures of every scope too. A test that needs one sets it itself.
"""

import os

for _name in [name for name in os.environ if name.startswith("GIT_")]:
    del os.environ[_name]
