"""Keeps every test off a real job-hunt home folder.

job_hunt.card and job_hunt.daily read the home when they are imported, which happens before any fixture runs, so this
points JOB_HUNT_HOME at a folder that cannot carry the marker file before the first test module loads.
"""

import os
import tempfile
from pathlib import Path

os.environ["JOB_HUNT_HOME"] = str(Path(tempfile.gettempdir()) / "job-hunt-tests-no-such-home")
