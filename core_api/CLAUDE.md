# core_api

## Architecture
- Layers: `api → services → repositories → models`.
- `domain` is pure: no I/O, no framework.
- External systems (payOS, e-mail, storage, ai_service) are reached only through `adapters/`.
- `services` own the transaction: one call is one unit of work; events and jobs go out in
  `UnitOfWork.after_commit`.
- Use only the Postgres schema `core`; never read the `ai` schema.

## Contract with ai_service
- `ai_service/src/ai_service/eval/fake_core_api.py` is what ai_service expects from core. A change of
  a response it uses changes the fake and the adapter in the same piece of work.

## Testing
- Unit tests need no database. Never call payOS or send real e-mail in tests.
