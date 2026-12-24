The TOML loader keeps a module-level mutable copy of the defaults taken at import, so it can drift from the fresh defaults load_config builds on each call.
Call fresh_defaults() per load, or pass load_config's cfg in as the type reference.
