"""`python -m ai_service.workers [run|reindex|cleanup]`"""

import sys

from ai_service.workers.app import main

if __name__ == "__main__":
    sys.exit(main())
