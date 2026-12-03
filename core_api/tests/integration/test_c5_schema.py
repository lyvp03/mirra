"""ORD-01: migration 0008 (orders, order_items, order_status_history, payments, inventory_ledger):
up, down, up; the CHECKs, cascades and indexes of B4; the order code sequence (plan C5 rule 7)."""

from __future__ import annotations

import pytest
from alembic import command
from alembic.script import ScriptDirectory
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from tests.integration.conftest import alembic_config
from tests.integration.test_migrations import query, versions

from core_api.domain.inventory import LedgerReason
from core_api.domain.orders import OrderStatus, PaymentMethod, PaymentStatus

pytestmark = pytest.mark.integration

USER = "33333333-3333-3333-3333-333333333333"
CATEGORY = "11111111-1111-1111-1111-111111111111"
PRODUCT = "22222222-2222-2222-2222-222222222222"
VARIANT = "44444444-4444-4444-4444-444444444444"
ORDER = "55555555-5555-5555-5555-555555555555"
HASH = "a" * 64
TABLES = ("orders", "order_items", "order_status_history", "payments", "inventory_ledger")
INDEXES = {
    "ix_orders_user_id_created_at",
    "ix_orders_status_created_at",
    "ix_order_items_variant_id",
    "ix_order_status_history_order_id_created_at",
    "ix_inventory_ledger_variant_id_created_at",
}


def core_tables() -> set[str]:
    return {row[0] for row in query("SELECT tablename FROM pg_tables WHERE schemaname = 'core'")}


def core_sequences() -> set[str]:
    return {
        row[0]
        for row in query(
            "SELECT sequence_name FROM information_schema.sequences WHERE sequence_schema = 'core'"
        )
    }


def core_indexes() -> set[str]:
    return {
        row[0]
        for row in query(
            f"SELECT indexname FROM pg_indexes WHERE schemaname = 'core' "
            f"AND tablename IN {TABLES!r}"
        )
    }


def test_ord01_down_to_c4_and_up_again() -> None:
    config = alembic_config()
    head = ScriptDirectory.from_config(config).get_current_head()

    command.downgrade(config, "0007")
    assert versions() == ["0007"]
    assert not core_tables() & set(TABLES)
    assert "order_code_seq" not in core_sequences()

    command.upgrade(config, "head")
    assert versions() == [head]
    assert set(TABLES) <= core_tables()
    assert "order_code_seq" in core_sequences()
    assert core_indexes() >= INDEXES


def test_ord01_the_order_code_sequence_counts() -> None:
    [(first,), (second,)] = query(
        "SELECT nextval('core.order_code_seq') UNION ALL SELECT nextval('core.order_code_seq')"
    )
    assert second == first + 1


async def run(engine, *statements: str) -> None:
    async with engine.begin() as connection:
        for statement in statements:
            await connection.execute(text(statement))


async def count(engine, table: str) -> int:
    async with engine.connect() as connection:
        return await connection.scalar(text(f"SELECT count(*) FROM core.{table}"))


CLEAN = (
    "TRUNCATE core.inventory_ledger, core.orders CASCADE",
    "TRUNCATE core.users, core.provinces, core.categories CASCADE",
    "DELETE FROM core.products",
)


@pytest.fixture
async def rows(engine):
    """A customer, a ward and a variant to point at."""
    await run(engine, *CLEAN)
    await run(
        engine,
        f"INSERT INTO core.users (id, email, full_name, role) "
        f"VALUES ('{USER}', 'a@example.com', 'A', 'CUSTOMER')",
        "INSERT INTO core.provinces (code, name) VALUES ('99', 'Tỉnh Thử')",
        "INSERT INTO core.wards (code, province_code, name, lat, lng) "
        "VALUES ('99001', '99', 'Phường Một', 21.0, 105.8)",
        f"INSERT INTO core.categories (id, name, slug, slot) "
        f"VALUES ('{CATEGORY}', 'Áo', 'ao', 'TOP')",
        f"INSERT INTO core.products (id, category_id, name, slug, description) "
        f"VALUES ('{PRODUCT}', '{CATEGORY}', 'Fleur Top', 'fleur-top', 'Áo ren')",
        f"INSERT INTO core.product_variants (id, product_id, sku, color, size, weight_gram, stock) "
        f"VALUES ('{VARIANT}', '{PRODUCT}', 'A', 'Kem', 'S', 200, 1)",
    )
    yield engine
    await run(engine, *CLEAN)


def order(
    *,
    code: str = "2612030001",
    user: str | None = USER,
    guest_email: str | None = None,
    token_hash: str | None = None,
    ward: str = "99001",
    fee: int = 18_000,
    status: str = "AWAITING_CONFIRMATION",
    order_id: str = ORDER,
) -> str:
    def sql(value: str | None) -> str:
        return "NULL" if value is None else f"'{value}'"

    return (
        "INSERT INTO core.orders (id, code, user_id, guest_email, guest_token_hash, receiver_name, "
        "receiver_phone, ward_code, street, shipping_fee, status) "
        f"VALUES ('{order_id}', '{code}', {sql(user)}, {sql(guest_email)}, {sql(token_hash)}, "
        f"'Lan', '0912345678', '{ward}', '1 Hàng Bông', {fee}, '{status}')"
    )


GUEST_ORDER = order(user=None, guest_email="g@example.com", token_hash=HASH)


def item(quantity: int = 1, price: int = 250_000) -> str:
    return (
        "INSERT INTO core.order_items "
        "(order_id, variant_id, product_name, color, size, unit_price, quantity) "
        f"VALUES ('{ORDER}', '{VARIANT}', 'Fleur Top', 'Kem', 'S', {price}, {quantity})"
    )


def history(status: str = "AWAITING_CONFIRMATION", actor: str | None = None) -> str:
    actor_sql = "NULL" if actor is None else f"'{actor}'"
    return (
        "INSERT INTO core.order_status_history (order_id, status, actor_id, note) "
        f"VALUES ('{ORDER}', '{status}', {actor_sql}, NULL)"
    )


def payment(method: str = "COD", status: str = "UNPAID", amount: int = 268_000) -> str:
    return (
        "INSERT INTO core.payments (order_id, method, status, amount) "
        f"VALUES ('{ORDER}', '{method}', '{status}', {amount})"
    )


def ledger(delta: int = -1, reason: str = "ORDER_PLACED", with_order: bool = True) -> str:
    order_sql = f"'{ORDER}'" if with_order else "NULL"
    return (
        "INSERT INTO core.inventory_ledger (variant_id, delta, reason, order_id, actor_id) "
        f"VALUES ('{VARIANT}', {delta}, '{reason}', {order_sql}, NULL)"
    )


async def test_ord01_a_customer_order_with_everything_that_hangs_off_it(rows) -> None:
    await run(rows, order(), item(), history(actor=USER), payment(), ledger())

    async with rows.connect() as connection:
        row = (
            await connection.execute(
                text(
                    "SELECT id IS NOT NULL, created_at IS NOT NULL, updated_at IS NOT NULL, "
                    "tracking_no, guest_email FROM core.orders"
                )
            )
        ).one()
    assert tuple(row) == (True, True, True, None, None)
    for table in TABLES[1:]:
        assert await count(rows, table) == 1


async def test_ord01_a_guest_order_needs_an_email_and_a_token_hash(rows) -> None:
    await run(rows, GUEST_ORDER)

    assert await count(rows, "orders") == 1


@pytest.mark.parametrize("status", list(OrderStatus))
async def test_ord01_every_status_of_b2_is_accepted(rows, status: OrderStatus) -> None:
    await run(rows, order(status=status), history(status))

    assert await count(rows, "order_status_history") == 1


@pytest.mark.parametrize("reason", list(LedgerReason))
async def test_ord01_every_ledger_reason_is_accepted(rows, reason: LedgerReason) -> None:
    await run(rows, ledger(5, reason, with_order=False))

    assert await count(rows, "inventory_ledger") == 1


@pytest.mark.parametrize(
    ("method", "status"), [(m, s) for m in PaymentMethod for s in PaymentStatus]
)
async def test_ord01_every_payment_method_and_status_is_accepted(rows, method, status) -> None:
    await run(rows, order(), payment(method, status))

    assert await count(rows, "payments") == 1


@pytest.mark.parametrize(
    "statements",
    [
        [order(status="PAID")],  # not an order status
        [order(status="awaiting_payment")],
        [order(fee=-1)],
        [order(user=None, guest_email="g@example.com")],  # guest without a token
        [order(user=None, token_hash=HASH)],  # guest without an e-mail
        [order(user=None)],  # neither a customer nor a guest
        [order(ward="00000")],
        [order(), order(order_id="66666666-6666-6666-6666-666666666666")],  # same code
        [order(), item(0)],
        [order(), item(11)],
        [order(), item(price=0)],
        [order(), item(), item()],  # one line per variant
        [order(), history("PAID")],
        [order(), payment("CASH")],
        [order(), payment(status="PENDING")],
        [order(), payment(amount=0)],
        [order(), payment(), payment()],  # one payment per order
        [ledger(0, with_order=False)],
        [ledger(1, "SOLD", with_order=False)],
        [ledger()],  # unknown order
        [order(), item(), "DELETE FROM core.product_variants"],  # has orders (B4 8-2)
        [order(), "DELETE FROM core.users"],
        [order(), payment(), "DELETE FROM core.orders"],  # payments are never deleted
        [order(), ledger(), "DELETE FROM core.orders"],  # nor is the ledger
    ],
)
async def test_ord01_bad_rows_are_refused(rows, statements: list[str]) -> None:
    with pytest.raises(IntegrityError):
        await run(rows, *statements)


async def test_ord01_lines_and_history_go_with_their_order(rows) -> None:
    await run(rows, order(), item(), history(), "DELETE FROM core.orders")

    assert (await count(rows, "order_items"), await count(rows, "order_status_history")) == (0, 0)
