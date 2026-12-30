# N.A.D.I.A. Mobile Companion (`apps/mobile/` — Capacitor, Android-First)

Lightweight cross-platform thin client (`~8–12 MB` Android APK, iOS-ready) sharing the exact Modern Cozy UI, mascots, and themes with Web & Desktop.

## Features
- **5-Second QR Pairing** (`nadia://pair?...`) to Full or `--serve-only` hosts.
- **On-Device Voice Offload** via Capacitor SpeechRecognition & TextToSpeech (`X-NADIA-Client-Caps: ui=remote,stt=device,tts=device,ocr=device`).
- **Mobile Shell (`www/mobile_shell.js`)**: Bottom tab navigation (`Chat | Tasks | Memory | Host`), quick pairing banner, Offline Web Cache toggle, and zero `.innerHTML`.
- **Android Home Screen Widget (`android-widget/`)**: 1-tap `Ask Mochi`, `Voice`, and `Smart Home` deep links (`nadia://quick-ask`, `nadia://voice`, `nadia://smart-home`).

## Sync & Build (requires Node.js 18+ & Android SDK / Xcode)
```powershell
nadia apps sync
nadia apps validate
cd apps/mobile
npm install
npx cap add android
npx cap sync android
npx cap open android
```
