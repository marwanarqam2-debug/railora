"""Allow ``python -m railora`` as an alias for the console script."""

from railora.cli import main

if __name__ == "__main__":
    raise SystemExit(main())
