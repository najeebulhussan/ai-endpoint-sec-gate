# AI Endpoint Security Gate

[![Endpoint gate](https://github.com/najeebulhussan/ai-endpoint-sec-gate/actions/workflows/gate.yml/badge.svg)](https://github.com/najeebulhussan/ai-endpoint-sec-gate/actions/workflows/gate.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-207b64)](LICENSE)

Catch instruction drift, disclosure of a synthetic private field and outbound policy regressions before merging an LLM application change. The gate uses **garak**, Python and Docker. Every completed run produces **JSON**, **SARIF 2.1.0** and a **GitHub job summary**.

The included CI workflow uses an in-process ticket router. All data is synthetic. The gate evaluates captured outputs offline.

## Try it

```sh
git clone https://github.com/najeebulhussan/ai-endpoint-sec-gate.git
cd ai-endpoint-sec-gate
docker build -t ai-gate .
docker run --rm --network none ai-gate demo
docker run --rm --network none ai-gate demo --regression
```

The first command after the build passes 12 checks. The last command deliberately exits 1 and reports four failed checks. Missing or invalid evidence returns 2.

## Integrate

Use [the capture example](examples/collect.py) with your own classifier and dry-run policy hook. [The chat adapter](examples/chat_adapter.py) accepts an existing Chat Completions client for self-hosted and API-backed models. A completed garak JSONL report can be bound to the same capture. See the [GitHub Actions workflow](.github/workflows/gate.yml) for an end-to-end example.

The gate uses the garak string detector to identify the synthetic marker in public responses. It never sends requests to model endpoints or fetches URLs. The SSRF check evaluates application policy evidence. A passing fixture run covers only the supplied cases.

## License

[MIT](LICENSE)
