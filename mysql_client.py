# Compatibility wrapper.
# New code should import from core.mysql_client, but this file keeps older commands from failing.
from core.mysql_client import *  # noqa: F401,F403
