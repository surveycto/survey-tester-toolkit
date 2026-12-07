"""One TOML reader for every supported Python. Setup needs it before the runtime is installed."""
try:
    import tomllib
except ModuleNotFoundError:  # Python 3.9 and 3.10: the bundled reader (tomli 2.5.0, MIT)
    import tomli as tomllib
