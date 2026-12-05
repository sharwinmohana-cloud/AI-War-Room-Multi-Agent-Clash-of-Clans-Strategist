import os
import tempfile

# keep tests away from the real memory database
os.environ["WR_DB"] = os.path.join(tempfile.mkdtemp(), "test_memory.db")
