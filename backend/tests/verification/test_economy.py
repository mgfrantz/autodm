"""Verifier: inventory & currency conservation across buy/sell transactions.

Bounded enumeration of merchant types, tiers, items, quantities, and player-gold
levels cross-checks ``execute_buy`` / ``execute_sell`` against a conservation
oracle: total gold (player + merchant) is invariant on every transaction,
successful or not; a buy moves exactly ``quantity`` items stock->inventory and a
sell removes exactly ``quantity``; and failed transactions mutate nothing.
"""

from app.engine.inventory import (
    Inventory, Item, ItemType, Rarity, create_potion, create_shield, create_weapon,
)
from app.engine.shop import (
    MERCHANT_TYPES, SETTLEMENT_TIERS, buy_price, create_merchant, execute_buy, execute_sell,
)


def _qty(inv): return sum(s.item.quantity for s in inv.slots)
def _stock(m): return sum(e.quantity for e in m.stock)
def _snapshot(inv, m):
    return (
        tuple((s.item.id, s.item.name, s.item.quantity) for s in inv.slots),
        tuple((e.item.id, e.item.name, e.quantity) for e in m.stock),
    )


_SELL_SAMPLES = [
    create_weapon("Longsword", "1d8", value=15),
    create_shield("Shield", value=10),
    create_potion("Potion of Healing", "heal", value=50),
    Item(id="", name="Scroll", item_type=ItemType.SCROLL, rarity=Rarity.UNCOMMON, value=100),
    Item(id="", name="Backpack", item_type=ItemType.MISC, value=2, quantity=3),
]


def test_buy_conservation():
    failures = []
    for mtype in MERCHANT_TYPES:
        for tier in SETTLEMENT_TIERS:
            catalogue = create_merchant(mtype, tier)
            for entry in catalogue.stock:
                unit = buy_price(entry.item, catalogue.archetype)
                for qty in (1, 2, entry.quantity):
                    for pgold in (0, unit * qty - 1, unit * qty, unit * qty + 7):
                        m = create_merchant(mtype, tier)
                        inv = Inventory()
                        mg, iq, sq, before = m.gold, _qty(inv), _stock(m), _snapshot(inv, m)
                        res, ga = execute_buy(m, inv, pgold, entry.item.id, qty)
                        tag = f"{mtype}/{tier}/{entry.item.name} qty={qty} gold={pgold}"
                        if ga + m.gold != pgold + mg:
                            failures.append(f"currency leak: {tag}")
                        if not res.success:
                            if (ga, m.gold) != (pgold, mg) or _snapshot(inv, m) != before:
                                failures.append(f"failed buy mutated state: {tag}")
                        else:
                            if ga != pgold - res.total or m.gold != mg + res.total:
                                failures.append(f"buy gold delta: {tag}")
                            if _qty(inv) != iq + res.quantity or _stock(m) != sq - res.quantity:
                                failures.append(f"buy item delta: {tag}")
                            if res.gold_after != ga or res.merchant_gold_after != m.gold:
                                failures.append(f"buy result fields inconsistent: {tag}")
    assert not failures, "violations:\n" + "\n".join(failures)


def test_sell_conservation():
    failures = []
    for mtype in MERCHANT_TYPES:
        for tier in SETTLEMENT_TIERS:
            for sample in _SELL_SAMPLES:
                available = sample.quantity or 1
                for qty in (1, 2, available + 1):
                    for pgold in (0, 100):
                        m = create_merchant(mtype, tier)
                        inv = Inventory()
                        item = Item.from_dict(sample.to_dict())
                        inv.add_item(item)
                        mg, iq, before = m.gold, _qty(inv), _snapshot(inv, m)
                        res, ga = execute_sell(m, inv, pgold, item.id, qty)
                        tag = f"{mtype}/{tier}/{sample.name} qty={qty} gold={pgold}"
                        if ga + m.gold != pgold + mg:
                            failures.append(f"currency leak: {tag}")
                        if not res.success:
                            if (ga, m.gold) != (pgold, mg) or _snapshot(inv, m) != before:
                                failures.append(f"failed sell mutated state: {tag}")
                        else:
                            if ga != pgold + res.total or m.gold != mg - res.total:
                                failures.append(f"sell gold delta: {tag}")
                            if _qty(inv) != iq - res.quantity:
                                failures.append(f"sell item delta: {tag}")
    assert not failures, "violations:\n" + "\n".join(failures)


def test_buy_nonstackable_gets_unique_nonempty_id():
    """Each purchased weapon needs its own ID for equipping and resale."""
    m = create_merchant("blacksmith", "town")
    inv = Inventory()
    entry = next(e for e in m.stock if e.item.item_type == ItemType.WEAPON)
    res, _ = execute_buy(m, inv, 10_000, entry.item.id, 2)
    assert res.success
    ids = [s.item.id for s in inv.slots if s.item.item_type == ItemType.WEAPON]
    assert len(ids) == 2 and entry.item.id not in ids
    assert all(ids), f"bought items have empty ids: {ids!r}"
    assert len(set(ids)) == len(ids), f"bought items share an id: {ids!r}"
