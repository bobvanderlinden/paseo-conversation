# Paseo Conversation

A conversation agent for Home Assistant's Assist that hands each conversation to its own [Paseo](https://paseo.sh) agent, such as Claude Code or Pi. Talk to a voice satellite, and an agent in Paseo does the work and answers; follow-up questions go to the same agent.

It talks to Paseo's [MCP server](https://paseo.sh/docs/mcp) with a Bearer token, so Home Assistant needs no access to the rest of the daemon.

## How it works

- A new Assist conversation creates an agent in Paseo (`create_agent`), with your system prompt and the request. Each message starts with the satellite and its area, such as `[Atom Echo · Kitchen]`.
- A follow-up in the same conversation goes to that agent (`send_agent_prompt`). Home Assistant remembers the agent of a conversation for a day, also across restarts.
- The integration polls the agent every half second and speaks its last answer, without markdown. When the answer ends with a question, the satellite listens again without the wake word.
- An agent that takes longer than the timeout keeps working. The assistant says so, and when the agent is done, Home Assistant fires `paseo_conversation_finished` and shows a notification. Use the event to announce the answer:

  ```yaml
  triggers:
    - trigger: event
      event_type: paseo_conversation_finished
  actions:
    - action: assist_satellite.announce
      target:
        entity_id: "{{ trigger.event.data.satellite_id }}"
      data:
        message: "{{ trigger.event.data.response }}"
  ```

  The event has `agent_id`, `conversation_id`, `device_id`, `satellite_id`, `request` and `response`.

## Set up Paseo

1. Turn on the MCP server: **Settings → Host → MCP Server → Enable MCP Server**, with **Bearer tokens** on.
2. Create a token with the **Orchestrate** preset (`daemon.read`, `workspace.read`, `workspace.write`). Paseo shows it once.
3. Make `/mcp` reachable from Home Assistant. Paseo listens on `127.0.0.1:6767` by default; behind a reverse proxy, forward only `/mcp`, and add the proxy's host name to `daemon.hostnames`.

## Install

With the Home Assistant Marketplace (HACS): add `https://github.com/bobvanderlinden/paseo-conversation` as a custom repository of type **Integration**, install **Paseo Conversation** and restart Home Assistant. Or copy `custom_components/paseo_conversation` into your configuration folder.

Then add the integration under **Settings → Devices & services**, and pick it as the conversation agent of a voice assistant under **Settings → Voice assistants**.

## Options

| Option | Default | |
|---|---|---|
| Workspace | none | Where the agents run. Without one, Paseo makes a new workspace for every conversation. |
| Provider and model | `claude/claude-sonnet-5-5` | As `provider/model`. A fast model keeps answers quick. |
| Mode | `bypassPermissions` | The agent's permission mode. Nobody can approve a prompt by voice: an agent that asks gets stuck, and the assistant says it waits for permission in Paseo. |
| System prompt | short spoken answers | Added to the agent's system prompt. |
| Wait for an answer | 60 s | After this, the agent finishes in the background. |
| Hide the agents in Paseo | on | Keeps voice conversations out of Paseo's tabs, lists and notifications. They still have the label `source: home-assistant`. |

## Security

Everyone who can talk to a satellite, or use Assist, can give the agents tasks. With `bypassPermissions` the agents run what they decide to run, in the workspace you pick, with every tool and credential Paseo gives them. Give the agents only what a voice assistant should be able to do, and run Paseo where a mistake can't do much harm, such as a container.
