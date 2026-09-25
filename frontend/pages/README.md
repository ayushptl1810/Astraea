# Route organization

This project uses the Next.js App Router, so public routes live in `app/`.
Shared UI belongs in `components/`, and browser-safe helpers belong in `utils/`.

This folder is intentionally kept as a non-routable organizational placeholder
so the requested page-oriented structure is visible without mixing the Pages
Router into the App Router application.
