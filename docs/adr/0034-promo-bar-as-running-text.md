# ADR 0034: The promo bar is running text

- Status: accepted (owner's request of 2026-12-14: "phần này là chữ chạy chứ không phải tĩnh").
- Context: B8 `PromoBar` (component library, S01 and every shop screen); the exported mock-ups 08.1, 08.5 and
  08.6 draw it as a still row (`justify-content: space-around`), with one shorter line on mobile.

## Decision

The promo bar shows its promises as text that runs from right to left, on every width.

1. **How it runs.** The line is in the page twice, side by side; each copy moves left by its own width in 30
   seconds and starts again, so the second copy is where the first one was and no gap shows. A copy is at least
   as wide as the bar, so on a desktop the four promises are spread as in the mock-up and move together.
2. **Mobile.** The same four promises run there too. The shorter line of the mobile mock-up
   (`shop.promo.short`) is gone: it existed because four promises do not fit 390 px, which running text solves.
3. **Reading it.** The second copy is `aria-hidden`, so a screen reader hears each promise once. The text stops
   while the pointer is over the bar.
4. **It runs under `prefers-reduced-motion` too.** The first version stood still there, and the owner did not
   see it run: Chrome reports that preference on any Windows machine whose "Show animations in Windows" is off,
   which the owner's laptop has, as many machines set for performance do. A bar that the owner asked to run and
   that stands still on the machine it is shown on is not what was asked for, so the bar ignores the preference.
   The mock-ups stop their one animation (the skeleton) under it; this bar is the exception.

Colour, height and type stay those of B8 (lilac, 28 px, micro 11/14).

## Consequences

- The bar differs from the B8 mock-ups in motion only; `docs/design/` is not changed.
- Text that moves for more than five seconds should be stoppable (WCAG 2.2.2). Only the pointer stops it:
  there is no stop button for a keyboard or touch visitor, and a visitor who asked their system for less motion
  still sees it move.
