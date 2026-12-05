"""Command-line entry point. `make run` calls this.

For now it only proves the package is installed and runnable.
It will grow into: load data -> fit -> value bonds -> write results.
"""

from illiquid import __version__


def main() -> None:
    print(f"illiquid v{__version__}: skeleton is working.")


if __name__ == "__main__":
    main()
