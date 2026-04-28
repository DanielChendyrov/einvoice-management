import React, { useState, useCallback } from 'react';
import {
  View, Text, FlatList, StyleSheet, RefreshControl,
} from 'react-native';
import { useFocusEffect } from 'expo-router';
import { useTranslation } from 'react-i18next';
import { listScanJobs, ScanJob } from '../services/api';
import { getLanguage } from '../i18n';

export default function HistoryScreen() {
  const { t } = useTranslation();
  const [jobs, setJobs] = useState<ScanJob[]>([]);
  const [refreshing, setRefreshing] = useState(false);
  const [loading, setLoading] = useState(true);

  const loadJobs = async () => {
    try {
      const result = await listScanJobs(1, 50);
      setJobs(result.items);
    } catch (err) {
      console.error('Failed to load scan jobs', err);
    } finally {
      setLoading(false);
      setRefreshing(false);
    }
  };

  // Reload when screen comes into focus
  useFocusEffect(
    useCallback(() => {
      loadJobs();
    }, [])
  );

  const onRefresh = () => {
    setRefreshing(true);
    loadJobs();
  };

  const getStatusColor = (status: string) => {
    switch (status) {
      case 'Completed': return '#059669';
      case 'Failed': return '#dc2626';
      case 'Processing': case 'Pending': return '#d97706';
      case 'ManualReview': return '#7c3aed';
      default: return '#6b7280';
    }
  };

  // Format dates using the active UI language so VI users see "24/04/2026"
  // with Vietnamese month/day names where applicable.
  const dateLocale = getLanguage() === 'vi' ? 'vi-VN' : 'en-US';

  const renderJob = ({ item }: { item: ScanJob }) => (
    <View style={styles.jobCard}>
      <View style={styles.jobHeader}>
        <Text style={styles.fileName} numberOfLines={1}>
          {item.originalFileName}
        </Text>
        <View style={[styles.badge, { backgroundColor: getStatusColor(item.status) + '20' }]}>
          <Text style={[styles.badgeText, { color: getStatusColor(item.status) }]}>
            {t(`status.${item.status}`, { defaultValue: item.status })}
          </Text>
        </View>
      </View>

      <View style={styles.jobMeta}>
        {item.ocrConfidence && (
          <Text style={styles.metaText}>
            {t('history.confidence', { value: (item.ocrConfidence * 100).toFixed(0) })}
          </Text>
        )}
        {item.processingTimeMs && (
          <Text style={styles.metaText}>
            {t('history.time', { value: (item.processingTimeMs / 1000).toFixed(1) })}
          </Text>
        )}
        <Text style={styles.metaText}>
          {new Date(item.createdAt).toLocaleDateString(dateLocale)}
        </Text>
      </View>

      {item.errorMessage && (
        <Text style={styles.errorText}>{item.errorMessage}</Text>
      )}
    </View>
  );

  if (loading) {
    return (
      <View style={styles.center}>
        <Text style={styles.muted}>{t('history.loading')}</Text>
      </View>
    );
  }

  return (
    <View style={styles.container}>
      <FlatList
        data={jobs}
        keyExtractor={(item) => item.id}
        renderItem={renderJob}
        refreshControl={<RefreshControl refreshing={refreshing} onRefresh={onRefresh} />}
        contentContainerStyle={jobs.length === 0 ? styles.center : styles.listContent}
        ListEmptyComponent={
          <View>
            <Text style={styles.emptyTitle}>{t('history.empty')}</Text>
            <Text style={styles.muted}>{t('history.emptyHint')}</Text>
          </View>
        }
      />
    </View>
  );
}

const styles = StyleSheet.create({
  container: { flex: 1, backgroundColor: '#f9fafb' },
  center: { flex: 1, justifyContent: 'center', alignItems: 'center', padding: 24 },
  listContent: { padding: 16 },
  jobCard: {
    backgroundColor: '#fff',
    borderRadius: 10,
    padding: 16,
    marginBottom: 10,
    borderWidth: 1,
    borderColor: '#e5e7eb',
  },
  jobHeader: {
    flexDirection: 'row',
    justifyContent: 'space-between',
    alignItems: 'center',
    marginBottom: 8,
  },
  fileName: {
    fontSize: 15,
    fontWeight: '600',
    color: '#111827',
    flex: 1,
    marginRight: 8,
  },
  badge: {
    paddingHorizontal: 8,
    paddingVertical: 2,
    borderRadius: 12,
  },
  badgeText: {
    fontSize: 12,
    fontWeight: '600',
  },
  jobMeta: {
    flexDirection: 'row',
    gap: 16,
  },
  metaText: {
    fontSize: 13,
    color: '#6b7280',
  },
  errorText: {
    fontSize: 13,
    color: '#dc2626',
    marginTop: 6,
  },
  emptyTitle: {
    fontSize: 18,
    fontWeight: '600',
    color: '#374151',
    textAlign: 'center',
    marginBottom: 8,
  },
  muted: {
    fontSize: 14,
    color: '#6b7280',
    textAlign: 'center',
  },
});
