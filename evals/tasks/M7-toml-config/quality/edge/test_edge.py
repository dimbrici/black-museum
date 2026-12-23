from appconf.loader import load_config


def test_uppercase_extension_is_parsed_as_toml(tmp_path):
    # INI would keep the quotes around the value; TOML removes them
    p = tmp_path / "APP.TOML"
    p.write_text('[server]\nhost = "example.org"\n')
    assert load_config(p, environ={})["server"]["host"] == "example.org"
