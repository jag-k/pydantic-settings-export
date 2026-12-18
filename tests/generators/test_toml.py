"""Tests for TOML generator."""

from pathlib import Path

import pytest
import tomlkit
from pydantic import BaseModel, Field
from pydantic_settings import BaseSettings

from pydantic_settings_export import SettingsInfoModel, TomlGenerator, TomlSettings


@pytest.fixture
def simple_settings() -> type[BaseSettings]:
    """Minimal settings with one field."""

    class Settings(BaseSettings):
        """Test settings."""

        field: str = Field(default="value", description="Field description")

    return Settings


@pytest.fixture
def mixed_settings() -> type[BaseSettings]:
    """Settings with required and optional fields."""

    class Settings(BaseSettings):
        """Mixed settings."""

        required: str = Field(description="Required field")
        optional: str = Field(default="value", description="Optional field")

    return Settings


@pytest.fixture
def nested_settings() -> type[BaseSettings]:
    """Settings with child settings."""

    class Database(BaseSettings):
        """Database config."""

        host: str = Field(default="localhost", description="Database host")
        port: int = Field(description="Required port")

    class Settings(BaseSettings):
        """Main settings."""

        database: Database = Field(default_factory=Database)

    return Settings


@pytest.fixture
def full_settings() -> type[BaseSettings]:
    """Comprehensive settings for integration tests."""

    class Database(BaseSettings):
        """Database configuration."""

        host: str = Field(default="localhost", description="Database host")
        port: int = Field(default=5432, description="Database port")
        username: str = Field(description="Database username")

    class App(BaseSettings):
        """Application settings."""

        debug: bool = Field(default=False, description="Debug mode")
        api_key: str = Field(description="API key")
        database: Database = Field(default_factory=Database)

    return App


def test_toml_generator_with_comment_defaults(simple_settings: type[BaseSettings]) -> None:
    """Test TOML generation with comment_defaults option."""
    generator = TomlGenerator()
    result = generator.generate(SettingsInfoModel.from_settings_model(simple_settings))

    expected = """\
# Settings
# Test settings.

# field: string
# Field description
# Default: "value"
# field = "value"
"""
    assert result == expected


def test_toml_generator_without_comment_defaults(simple_settings: type[BaseSettings]) -> None:
    """Test TOML generation without commenting defaults."""
    generator = TomlGenerator(generator_config=TomlSettings(comment_defaults=False))
    result = generator.generate(SettingsInfoModel.from_settings_model(simple_settings))

    expected = """\
# Settings
# Test settings.

# field: string
# Field description
# Default: "value"
field = "value"
"""
    assert result == expected


def test_toml_generator_with_none_and_comment_defaults_false() -> None:
    """Test that None values are always commented, even with comment_defaults=False."""

    class Settings(BaseSettings):
        nullable: str | None = None
        regular: str = "value"

    generator = TomlGenerator(generator_config=TomlSettings(comment_defaults=False))
    result = generator.generate(SettingsInfoModel.from_settings_model(Settings))

    expected = """\
# Settings

# nullable: string | null
# Default: null
# nullable =

# regular: string
# Default: "value"
regular = "value"
"""
    assert result == expected


class DictDefaultsSettings(BaseSettings):
    empty: dict[str, str] = {}
    mapping: dict[str, int] = {"a": 1}
    tables: list[dict[str, int]] = [{"a": 1}]
    after: str = ""


@pytest.mark.parametrize(
    ("comment_defaults", "prefix"),
    [(False, ""), (True, "# ")],
)
def test_toml_generator_dict_defaults_stay_inline(comment_defaults: bool, prefix: str) -> None:
    """Test dict defaults are inline tables that stay under their comments (#77)."""
    generator = TomlGenerator(generator_config=TomlSettings(comment_defaults=comment_defaults, show_default=False))
    result = generator.generate(SettingsInfoModel.from_settings_model(DictDefaultsSettings))

    expected = f"""\
# DictDefaultsSettings

# empty: object
{prefix}empty = {{}}

# mapping: object
{prefix}mapping = {{a = 1}}

# tables: array
{prefix}tables = [{{a = 1}}]

# after: string
{prefix}after = ""
"""
    assert result == expected
    if not comment_defaults:
        assert tomlkit.loads(result) == DictDefaultsSettings().model_dump()


def test_toml_generator_dict_defaults_with_dotted_keys() -> None:
    """Test dict defaults of child settings stay inline with dotted keys."""

    class Child(BaseModel):
        mapping: dict[str, int] = {"a": 1}
        after: str = ""

    class Settings(BaseSettings):
        child: Child = Child()

    generator = TomlGenerator(
        generator_config=TomlSettings(comment_defaults=False, section_depth=0, show_default=False, show_types=False)
    )
    result = generator.generate(SettingsInfoModel.from_settings_model(Settings))

    assert tomlkit.loads(result) == Settings().model_dump()
    assert 'child.mapping = {a = 1}\n\nchild.after = ""\n' in result


def test_toml_generator_with_long_descriptions() -> None:
    """Test that long descriptions are wrapped at 80 columns."""

    class Settings(BaseSettings):
        field: str = Field(
            default="value",
            description=(
                "This is a very long field description that should be wrapped "
                "automatically when it exceeds the 80 column limit"
            ),
        )

    generator = TomlGenerator()
    result = generator.generate(SettingsInfoModel.from_settings_model(Settings))

    expected = """\
# Settings

# field: string
# This is a very long field description that should be wrapped automatically when
# it exceeds the 80 column limit
# Default: "value"
# field = "value"
"""
    assert result == expected


def test_toml_generator_with_description_transformer() -> None:
    """Test description formatter override via subclassing."""

    class UpperCaseTomlGenerator(TomlGenerator):
        name = "toml-uppercase"

        def _format_description_comment(self, description: str) -> str:
            return description.upper()

    class Settings(BaseSettings):
        field: str = Field(default="value", description="lowercase text")

    generator = UpperCaseTomlGenerator()
    result = generator.generate(SettingsInfoModel.from_settings_model(Settings))

    expected = """\
# Settings

# field: string
# LOWERCASE TEXT
# Default: "value"
# field = "value"
"""
    assert result == expected


def test_toml_generator_without_formatters(simple_settings: type[BaseSettings]) -> None:
    """Test TOML generation with all comment sections disabled."""
    generator = TomlGenerator(
        generator_config=TomlSettings(
            show_header=False,
            show_types=False,
            show_description=False,
            show_default=False,
        )
    )
    result = generator.generate(SettingsInfoModel.from_settings_model(simple_settings))

    expected = """\
# field = "value"
"""
    assert result == expected


def test_toml_generator_mode_only_optional(mixed_settings: type[BaseSettings]) -> None:
    """Test only-optional mode filters out required fields."""
    generator = TomlGenerator(generator_config=TomlSettings(mode="only-optional"))
    result = generator.generate(SettingsInfoModel.from_settings_model(mixed_settings))

    expected = """\
# Settings
# Mixed settings.

# optional: string
# Optional field
# Default: "value"
# optional = "value"
"""
    assert result == expected


def test_toml_generator_mode_only_required(mixed_settings: type[BaseSettings]) -> None:
    """Test only-required mode filters out optional fields."""
    generator = TomlGenerator(generator_config=TomlSettings(mode="only-required"))
    result = generator.generate(SettingsInfoModel.from_settings_model(mixed_settings))

    expected = """\
# Settings
# Mixed settings.

# required: string (REQUIRED)
# Required field
# required =
"""
    assert result == expected


def test_toml_generator_mode_filter_in_nested_sections(nested_settings: type[BaseSettings]) -> None:
    """Test mode filtering works in nested settings with sections."""
    generator = TomlGenerator(generator_config=TomlSettings(mode="only-required"))
    result = generator.generate(SettingsInfoModel.from_settings_model(nested_settings))

    expected = """\
# Settings
# Main settings.

# Database
# Database config.

[database]
# port: integer (REQUIRED)
# Required port
# port =
"""
    assert result == expected


def test_toml_generator_with_dotted_keys(nested_settings: type[BaseSettings]) -> None:
    """Test section_depth=0 generates dotted keys instead of sections."""
    generator = TomlGenerator(generator_config=TomlSettings(section_depth=0))
    result = generator.generate(SettingsInfoModel.from_settings_model(nested_settings))

    expected = """\
# Settings
# Main settings.

# Database
# Database config.

# database.host: string
# Database host
# Default: "localhost"
# database.host = "localhost"

# database.port: integer (REQUIRED)
# Required port
# database.port =
"""
    assert result == expected


def test_toml_generator_with_examples() -> None:
    """Test examples formatter."""

    class Settings(BaseSettings):
        field: str = Field(default="default", examples=["ex1", "ex2"])

    generator = TomlGenerator()
    result = generator.generate(SettingsInfoModel.from_settings_model(Settings))

    expected = """\
# Settings

# field: string
# Default: "default"
# Examples: "ex1", "ex2"
# field = "default"
"""
    assert result == expected


def test_toml_generator_with_alias() -> None:
    """Test field alias is used as TOML key."""

    class Settings(BaseSettings):
        internal_name: str = Field(default="value", alias="external_name")

    generator = TomlGenerator()
    result = generator.generate(SettingsInfoModel.from_settings_model(Settings))

    expected = """\
# Settings

# internal_name: string
# Default: "value"
# external_name = "value"
"""
    assert result == expected


def test_toml_generator_with_deprecated() -> None:
    """Test deprecated field is marked."""

    class Settings(BaseSettings):
        field: str = Field(default="value", deprecated=True)

    generator = TomlGenerator()
    result = generator.generate(SettingsInfoModel.from_settings_model(Settings))

    expected = """\
# Settings

# field: string (DEPRECATED)
# Default: "value"
# field = "value"
"""
    assert result == expected


def test_toml_generator_with_types() -> None:
    """Test various Python types."""

    class Settings(BaseSettings):
        flag: bool = True
        count: int = 42
        items: list[str] = ["a", "b"]

    generator = TomlGenerator(generator_config=TomlSettings(comment_defaults=False))
    result = generator.generate(SettingsInfoModel.from_settings_model(Settings))

    expected = """\
# Settings

# flag: boolean
# Default: true
flag = true

# count: integer
# Default: 42
count = 42

# items: array
# Default: ["a","b"]
items = ["a", "b"]
"""
    assert result == expected


def test_toml_generator_with_path() -> None:
    """Test Path type serialization."""

    class Settings(BaseSettings):
        path: Path = Path("/tmp/file.txt")  # noqa: S108

    generator = TomlGenerator(generator_config=TomlSettings(comment_defaults=False))
    result = generator.generate(SettingsInfoModel.from_settings_model(Settings))

    expected = """\
# Settings

# path: Path
# Default: "/tmp/file.txt"
path = "/tmp/file.txt"
"""
    assert result == expected


def test_toml_generator_with_nested_union_types(full_settings: type[BaseSettings]) -> None:
    """Test nested settings with Union types are recognized as child settings."""
    generator = TomlGenerator()
    result = generator.generate(SettingsInfoModel.from_settings_model(full_settings))

    expected = """\
# App
# Application settings.

# debug: boolean
# Debug mode
# Default: false
# debug = false

# api_key: string (REQUIRED)
# API key
# api_key =

# Database
# Database configuration.

[database]
# host: string
# Database host
# Default: "localhost"
# host = "localhost"

# port: integer
# Database port
# Default: 5432
# port = 5432

# username: string (REQUIRED)
# Database username
# username =
"""
    assert result == expected


def test_toml_generator_dotted_keys_without_comment_defaults(nested_settings: type[BaseSettings]) -> None:
    """Test dotted keys with comment_defaults=False to cover uncommented field path."""
    generator = TomlGenerator(generator_config=TomlSettings(section_depth=0, comment_defaults=False))
    result = generator.generate(SettingsInfoModel.from_settings_model(nested_settings))

    expected = """\
# Settings
# Main settings.

# Database
# Database config.

# database.host: string
# Database host
# Default: "localhost"
database.host = "localhost"

# database.port: integer (REQUIRED)
# Required port
# database.port =
"""
    assert result == expected


def test_toml_generator_dotted_keys_with_mode_filter(nested_settings: type[BaseSettings]) -> None:
    """Test dotted keys with mode filtering to cover continue path in _add_child_as_dotted_keys."""
    generator = TomlGenerator(generator_config=TomlSettings(section_depth=0, mode="only-required"))
    result = generator.generate(SettingsInfoModel.from_settings_model(nested_settings))

    expected = """\
# Settings
# Main settings.

# Database
# Database config.

# database.port: integer (REQUIRED)
# Required port
# database.port =
"""
    assert result == expected


def test_toml_generator_with_section_depth() -> None:
    """Test section_depth limits nesting level for sections."""

    class SMTP(BaseSettings):
        host: str = "localhost"

    class Core(BaseSettings):
        name: str = "app"
        smtp: SMTP = Field(default_factory=SMTP)

    class App(BaseSettings):
        core: Core = Field(default_factory=Core)

    settings_info = SettingsInfoModel.from_settings_model(App)

    generator = TomlGenerator(generator_config=TomlSettings(section_depth=1, comment_defaults=False))
    result = generator.generate(settings_info)

    expected = """\
# App

# Core

[core]
# name: string
# Default: "app"
name = "app"

# SMTP

# smtp.host: string
# Default: "localhost"
smtp.host = "localhost"
"""
    assert result == expected

    generator = TomlGenerator(generator_config=TomlSettings(section_depth=2, comment_defaults=False))
    result = generator.generate(settings_info)

    expected = """\
# App

# Core

[core]
# name: string
# Default: "app"
name = "app"

# SMTP

[core.smtp]
# host: string
# Default: "localhost"
host = "localhost"
"""
    assert result == expected


def test_toml_generator_with_deeply_nested_child_settings() -> None:
    """Test deeply nested child settings create proper section hierarchy."""

    class SMTP(BaseSettings):
        host: str = "localhost"

    class Core(BaseSettings):
        name: str = "app"
        smtp: SMTP = Field(default_factory=SMTP)

    class App(BaseSettings):
        core: Core = Field(default_factory=Core)

    generator = TomlGenerator(generator_config=TomlSettings(comment_defaults=False))
    result = generator.generate(SettingsInfoModel.from_settings_model(App))

    expected = """\
# App

# Core

[core]
# name: string
# Default: "app"
name = "app"

# SMTP

[core.smtp]
# host: string
# Default: "localhost"
host = "localhost"
"""
    assert result == expected


def test_toml_generator_creates_intermediate_tables() -> None:
    """Test that intermediate tables are created when skipping nesting levels."""

    class Level4(BaseSettings):
        value: str = "deep"

    class Level3(BaseSettings):
        level4: Level4 = Field(default_factory=Level4)

    class Level2(BaseSettings):
        level3: Level3 = Field(default_factory=Level3)

    class Level1(BaseSettings):
        name: str = "root"
        level2: Level2 = Field(default_factory=Level2)

    class Root(BaseSettings):
        level1: Level1 = Field(default_factory=Level1)

    generator = TomlGenerator(generator_config=TomlSettings(comment_defaults=False))
    result = generator.generate(SettingsInfoModel.from_settings_model(Root))

    expected = """\
# Root

# Level1

[level1]
# name: string
# Default: "root"
name = "root"

# Level2

[level1.level2]
# Level3

[level1.level2.level3]
# Level4

[level1.level2.level3.level4]
# value: string
# Default: "deep"
value = "deep"
"""
    assert result == expected


def test_toml_generator_with_prefix(simple_settings: type[BaseSettings]) -> None:
    """Test TOML generation with prefix option."""
    generator = TomlGenerator(generator_config=TomlSettings(prefix="tool.myapp"))
    result = generator.generate(SettingsInfoModel.from_settings_model(simple_settings))

    expected = """\
# Settings
# Test settings.

[tool.myapp]
# field: string
# Field description
# Default: "value"
# field = "value"
"""
    assert result == expected


def test_toml_instance_always_uses_defaults() -> None:
    """Instance values must NOT appear in the generated TOML — only defaults.

    The TOML generator produces a config template; runtime instance values
    (e.g. populated from a loaded .env file) must not leak into the output.
    """

    class Settings(BaseSettings):
        host: str = Field(default="localhost", description="The host")
        port: int = Field(default=8080, description="The port")
        debug: bool = Field(default=False, description="Debug mode")

    instance = Settings(host="production.example.com", port=443, debug=True)
    info = SettingsInfoModel.from_settings_model(instance)

    generator = TomlGenerator(generator_config=TomlSettings(comment_defaults=False))
    result = generator.generate(info)

    expected = """\
# Settings

# host: string
# The host
# Default: "localhost"
host = "localhost"

# port: integer
# The port
# Default: 8080
port = 8080

# debug: boolean
# Debug mode
# Default: false
debug = false
"""
    assert result == expected


def test_toml_instance_shows_default_commented() -> None:
    """Instance with comment_defaults=True (default) should comment the default."""

    class Settings(BaseSettings):
        host: str = Field(default="localhost", description="The host")

    instance = Settings(host="production.example.com")
    info = SettingsInfoModel.from_settings_model(instance)

    generator = TomlGenerator()
    result = generator.generate(info)

    expected = """\
# Settings

# host: string
# The host
# Default: "localhost"
# host = "localhost"
"""
    assert result == expected


def test_toml_instance_same_as_default_behaves_like_class() -> None:
    """When value equals default, should behave like class."""

    class Settings(BaseSettings):
        host: str = Field(default="localhost", description="The host")

    instance = Settings()
    info_instance = SettingsInfoModel.from_settings_model(instance)
    info_class = SettingsInfoModel.from_settings_model(Settings)

    generator = TomlGenerator()
    result_instance = generator.generate(info_instance)
    result_class = generator.generate(info_class)

    expected = """\
# Settings

# host: string
# The host
# Default: "localhost"
# host = "localhost"
"""
    assert result_instance == expected
    assert result_class == expected


def test_toml_nested_instance_uses_defaults() -> None:
    """Nested instances should also use defaults, not instance values."""

    class Database(BaseSettings):
        host: str = Field(default="localhost", description="DB host")
        port: int = Field(default=5432, description="DB port")

    class AppSettings(BaseSettings):
        debug: bool = Field(default=False, description="Debug mode")
        database: Database = Field(default_factory=Database)

    db = Database(host="prod-db.example.com", port=5433)
    instance = AppSettings(debug=True, database=db)
    info = SettingsInfoModel.from_settings_model(instance)

    generator = TomlGenerator(generator_config=TomlSettings(comment_defaults=False))
    result = generator.generate(info)

    expected = """\
# AppSettings

# debug: boolean
# Debug mode
# Default: false
debug = false

# Database

[database]
# host: string
# DB host
# Default: "localhost"
host = "localhost"

# port: integer
# DB port
# Default: 5432
port = 5432
"""
    assert result == expected
