# llm-request-tap

A local reverse proxy that prints the real JSON of one LLM API request, then forwards it. An agent turn is a system prompt, tools, a message list, and cache headers. It is not a single prompt string.

## The four primitives

`tap.py` is four steps, in this order in the file:

1. Listen on 127.0.0.1.
2. Reverse-proxy the request to `--upstream`.
3. Parse the JSON body into a `Tap`.
4. Dump labeled `system`, `tools`, `messages`, and cache-related headers.

Parse and dump run before the forward, so you still see the body if the upstream is down.

## How to run it

Install test deps:

```bash
pip install -r requirements.txt
```

Check parse and proxy:

```bash
python3 -m pytest
```

Start the tap in front of Anthropic:

```bash
python3 tap.py --port 8787 --upstream https://api.anthropic.com
```

Point a client at the tap. Set both if you switch providers:

```bash
ANTHROPIC_BASE_URL=http://127.0.0.1:8787
OPENAI_BASE_URL=http://127.0.0.1:8787
```

Give the client your real API key. The tap forwards `authorization` and `x-api-key` and does not print them. It only prints headers whose names contain `cache`, plus `anthropic-beta`.

Context: https://www.youtube.com/watch?v=AxdGI_P11qM
