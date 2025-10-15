import logging
import sys
import tomllib
from datetime import datetime
from pathlib import Path
from urllib.parse import urlsplit

if sys.version_info[:2] >= (3, 12):
    # Only works for Python >= 3.12
    from typing import TypeAliasType  # noqa: F401

    # Credits: https://stackoverflow.com/a/77361801/1532986
    type JSON = dict[str, "JSON"] | list["JSON"] | str | int | float | bool | None
else:
    # Fallback for Python 3.11
    from typing import TypeAlias

    # https://docs.python.org/3/library/typing.html#typing.TypeAlias
    JSON: TypeAlias = dict[str, "JSON"] | list["JSON"] | str | int | float | bool | None

import requests
from pelican import signals
from pelican.generators import ArticlesGenerator, PagesGenerator


logger = logging.getLogger(__name__)
mastodon_comments = None


def get_version() -> str:
    """
    Get the version of the package.

    :return: The version of the package
    """
    pyproject_path = Path(__file__).parents[3] / "pyproject.toml"

    with open(pyproject_path, "rb") as f:
        data = tomllib.load(f)

        return data["project"]["version"]


def get_mastodon_status_comments(mastodon_status: str) -> JSON:
    url_parts = urlsplit(mastodon_status)
    mastodon_base_url = f"{url_parts.scheme}://{url_parts.netloc}"
    mastodon_status_id = url_parts.path.strip("/").split("/")[1]
    # https://docs.joinmastodon.org/methods/statuses/#context
    mastodon_api_endpoint = f"/api/v1/statuses/{mastodon_status_id}/context"
    mastodon_api_url = mastodon_base_url + mastodon_api_endpoint
    headers = requests.utils.default_headers()
    version = get_version()
    headers["User-Agent"] += f" pelican-mastodon-comments/{version}"

    try:
        request = requests.get(mastodon_api_url, headers=headers, timeout=10)
        result = request.json()

        logger.debug(result)

        if "descendants" in result:
            for descendant in result["descendants"]:
                if "created_at" in descendant:
                    descendant["created_at"] = datetime.fromisoformat(
                        descendant["created_at"]
                    )

            return result["descendants"]
    except requests.exceptions.Timeout:
        logger.error(f"Timeout for Mastodon API call to {mastodon_api_url}")

    return None


def create_mastodon_comments(content) -> None:
    global mastodon_comments
    content.mastodon_comments = mastodon_comments


def mastodon_status_metadata(generator, metadata) -> None:
    if "mastodon_status" in metadata:
        mastodon_status = metadata["mastodon_status"]
        logger.info(
            f"Found Mastodon status URL for '{metadata['title']}': {mastodon_status}"
        )
        global mastodon_comments
        mastodon_comments = get_mastodon_status_comments(mastodon_status)
    else:
        logger.info(f"No Mastodon status URL for '{metadata['title']}'")


def generate_mastodon_comments(generators) -> None:
    for generator in generators:
        if isinstance(generator, ArticlesGenerator):
            for article in generator.articles + generator.translations:
                create_mastodon_comments(article)
        elif isinstance(generator, PagesGenerator):
            for page in generator.pages:
                create_mastodon_comments(page)


def register() -> None:
    signals.article_generator_context.connect(mastodon_status_metadata)
    signals.all_generators_finalized.connect(generate_mastodon_comments)
