import React from 'react';
import { StyleSheet, Text, TouchableOpacity, View, ViewStyle } from 'react-native';
import { useTranslation } from 'react-i18next';
import { SUPPORTED_LANGUAGES, SupportedLanguage, setLanguage } from '../i18n';

interface Props {
  /** Optional outer style (e.g. for margin/alignment). */
  style?: ViewStyle;
}

/**
 * Pill-group language picker. One button per supported language; the active
 * one is highlighted. Tapping re-renders the whole tree because
 * <code>useTranslation()</code> subscribes to language changes.
 */
export function LanguageSwitcher({ style }: Props) {
  const { i18n } = useTranslation();
  const current = (i18n.language?.split('-')[0] ?? 'vi') as SupportedLanguage;

  return (
    <View style={[styles.group, style]}>
      {SUPPORTED_LANGUAGES.map((lang, idx) => {
        const active = lang === current;
        return (
          <TouchableOpacity
            key={lang}
            onPress={() => setLanguage(lang)}
            style={[
              styles.btn,
              active && styles.btnActive,
              idx > 0 && styles.btnDivider,
            ]}
            accessibilityRole="button"
            accessibilityState={{ selected: active }}
          >
            <Text style={[styles.text, active && styles.textActive]}>
              {lang.toUpperCase()}
            </Text>
          </TouchableOpacity>
        );
      })}
    </View>
  );
}

const styles = StyleSheet.create({
  group: {
    flexDirection: 'row',
    borderWidth: 1,
    borderColor: '#e5e7eb',
    borderRadius: 6,
    overflow: 'hidden',
    backgroundColor: '#fff',
    alignSelf: 'flex-start',
  },
  btn: {
    paddingHorizontal: 10,
    paddingVertical: 4,
  },
  btnDivider: {
    borderLeftWidth: 1,
    borderLeftColor: '#e5e7eb',
  },
  btnActive: {
    backgroundColor: '#1a56db',
  },
  text: {
    fontSize: 12,
    fontWeight: '600',
    color: '#6b7280',
  },
  textActive: {
    color: '#fff',
  },
});
