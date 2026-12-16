"""devgraft: senior engineering rules for every AI coding agent. Standard library only."""
__version__ = "6.0.0"
__all__ = ["__version__", "main"]


def main(argv=None):
    """Console-script entry point. Imported lazily so `import devgraft` stays cheap."""
    from devgraft.cli import main as _main
    return _main(argv)
