import { Ionicons } from '@expo/vector-icons';
import { Tabs } from 'expo-router';
import { Text, TouchableOpacity, View } from 'react-native';
import { useTranslation } from 'react-i18next';

import { useAuth } from '../../src/context/AuthContext';
import { LanguageSwitcher } from '../../src/components/LanguageSwitcher';

type IoniconName = React.ComponentProps<typeof Ionicons>['name'];

/**
 * Small helper so we don't repeat the Ionicons props in each Tabs.Screen.
 * Focused → filled variant, unfocused → outline variant.
 */
function makeTabIcon(outline: IoniconName, filled: IoniconName) {
  return ({ color, size, focused }: { color: string; size: number; focused: boolean }) => (
    <Ionicons name={focused ? filled : outline} color={color} size={size} />
  );
}

export default function TabsLayout() {
  const { t } = useTranslation();
  const { logout } = useAuth();

  return (
    <Tabs
      screenOptions={{
        tabBarActiveTintColor: '#1a56db',
        tabBarInactiveTintColor: '#6b7280',
        tabBarStyle: { paddingBottom: 4, height: 56 },
        headerStyle: { backgroundColor: '#fff' },
        headerTitleStyle: { fontWeight: '600' },
      }}
    >
      <Tabs.Screen
        name="index"
        options={{
          title: t('tabs.scanTitle'),
          tabBarLabel: t('tabs.scan'),
          tabBarIcon: makeTabIcon('scan-outline', 'scan'),
          headerRight: () => (
            <View style={{ marginRight: 16 }}>
              <LanguageSwitcher />
            </View>
          ),
        }}
      />
      <Tabs.Screen
        name="history"
        options={{
          title: t('tabs.historyTitle'),
          tabBarLabel: t('tabs.history'),
          tabBarIcon: makeTabIcon('time-outline', 'time'),
          headerRight: () => (
            <TouchableOpacity
              onPress={logout}
              style={{ marginRight: 16 }}
              accessibilityLabel={t('common.logout')}
            >
              <Text style={{ color: '#1a56db', fontWeight: '600' }}>{t('common.logout')}</Text>
            </TouchableOpacity>
          ),
        }}
      />
    </Tabs>
  );
}
