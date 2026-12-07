"""Allow running GeckoGuard via `python3 -m geckoguard`."""

from .cli import main

if __name__ == "__main__":
    raise SystemExit(main())
