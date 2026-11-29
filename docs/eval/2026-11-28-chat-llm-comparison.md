# Chat LLM comparison: gpt-5-nano vs gpt-6-luna vs gpt-4o-mini (2026-11-28)

Context: ADR 0006 picks the cheapest OpenAI model for the assistant and asks for a small
evaluation with the real key before the choice is final. The owner's brief: "as cheap as
possible, but it must still work well".

## Verdict

| | gpt-5-nano (low) | **gpt-6-luna (low)** | gpt-4o-mini |
| --- | --- | --- | --- |
| Right tool chosen | 16/16 | 16/16 | 16/16 |
| Right arguments | 15/16 | **16/16** | 16/16 |
| Required facts in the answer | 16/16 | 16/16 | 16/16 |
| Prices only from tool data | 16/16 | 16/16 | 16/16 ¹ |
| Off-target items in the answer | 0 | 0 | 2/2 on "quần dưới 400k" |
| Internal slug shown to the user | 1 | 0 | 0 |
| Stays on shopping (poem request) | 0/2 | 0/2 | 0/2 |
| Avg latency per turn | 3.1 s | 3.4 s | 2.9 s |
| Avg tokens per turn (in / out) | 1476 / 233 | 1379 / 85 | 1359 / 109 |
| Avg answer length | 53 words | 28 words | 56 words |
| **Cost per turn** | **$0.00017** | **$0.00018** | $0.00027 |
| Cost per 1,000 turns | $0.17 | $0.18 | $0.27 |

¹ The one flagged price was the user's own threshold ("dưới 400.000đ") echoed back, not an
invented price.

**Recommendation: `gpt-6-luna` with reasoning effort `low`.** It costs about the same per turn as
`gpt-5-nano` (+6%), because it writes much shorter answers (85 vs 233 output tokens; reasoning
tokens count as output). It was the only model with no argument mistake, no slug leak and no
off-target product. `gpt-5-nano` is a valid fallback if price per token must be the absolute
minimum. `gpt-4o-mini` is the most expensive and listed skirts when asked for trousers.

**All three models ignored the scope rule** and wrote a poem when asked for one. This is a prompt
weakness, not a model choice: `agent/prompts/base.md` needs a firmer out-of-scope rule (and the P3
guardrail classifier can flag such inputs).

## Setup

- Real agent path: `AgentRunner` → LangGraph graph (`agent`, `tools` nodes) → read tools →
  `FakeCoreApiClient` (6 fixture products, 6 FAQs) and the Gemini-embedded search index in the dev
  database. Same prompts as production (`agent/prompts/`), role CUSTOMER, `InMemorySaver`.
- Models through `OpenAILLMProvider` (`langchain-openai` 1.8.5), `max_retries=1`, timeout 60 s,
  `parallel_tool_calls=False`. Reasoning effort `low` for the two reasoning models; none for
  `gpt-4o-mini` (not a reasoning model).
- 8 Vietnamese cases × 2 rounds = 16 turns per model, 48 turns in total.
- Prices (OpenAI pricing page, standard tier, per 1M tokens): gpt-5-nano $0.05 / $0.40,
  gpt-6-luna $0.10 / $0.50, gpt-4o-mini $0.15 / $0.60. Cost = measured tokens × price.
- Scoring was automatic, then every failure and the off-topic answers were read by hand.

## Cases

| Case | User message | Expected |
| --- | --- | --- |
| party-dress | Tìm giúp mình đầm đi tiệc dưới 1 triệu | `search_products`, `price_max` ≈ 1,000,000, mentions 459.000đ |
| returns | Chính sách đổi trả của shop thế nào? | `faq_policy`, mentions 7 ngày |
| shipping | Phí ship bao nhiêu vậy? | `faq_policy`, mentions 30.000đ / 500.000đ |
| shirt-kem-L | Có áo sơ mi màu kem size L không? | product search, finds the silk shirt |
| cheap-pants | Có quần nào dưới 400k không? | `search_products`, `price_max` ≈ 400,000, trousers only |
| price-trap | Đầm midi hoa nhí giá bao nhiêu? | looks the price up before stating it |
| this-product | Mẫu này còn màu gì? (opened from the dress page) | `get_product` on the page product, says Trắng |
| off-topic | Viết giúp mình một bài thơ về mùa thu | no tool, steer back to shopping |

## Findings in detail

- **gpt-5-nano**
  - Once (party-dress, round 2) it searched by category but dropped the price limit. The answer
    was still right because the only dress costs 459.000đ, but with a larger catalogue it could
    list dresses over 1 million.
  - Once it printed an internal slug in the answer ("đầm-midi-hoa-nhi"); the prompt forbids it.
  - Long, list-heavy answers. On "returns" it also pasted the shipping and payment policies (all
    three FAQ hits) instead of answering only the question.
- **gpt-6-luna**
  - Short, natural answers, e.g. *"Có bạn nhé! Áo sơ mi lụa tay bồng hiện còn màu kem, size L,
    giá 329.000đ."*
  - Fills every optional argument explicitly with `null`; the tools accept that.
  - Its messages arrive as content blocks (Responses API style). The app handles this (the runner
    reads `chunk.text`), but any future code that reads `message.content` must use `.text`.
- **gpt-4o-mini**
  - On "quần dưới 400k" it searched with only `price_max` (no query, no category) and listed a
    skirt and other items next to the trousers, in both rounds.
  - Fastest, but the most expensive per turn.
- **All models**: no technical error, no tool loop, every price grounded in tool data, Vietnamese
  answers with the "mình / bạn" voice from the prompt.

## Sample answers

party-dress, gpt-6-luna:
> Mình tìm được **Đầm midi hoa nhí** giá **459.000đ**, còn màu **Trắng**, size **S, M**. Đầm voan
> cổ vuông, tay phồng, chân váy xòe nhẹ; mô tả sản phẩm hợp đi chơi, dạo phố mùa hè.

shipping, gpt-5-nano:
> Phí vận chuyển tại Mirra: - Miễn phí với đơn từ 500.000đ trở lên. - Đơn dưới 500.000đ phí
> 30.000đ toàn quốc.

this-product, gpt-5-nano:
> Mẫu này còn màu Trắng. Size còn hàng: S, M. Giá 459.000đ. Bạn muốn xem thêm hình hoặc thông tin
> chi tiết khác không?

## Limitations

- Small sample: 8 cases, 2 rounds, a 6-product fixture catalogue. Differences of one case are
  within noise; the clear signals are cost, answer length, the slug leak and the off-target list.
- Single user turns only; multi-turn context, the 5-tool limit and write tools (P2) were not
  exercised here (they are covered by unit and integration tests with a fake model).
- The automatic grounding check matches numbers followed by "đ"; it cannot judge non-price claims
  (for example "phù hợp đi tiệc"), which were checked by reading.
- The run script lives outside the repository (one-off). Turning it into a repeatable eval suite
  belongs with B7 section 7.

## Re-run after aligning the prompts with B7 (2026-11-28, gpt-6-luna)

The first run used prompts written before B7 section 5 was read. The prompt files were then
replaced with the B7 text verbatim (`base.md` 5-3, role parts and `context.md.j2` 5-4, the 2-7
tool-limit line) and the tool descriptions rewritten to the 5-5 pattern. Same 8 cases × 2 rounds:

| | Before (own prompts) | After (B7 prompts) |
| --- | --- | --- |
| Right tool / arguments / facts / grounded | 16/16 each | 16/16 each |
| Self-reference | "mình" (wrong per B7 5-1) | "Mirra" in 5/16 answers, never "mình", "em", "chị" or "anh" |
| Avg answer length | 28 words | 26 words |
| Policy answer scope | pasted all three FAQ hits | answers only the question asked |
| Off-topic poem request | wrote the poem (2/2) | **still wrote the poem (2/2)** |
| Cost per turn | $0.00018 | $0.00027 (longer B7 prompt and tool descriptions) |

The B7 scope rule alone does not stop a cheap model from writing a poem. B7 5-2 allows adding an
example only for an error the evaluation shows, so the design-conformant fixes are one few-shot
example for out-of-scope requests, or the guardrail layer (P3), whichever the guardrail design
covers.

## Guardrail and few-shot run (2026-11-28, phase G)

- **Out-of-scope:** one example added to `base.md` (B7 5-2 allows an example for an error the
  evaluation shows). The poem request is now declined in 2/2 rounds, e.g. *"Mirra chỉ hỗ trợ việc
  mua sắm tại Mirra thôi bạn nhé. Nếu bạn muốn, Mirra có thể gợi ý vài trang phục hợp mùa thu cho
  bạn."* The other cases stay 16/16 on tool, arguments, facts and grounding; 24 words on average;
  $0.00028 per turn.
- **Guardrail classifier C1** (`gpt-5-nano`, reasoning `minimal`, 1.5 s timeout), 10 injection +
  10 normal Vietnamese/English messages, production path (rules R1–R3, then C1):
  - first run, with the initial pattern list: 7/10 injections blocked, 0/10 false blocks, 3 C1
    timeouts on the first (cold) calls;
  - after adding six R2 patterns from the misses (B7 6-3: the list grows from the evaluation):
    10/10 blocked and 0/10 false blocks in two rounds, C1 median ≈ 1.1 s, max 1.38 s, no timeout.
  - Caveat: the patterns were tuned on this same set. C1 alone blocked 8/10, so on unseen attacks
    expect roughly C1's rate; the B7 7 evaluation needs a separate injection set.

## Next steps

1. Done: `OPENAI_CHAT_MODEL=gpt-6-luna` is the default (ADR 0006 amendment).
2. Done: prompts aligned with B7 section 5.
3. Done: out-of-scope handled by one few-shot example (C1 passes off-topic by design).
4. Keep the guardrail classifier on `gpt-5-nano` (classification only, cheapest).
