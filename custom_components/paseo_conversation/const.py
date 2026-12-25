"""Constants for Paseo Conversation."""

from typing import Final

DOMAIN: Final = "paseo_conversation"

CONF_URL: Final = "url"
CONF_TOKEN: Final = "token"
CONF_WORKSPACE: Final = "workspace"
CONF_PROVIDER: Final = "provider"
CONF_MODE: Final = "mode"
CONF_PROMPT: Final = "prompt"
CONF_TIMEOUT: Final = "timeout"
CONF_BACKGROUND: Final = "background"

DEFAULT_PROVIDER: Final = "claude/claude-sonnet-5-5"
DEFAULT_MODE: Final = "bypassPermissions"
DEFAULT_TIMEOUT: Final = 60
DEFAULT_BACKGROUND: Final = True
DEFAULT_PROMPT: Final = (
    "You are a voice assistant in a home. The user speaks to you through a "
    "Home Assistant voice satellite; what you write is read aloud. Answer in "
    "the language of the request, in one to three short sentences, without "
    "markdown, lists, links or code. Each message starts with the satellite "
    "and area it came from in square brackets. Ask a short question when the "
    "request is unclear. When a task takes longer than a few seconds, say "
    "first that you are on it."
)

# How often to ask Paseo whether the agent is done, in seconds.
POLL_INTERVAL: Final = 0.5
# How long to keep waiting in the background after the spoken answer timed
# out, in seconds.
BACKGROUND_TIMEOUT: Final = 30 * 60
# How long Home Assistant remembers which Paseo agent belongs to a
# conversation, in seconds.
SESSION_TTL: Final = 24 * 60 * 60

EVENT_FINISHED: Final = f"{DOMAIN}_finished"
