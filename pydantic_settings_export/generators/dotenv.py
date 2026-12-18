import sys
import warnings
from pathlib import Path
from typing import Literal

from pydantic import ConfigDict, Field, model_validator

from pydantic_settings_export.models import FieldInfoModel, SettingsInfoModel, value_repr

from .abstract import AbstractEnvGenerator, BaseEnvGeneratorSettings

if sys.version_info < (3, 11):
    from typing_extensions import Self
else:
    from typing import Self

__all__ = ("DotEnvGenerator",)

# Defines the mode for .env file generation.
# Options:
#     - "all": Include both optional and required variables
#     - "only-optional": Include only optional variables
#     - "only-required": Include only required variables
DotEnvMode = Literal["all", "only-optional", "only-required"]

# Map from DotEnvMode to (is_optional, is_required)
DOTENV_MODE_MAP: dict[DotEnvMode, tuple[bool, bool]] = {
    "all": (True, True),  # Include both (optional and required)
    "only-optional": (True, False),  # Only include optional fields
    "only-required": (False, True),  # Only include required fields
}
DOTENV_MODE_MAP_DEFAULT = DOTENV_MODE_MAP["all"]

# Where to put the examples of a field.
# Options:
#     - "inline": A trailing comment on the field line (`FIELD=value  # "ex1"`).
#       Required fields have no value, so their examples go above instead:
#       python-dotenv would read `FIELD=  # "ex1"` as the value `# "ex1"`.
#     - "above": A separate comment line above the field.
#     - "below": A separate comment line below the field.
DotEnvExamplesPosition = Literal["inline", "above", "below"]


class DotEnvSettings(BaseEnvGeneratorSettings):
    """Settings for the .env file."""

    model_config = ConfigDict(title="Generator: dotenv File Settings")

    name: Path | None = Field(
        None,
        description="The name of the .env file.",
        examples=[
            ".env.example",
            ".env.sample",
        ],
        deprecated=True,
    )

    paths: list[Path] = Field(
        default_factory=list,
        description="The paths to the resulting files.",
        examples=[
            Path(".env.example"),
            Path(".env.sample"),
        ],
    )

    split_by_group: bool = Field(True, description="Whether to split the environment variables by group (headers).")
    add_examples: bool = Field(True, description="Whether to add examples to the environment variables.")
    examples_position: DotEnvExamplesPosition = Field(
        "inline",
        description=(
            "Where to put the examples: a trailing comment on the field line (`inline`), "
            "or a separate comment line `above` or `below` the field. "
            "With `inline`, examples of required fields go above, "
            "because `FIELD=  # ...` would be read as the value."
        ),
    )
    mode: DotEnvMode = Field(
        "all",
        description="The mode to export for the environment variables. For more information, see the README.",
    )

    @model_validator(mode="after")
    def validate_paths(self) -> Self:
        """Validate the paths."""
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", DeprecationWarning)
            _name = self.name

        if _name:
            warnings.warn(
                "The `name` attribute is deprecated and will be removed in a future version. "
                "Please migrate to using `paths: list[Path]` instead. "
                "Example: paths=[Path('.env.example')] or `paths=['.env.example']` (for `pyproject.toml`).",
                DeprecationWarning,
                stacklevel=2,
            )
            self.paths = [_name]
        return self


class DotEnvGenerator(AbstractEnvGenerator[DotEnvSettings]):
    """The .env example generator."""

    name = "dotenv"
    config = DotEnvSettings

    def _add_examples(self, field_string: str, field: FieldInfoModel) -> str:
        """Add the examples of a field as a comment, placed by ``examples_position``.

        :param field_string: The field line, e.g. ``FIELD=`` or ``# FIELD="default"``.
        :param field: The field info model.
        :return: The field line with the examples comment.
        """
        examples = ", ".join(value_repr(e) for e in field.examples)
        position = self.generator_config.examples_position
        if position == "inline" and field.is_required:
            position = "above"

        if position == "above":
            return f"# e.g. {examples}\n{field_string}"
        if position == "below":
            return f"{field_string}\n# e.g. {examples}"
        return f"{field_string}  # {examples}"

    def _process_field(
        self,
        settings_info: SettingsInfoModel,
        field: FieldInfoModel,
        is_optional: bool,
        is_required: bool,
    ) -> str | None:
        """Process a field and return the string to add to the .env file.

        :param settings_info: The settings info model.
        :param field: The field info model.
        :param is_optional: Whether to include optional fields
        :param is_required: Whether to include required fields
        :return: The string to add to the .env file or None if the field should be skipped.
        """
        # Apply case normalization: to_upper_case is ignored when case_sensitive=True
        raw = field.env_names[0] if field.env_names else f"{settings_info.env_prefix}{field.name}"
        field_name = self.apply_env_case(
            raw,
            to_upper_case=self.generator_config.to_upper_case,
            case_sensitive=settings_info.case_sensitive,
        )

        # Skip required fields if we're only including optional ones
        if field.is_required and not is_required:
            return None

        # Skip optional fields if we're only including required ones
        if not field.is_required and not is_optional:
            return None

        # Format optional fields with a comment prefix
        field_string = f"{field_name}="
        if not field.is_required and is_optional:
            field_string = f"# {field_name}={value_repr(field.default)}"

        # Add examples as comments if available and enabled
        if field.has_examples() and self.generator_config.add_examples:
            field_string = self._add_examples(field_string, field)
        return field_string

    def generate_single(self, settings_info: SettingsInfoModel, level: int = 1) -> str:
        """Generate a .env example for a pydantic settings class.

        Creates a formatted .env file with:
        - Optional/required variables clearly marked
        - Grouped settings with headers
        - Example values as comments
        - Proper environment variable naming

        :param settings_info: The settings class to generate examples for.
        :param level: The level of nesting for proper formatting.
        :return: Formatted .env content with variables and documentation.
        """
        result = ""
        is_optional, is_required = DOTENV_MODE_MAP.get(self.generator_config.mode, DOTENV_MODE_MAP_DEFAULT)

        has_content = False
        if self.generator_config.split_by_group:
            result = f"### {settings_info.name}\n\n"

        for field in settings_info.fields:
            field_string = self._process_field(settings_info, field, is_optional, is_required)
            if not field_string:
                continue

            result += field_string + "\n"
            has_content = True

        result = result.strip() + "\n"
        if self.generator_config.split_by_group:
            result += "\n"

        # Only recurse into env-accessible children; non-accessible ones are shown
        # as JSON fields in the parent's fields list (already processed above).
        child_results = [self.generate_single(child) for child in settings_info.child_settings if child.env_accessible]
        has_content = has_content or any(r.strip() for r in child_results)
        result += "".join(r for r in child_results if r.strip())

        if not has_content:
            warnings.warn(
                f"No environment variables found for {settings_info.name} in "
                f"mode={self.generator_config.mode!r} "
                f"(looking for {'optional' if is_optional else 'required'} variables)",
                stacklevel=2,
            )

        return result
