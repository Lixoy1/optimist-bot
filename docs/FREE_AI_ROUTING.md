# Optimist Bot: free-first AI routing

The conversation brain uses **sequential failover**, not parallel calls:

1. **Google Gemini 3.8 Flash** — primary model. The Gemini Developer API currently lists a free tier for this model. Free-tier usage is quota-limited and Google may use free-tier prompts and responses to improve its products.
2. **Cloudflare Workers AI / GLM-4.7 Flash** — secondary model. It is called only if Gemini is unavailable, rate-limited, times out, returns an error, or produces no usable text. Cloudflare Workers Free includes 10,000 Neurons per day; this is a compute allowance, not a count of messages. GLM-4.7 Flash advertises Zero Data Retention.
3. **OpenRouter free model** — optional and disabled by default. The current NVIDIA Nemotron free endpoint asks users not to send personal or confidential data. Do not enable this fallback for private Telegram groups.
4. **Groq** — optional paid fallback, also disabled by default. Enable only if paid usage is acceptable.

## Railway variables

Set these under Railway → service → Variables:

| Variable | Value |
|---|---|
| `GEMINI_API_KEY` | Google AI Studio API key |
| `GEMINI_MODEL` | `gemini-3.8-flash` |
| `OPTIMIST_GEMINI_CHAT_MODEL` | `gemini-3.8-flash` |
| `CLOUDFLARE_ACCOUNT_ID` | Cloudflare account ID |
| `CLOUDFLARE_API_TOKEN` | Cloudflare API token with Workers AI permission |
| `OPTIMIST_CLOUDFLARE_MODEL` | `@cf/zai-org/glm-4.7-flash` |
| `OPTIMIST_ALLOW_OPENROUTER_FREE_FALLBACK` | `0` |
| `OPTIMIST_ALLOW_GROQ_FALLBACK` | `0` |
| `REQUIRE_GROQ_READY` | `0` |

Do not paste tokens into source files, commits, chat messages, or this document. Keep the two opt-in fallback flags at `0` and `REQUIRE_GROQ_READY=0` unless you have deliberately reviewed the privacy and cost trade-offs. A stale `REQUIRE_GROQ_READY=1` is ignored while the paid Groq fallback remains disabled.

If Gemini is configured but returns an error, the bot tries Cloudflare. If Cloudflare credentials are absent, it is skipped without delaying the reply. A provider returning a non-empty answer stops the chain, so only one model should answer a single incoming message.

## Limits and privacy

- “Free” means subject to daily/request/token limits and possible policy changes; it does not mean unlimited.
- Gemini free-tier data handling differs from paid-tier handling. Do not send sensitive or confidential Telegram content through the free tier unless the data-use terms are acceptable.
- Cloudflare's free Workers AI allowance is measured in Neurons/day. Requests stop or need a paid plan after the free allowance is exhausted.
- OpenRouter free model is deliberately opt-in because its page says not to send personal or confidential content.
- Paid Groq fallbacks are disabled by default to avoid surprise charges.
