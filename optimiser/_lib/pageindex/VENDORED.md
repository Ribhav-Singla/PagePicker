# Vendored: pageindex 0.8.13 (MIT, see LICENSE)

Copied from the PyPI wheel `pageindex==0.8.13` (https://github.com/VectifyAI/PageIndex)
unchanged, so the pipeline can use its offline tree builder (`page_index_flash` with
`summary=False`) on Vercel without installing the package's LLM dependencies
(litellm, openai, openai-agents, mcp), which would exceed the serverless size limit.

To update: `pip download --no-deps pageindex==<version>`, unzip, replace this folder
(keep this file and the LICENSE).
