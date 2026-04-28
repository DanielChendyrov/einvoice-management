# Invoice Scanner - React Native Mobile App

## Prerequisites

- Node.js 18+
- Expo Go app installed on your phone (App Store / Google Play)

## Quick Start

```bash
cd invoice-scanner

# Install dependencies
npm install

# Also install navigation packages
npx expo install @react-navigation/native @react-navigation/bottom-tabs @react-navigation/native-stack

# Start the dev server
npx expo start
```

Scan the QR code with Expo Go on your phone.

## Connecting to the API

Edit `src/services/api.ts` and set the correct API_BASE:

- **Android emulator:** `http://10.0.2.2:5000/api` (already set)
- **iOS simulator:** `http://localhost:5000/api`
- **Physical device:** `http://<your-pc-ip>:5000/api`

To find your PC's IP: `ipconfig` (Windows) or `ifconfig` (Mac/Linux).

## Screens

- **Login** - Username/password auth (JWT)
- **Camera** - Take photo of invoice or pick from gallery
- **History** - List of all scan jobs with status

## Testing Flow

1. Start the InvoiceApi backend: `dotnet run` (in InvoiceApi folder)
2. Start Expo: `npx expo start` (in this folder)
3. Open Expo Go on phone, scan QR
4. Login with admin / Admin@123
5. Take a photo of any document (the mock OCR will process it)
6. Check the History tab for results
7. Check the Angular dashboard for the extracted invoice
