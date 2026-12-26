# Optimist Studio — UI prototype

This is a static, interactive Mini App visual prototype for Optimist v3.

- Responsive dark interface with blue/purple accents.
- Overview, persona selector, group settings and private Optimist Noir screens.
- Local-only interactions for visual review.
- Integrates with the Telegram Web App shell and uses only raw `Telegram.WebApp.initData` as the future authentication input.
- Does not use `initDataUnsafe`.
- Does not call the production bot, save settings, or access any creative archive yet.

The API/authentication and permission modules are being built separately. Do not deploy this prototype as a production Mini App until the backend endpoints, origin policy, Telegram initData verification and per-chat authorization are connected and tested.
