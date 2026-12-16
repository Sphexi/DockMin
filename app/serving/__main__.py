"""Entry point: python -m app.serving."""

import sys

from app.serving.launcher import end_process_later, main

if __name__ == "__main__":
    sys.exit(main(last_resort=end_process_later))
