// OBSOLETE - safe to delete.
//
// This project uses expo-router (see "main": "expo-router/entry" in
// package.json), which discovers routes from the app/ folder. The
// navigation tree formerly defined here now lives in:
//
//   app/_layout.tsx        - AuthProvider + auth-gated Stack
//   app/index.tsx          - redirect hub
//   app/login.tsx          - login route
//   app/(tabs)/_layout.tsx - bottom tabs (Scan / History)
//   app/(tabs)/index.tsx   - Scan tab (CameraScreen)
//   app/(tabs)/history.tsx - History tab (HistoryScreen)
//
// Nothing imports this file anymore; delete it whenever convenient.
export {};
