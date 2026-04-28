import React, { useRef, useState } from 'react';
import {
  View,
  Text,
  TouchableOpacity,
  StyleSheet,
  Alert,
  Image,
  ActivityIndicator,
} from 'react-native';
import { CameraView, useCameraPermissions } from 'expo-camera';
import * as ImagePicker from 'expo-image-picker';
import { useTranslation } from 'react-i18next';
import { uploadInvoiceImage, getScanJob } from '../services/api';

export default function CameraScreen() {
  const { t } = useTranslation();
  const [permission, requestPermission] = useCameraPermissions();
  const cameraRef = useRef<CameraView>(null);

  const [capturedUri, setCapturedUri] = useState<string | null>(null);
  const [uploading, setUploading] = useState(false);
  const [result, setResult] = useState<string | null>(null);

  // Permission not yet determined
  if (!permission) return <View style={styles.container} />;

  // Permission denied
  if (!permission.granted) {
    return (
      <View style={styles.center}>
        <Text style={styles.message}>{t('camera.permissionRequired')}</Text>
        <TouchableOpacity style={styles.button} onPress={requestPermission}>
          <Text style={styles.buttonText}>{t('camera.grantPermission')}</Text>
        </TouchableOpacity>
      </View>
    );
  }

  // Take a photo
  const takePhoto = async () => {
    if (!cameraRef.current) return;
    try {
      const photo = await cameraRef.current.takePictureAsync({ quality: 0.8 });
      if (photo) {
        setCapturedUri(photo.uri);
      }
    } catch (err) {
      Alert.alert(t('camera.photoFailedTitle'), t('camera.photoFailed'));
    }
  };

  // Pick from gallery
  const pickImage = async () => {
    const result = await ImagePicker.launchImageLibraryAsync({
      mediaTypes: ['images'],
      quality: 0.8,
    });

    if (!result.canceled && result.assets[0]) {
      setCapturedUri(result.assets[0].uri);
    }
  };

  // Upload the captured/selected image
  const uploadPhoto = async () => {
    if (!capturedUri) return;

    setUploading(true);
    setResult(null);

    try {
      const uploadResult = await uploadInvoiceImage(capturedUri);

      // Poll for result
      let attempts = 0;
      const maxAttempts = 30; // 60 seconds max

      const pollInterval = setInterval(async () => {
        attempts++;
        try {
          const job = await getScanJob(uploadResult.scanJobId);

          if (job.status === 'Completed' || job.status === 'ManualReview') {
            clearInterval(pollInterval);
            setUploading(false);
            const confidence = job.ocrConfidence
              ? `${(job.ocrConfidence * 100).toFixed(0)}%`
              : t('camera.result.confidenceNotAvailable');
            setResult(
              t('camera.result.success', {
                confidence,
                time: job.processingTimeMs,
              }),
            );
          } else if (job.status === 'Failed') {
            clearInterval(pollInterval);
            setUploading(false);
            setResult(
              t('camera.result.failed', {
                error: job.errorMessage || t('camera.result.unknownError'),
              }),
            );
          } else if (attempts >= maxAttempts) {
            clearInterval(pollInterval);
            setUploading(false);
            setResult(t('camera.result.timeout'));
          }
        } catch {
          clearInterval(pollInterval);
          setUploading(false);
          setResult(t('camera.result.statusCheckFailed'));
        }
      }, 2000);
    } catch (err: any) {
      setUploading(false);
      const msg = err.response?.data?.message || t('camera.uploadFailed');
      Alert.alert(t('camera.uploadErrorTitle'), msg);
    }
  };

  // Reset to camera
  const retake = () => {
    setCapturedUri(null);
    setResult(null);
  };

  // Preview mode (photo taken/selected)
  if (capturedUri) {
    return (
      <View style={styles.container}>
        <Image
          source={{ uri: capturedUri }}
          style={styles.preview}
          resizeMode="contain"
        />

        {result ? (
          <View style={styles.resultBox}>
            <Text style={styles.resultText}>{result}</Text>
          </View>
        ) : null}

        <View style={styles.previewActions}>
          {uploading ? (
            <View style={styles.uploadingContainer}>
              <ActivityIndicator size="large" color="#1a56db" />
              <Text style={styles.uploadingText}>{t('camera.processing')}</Text>
            </View>
          ) : (
            <>
              <TouchableOpacity style={styles.buttonSecondary} onPress={retake}>
                <Text style={styles.buttonSecondaryText}>{t('camera.retake')}</Text>
              </TouchableOpacity>
              <TouchableOpacity style={styles.button} onPress={uploadPhoto}>
                <Text style={styles.buttonText}>{t('camera.uploadScan')}</Text>
              </TouchableOpacity>
            </>
          )}
        </View>
      </View>
    );
  }

  // Camera mode
  // NOTE: expo-camera v17 removed child support on <CameraView>. The viewfinder
  // overlay is rendered as an absolutely-positioned sibling instead.
  return (
    <View style={styles.container}>
      <View style={styles.cameraWrap}>
        <CameraView ref={cameraRef} style={styles.camera} facing="back" />

        {/* Overlay sits on top of the camera; pointerEvents=none lets taps
            fall through to any future interactive camera gestures. */}
        <View style={styles.overlay} pointerEvents="none">
          <View style={styles.viewfinder} />
          <Text style={styles.overlayText}>{t('camera.alignHint')}</Text>
        </View>
      </View>

      <View style={styles.cameraActions}>
        <TouchableOpacity style={styles.galleryButton} onPress={pickImage}>
          <Text style={styles.galleryButtonText}>{t('camera.gallery')}</Text>
        </TouchableOpacity>

        <TouchableOpacity style={styles.captureButton} onPress={takePhoto}>
          <View style={styles.captureButtonInner} />
        </TouchableOpacity>

        {/* Spacer for symmetry */}
        <View style={styles.spacer} />
      </View>
    </View>
  );
}

const styles = StyleSheet.create({
  container: { flex: 1, backgroundColor: '#000' },
  center: {
    flex: 1,
    justifyContent: 'center',
    alignItems: 'center',
    padding: 24,
    backgroundColor: '#f9fafb',
  },
  message: {
    fontSize: 16,
    color: '#374151',
    textAlign: 'center',
    marginBottom: 16,
  },
  cameraWrap: { flex: 1, position: 'relative' },
  camera: { flex: 1 },
  overlay: {
    ...StyleSheet.absoluteFillObject,
    justifyContent: 'center',
    alignItems: 'center',
  },
  viewfinder: {
    width: '85%',
    aspectRatio: 0.7, // portrait invoice ratio
    borderWidth: 2,
    borderColor: 'rgba(255,255,255,0.6)',
    borderRadius: 12,
  },
  overlayText: {
    color: 'rgba(255,255,255,0.85)',
    fontSize: 14,
    marginTop: 12,
    textShadowColor: 'rgba(0,0,0,0.6)',
    textShadowRadius: 3,
  },
  cameraActions: {
    flexDirection: 'row',
    justifyContent: 'space-around',
    alignItems: 'center',
    paddingVertical: 24,
    backgroundColor: '#000',
  },
  captureButton: {
    width: 72,
    height: 72,
    borderRadius: 36,
    borderWidth: 4,
    borderColor: '#fff',
    justifyContent: 'center',
    alignItems: 'center',
  },
  captureButtonInner: {
    width: 56,
    height: 56,
    borderRadius: 28,
    backgroundColor: '#fff',
  },
  galleryButton: {
    width: 60,
    alignItems: 'center',
  },
  galleryButtonText: {
    color: '#fff',
    fontSize: 14,
  },
  spacer: { width: 60 },
  preview: {
    flex: 1,
    backgroundColor: '#000',
  },
  previewActions: {
    flexDirection: 'row',
    justifyContent: 'center',
    gap: 16,
    padding: 24,
    backgroundColor: '#fff',
  },
  button: {
    backgroundColor: '#1a56db',
    borderRadius: 8,
    paddingHorizontal: 24,
    paddingVertical: 14,
    alignItems: 'center',
  },
  buttonText: {
    color: '#fff',
    fontSize: 16,
    fontWeight: '600',
  },
  buttonSecondary: {
    backgroundColor: '#f3f4f6',
    borderRadius: 8,
    paddingHorizontal: 24,
    paddingVertical: 14,
    alignItems: 'center',
  },
  buttonSecondaryText: {
    color: '#374151',
    fontSize: 16,
    fontWeight: '500',
  },
  uploadingContainer: {
    alignItems: 'center',
    gap: 8,
  },
  uploadingText: {
    color: '#6b7280',
    fontSize: 14,
  },
  resultBox: {
    backgroundColor: '#f0fdf4',
    padding: 16,
    margin: 12,
    borderRadius: 8,
    borderWidth: 1,
    borderColor: '#bbf7d0',
  },
  resultText: {
    color: '#166534',
    fontSize: 14,
    lineHeight: 20,
  },
});
