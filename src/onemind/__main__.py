import os
import sys

if sys.argv[1:2] == ["--home"] and sys.argv[3:4] == ["hook"]:  # a message is waiting: only what it needs
    os.environ["ONEMIND_HOME"] = sys.argv[2]
    from .hooks import main
    main(sys.argv[4])
else:
    from .cli import entry
    entry()
