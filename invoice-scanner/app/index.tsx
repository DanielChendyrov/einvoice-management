import { Redirect } from 'expo-router';

/**
 * Root route. Always redirect into the tabs group; the _layout's AuthGate
 * will intercept and bounce to /login if the user isn't authenticated.
 */
export default function Index() {
  return <Redirect href="/(tabs)" />;
}
