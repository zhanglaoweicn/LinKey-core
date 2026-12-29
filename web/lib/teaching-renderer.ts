type Loaders = Record<string, () => Promise<unknown>>;

// Start only the active teaching renderer while the model is working.
// Loading is speculative. A failed chunk must not block sending or later retries.
export function rendererWarmer(loaders: Loaders) {
  const loading = new Map<string,Promise<unknown>>();
  return (mode: string) => {
    if (!Object.prototype.hasOwnProperty.call(loaders,mode)) return;
    if (!loading.has(mode)) {
      const job = Promise.resolve().then(loaders[mode]).catch(() => {
        loading.delete(mode);
      });
      loading.set(mode,job);
    }
    return loading.get(mode);
  };
}

export const warmTeachingRenderer = rendererWarmer({
  deep_solve: () => import("@/components/common/RichMarkdownRenderer"),
  visualize: () => import("@/components/visualize/VisualizationViewer"),
  video_lesson: () => import("@/components/video-lesson/VideoLessonViewer"),
});
