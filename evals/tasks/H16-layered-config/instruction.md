# Add profiles to the config loader

We deploy the same app to several environments and currently keep near-identical copies of the config files. Add **profiles with inheritance** to `layercfg`.

A config file may have a reserved top-level key `profiles`:

```json
{
  "db": {"host": "localhost"},
  "profiles": {
    "server": {"db": {"host": "db.internal"}, "plugins+": ["metrics"]},
    "prod":   {"extends": "server", "debug": false}
  }
}
```

A profile body is written like the top level of a file, plus an optional `extends`: a profile name or a list of names.

## Choosing a profile

- `Loader(..., profile="prod")`.
- When the argument is left at its default `None`, the variable `<prefix>PROFILE` (normally `APP_PROFILE`) from the loader's environment chooses. That variable only selects the profile; it is not a setting.
- `profile=""` means "no profile" even if the variable is set. A variable set to the empty string also means no profile.
- `python -m layercfg.cli show` accepts `--profile NAME`, with the same meaning as the constructor argument.

## Precedence

Lowest first: schema defaults, the files' top-level values (in file order), then the **profile layers**, then environment variables, then overrides. So a profile beats every file's top-level values, also those of later files.

Profile layers are ordinary layers: everything in the README's merge rules applies to them, and a `+` key or a `null` in a profile acts on everything below it, exactly as it would in a file.

## Inheritance

- A profile's parents are applied before the profile itself. With a list, parents are resolved left to right (each one's own parents first), so later ones win.
- A profile reached through more than one path is applied only once, the first time it is reached.
- The same profile name may appear in several files. Its bodies are applied one after another in file order, each as its own layer. Its parents are those given by the last file that gives it an `extends` (`[]` removes them).

## Sources and errors

- `Config.source(key)` for a value set by a profile is `"profile:<name>:<path of the file>"`.
- Add `ProfileError`, a subclass of `ConfigError`, exported from `layercfg`. It is raised when the selected profile, or a profile it extends, is not defined in any file, and when `extends` forms a cycle. The message contains the profile name(s) involved.
- A `profiles` value that is not an object, a profile body that is not an object, or an `extends` that is not a string or a list of strings is a malformed file (`ParseError`), whether or not that profile is selected.
- Problems inside profiles that are not used (unknown keys, wrong types, undefined parents) are not reported.

Everything the package documents today must keep holding, including for values that come from profiles; code that does not use profiles must behave exactly as before. Standard library only.

Also add pytest tests for your change under `agent_tests/`, using only the public interface described above.
