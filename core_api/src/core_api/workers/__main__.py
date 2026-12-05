"""uv run python -m core_api.workers [run | create-admin | seed | confirm-webhook |
set-setting KEY VALUE | backup]"""

import sys

from core_api.workers.app import main

sys.exit(main())
