import logging

from heal.paths import get_path, has_path, set_path

logger = logging.getLogger(__name__)


def transform(new_response, mapping):
    old_response = {}
    for key in mapping:
        if not has_path(new_response, key["new"]):
            logger.warning("%s is missing from the provider's response", key["new"])
        set_path(old_response, key["old"], get_path(new_response, key["new"]))
    return old_response
