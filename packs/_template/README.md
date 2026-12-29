# Pack template

Copy this folder, rename it, and fill it in. Read `docs/PACK_SPEC.md` first.

Order that works:

1. Write `fixtures/` first: invented data with a few planted bad actors and a few honest outliers.
2. Write one screen and make it find the planted case without flagging the honest outlier.
3. Add real sources only after the screens work on fixtures.
4. Write `reporting.md` last.
