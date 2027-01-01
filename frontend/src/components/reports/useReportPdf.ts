import { useState } from 'react';
import { api } from '../../services/api';

export function useReportPdf() {
  const [downloadingId, setDownloadingId] = useState<string | null>(null);
  const [downloadError, setDownloadError] = useState<string | null>(null);

  const handleDownloadPdf = async (reportId: string, title?: string) => {
    setDownloadingId(reportId);
    setDownloadError(null);
    try {
      const filename = title ? `${title.replace(/[^a-zA-Z0-9_-]/g, '_')}.pdf` : undefined;
      await api.downloadReportPdf(reportId, filename);
    } catch (error) {
      setDownloadError(error instanceof Error ? error.message : 'Unable to download this PDF.');
    } finally {
      setDownloadingId(null);
    }
  };

  const handlePreviewPdf = async (reportId: string) => {
    setDownloadError(null);
    try {
      await api.previewReportPdf(reportId);
    } catch (error) {
      setDownloadError(error instanceof Error ? error.message : 'Unable to preview this PDF.');
    }
  };

  return { downloadingId, downloadError, handleDownloadPdf, handlePreviewPdf };
}
